"""Hybrid dual-stream playback engine (93 channels + TDM).

Extracted mechanically from the legacy sender and then refined so the
clock and waiter can be injected for deterministic headless tests.
"""

from __future__ import annotations

import math
import os
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

from apc.core.animation import AnimCurve, Keyframe, ParsedAnimation
from apc.core.models import (
    CHANNEL_ROOT_HEIGHT,
    CHANNEL_ROOT_PITCH,
    CHANNEL_ROOT_ROLL,
    CHANNEL_ROOT_YAW,
    MAX_HEIGHT_OFFSET_METERS,
    MUSCLE_TABLE,
    STANDING_HIP_HEIGHT_NORM,
)
from apc.core.osc import ApcOSCClient


def builtin_demo_animation() -> ParsedAnimation:
    curves: Dict[int, AnimCurve] = {}
    demo_specs = [
        (2, "Spine Left-Right", [(0.0, -0.12), (1.5, 0.12), (3.0, -0.12)]),
        (15, "Head Turn Left-Right", [(0.0, 0.12), (1.5, -0.12), (3.0, 0.12)]),
        (16, "Left Upper Leg Front-Back", [(0.0, 0.55), (3.0, 0.55)]),
        (19, "Left Lower Leg Stretch", [(0.0, 1.0), (3.0, 1.0)]),
        (24, "Right Upper Leg Front-Back", [(0.0, 0.55), (3.0, 0.55)]),
        (27, "Right Lower Leg Stretch", [(0.0, 1.0), (3.0, 1.0)]),
        (34, "Left Arm Down-Up", [(0.0, -0.50), (1.5, -0.45), (3.0, -0.50)]),
        (37, "Left Forearm Stretch", [(0.0, 0.90), (3.0, 0.90)]),
        (43, "Right Arm Down-Up", [(0.0, 0.55), (1.5, 0.65), (3.0, 0.55)]),
        (46, "Right Forearm Stretch", [(0.0, 0.10), (0.75, 0.70), (1.5, 0.10), (2.25, 0.70), (3.0, 0.10)]),
    ]
    for ch_id, _attr, spec in demo_specs:
        m = MUSCLE_TABLE[ch_id - 1]
        curves[ch_id] = AnimCurve(
            channel_id=ch_id,
            attribute=m.anim_attr_names[0],
            keyframes=[Keyframe(time=t, value=v) for t, v in spec],
        )
    return ParsedAnimation(
        name="BuiltIn_Wave_And_Fingers_Demo",
        duration=3.0,
        sample_rate=60.0,
        curves=curves,
        source_format="Built-In Demo",
    )


CH_NECK_NOD = 10
CH_NECK_TILT = 11
CH_NECK_TURN = 12
CH_HEAD_NOD = 13
CH_HEAD_TILT = 14
CH_HEAD_TURN = 15

CH_L_ARM_DOWN_UP = 34
CH_L_ARM_FRONT_BACK = 35
CH_L_ARM_TWIST = 36
CH_L_ELBOW_STRETCH = 37
CH_L_FOREARM_TWIST = 38
CH_L_WRIST_DOWN_UP = 39
CH_L_WRIST_IN_OUT = 40

CH_R_ARM_DOWN_UP = 43
CH_R_ARM_FRONT_BACK = 44
CH_R_ARM_TWIST = 45
CH_R_ELBOW_STRETCH = 46
CH_R_FOREARM_TWIST = 47
CH_R_WRIST_DOWN_UP = 48
CH_R_WRIST_IN_OUT = 49

HEAD_TWEAK_CHANNEL_IDS: Tuple[int, ...] = (
    CH_HEAD_TURN, CH_HEAD_NOD, CH_HEAD_TILT,
    CH_NECK_TURN, CH_NECK_NOD, CH_NECK_TILT,
)
WRIST_TWEAK_CHANNEL_IDS: Tuple[int, ...] = (
    CH_L_WRIST_DOWN_UP, CH_L_WRIST_IN_OUT, CH_L_FOREARM_TWIST,
    CH_R_WRIST_DOWN_UP, CH_R_WRIST_IN_OUT, CH_R_FOREARM_TWIST,
)


def _compose_root_yxz_deg_to_quat(pitch_deg: float, yaw_deg: float, roll_deg: float) -> Tuple[float, float, float, float]:
    """Reconstructs Unity RootQ (x, y, z, w) from YXZ Euler degrees (inverse of _decompose_root_quat_to_yxz_deg)."""
    hx = math.radians(pitch_deg) * 0.5
    hy = math.radians(yaw_deg) * 0.5
    hz = math.radians(roll_deg) * 0.5
    sx, cx = math.sin(hx), math.cos(hx)
    sy, cy = math.sin(hy), math.cos(hy)
    sz, cz = math.sin(hz), math.cos(hz)
    # q = qY * qX * qZ
    qx = cy * sx * cz + sy * cx * sz
    qy = sy * cx * cz - cy * sx * sz
    qz = cy * cx * sz - sy * sx * cz
    qw = cy * cx * cz + sy * sx * sz
    return (qx, qy, qz, qw)



# Centerline channels whose values are negated when mirroring a Humanoid pose Left <-> Right:
# Spine L/R (2), Spine Twist (3), Chest L/R (5), Chest Twist (6), UpperChest L/R (8), UpperChest Twist (9),
# Neck Tilt L/R (11), Neck Turn L/R (12), Head Tilt L/R (14), Head Turn L/R (15), Root Roll (91), Root Yaw (92)
MIRROR_NEGATE_CHANNEL_IDS: Tuple[int, ...] = (2, 3, 5, 6, 8, 9, 11, 12, 14, 15, 91, 92)


def apply_humanoid_pose_mirror(values: Dict[int, float]) -> Dict[int, float]:
    """
    Mirrors a 93-channel Humanoid pose Left <-> Right:
      1. Negates Roll/Tilt and Yaw/Twist on centerline bones (`Spine`, `Chest`, `UpperChest`, `Neck`, `Head`, `Root`).
      2. Swaps Left Leg (`CH16..23`) <-> Right Leg (`CH24..31`).
      3. Swaps Left Shoulder/Arm/Forearm/Wrist (`CH32..40`) <-> Right Shoulder/Arm/Forearm/Wrist (`CH41..49`).
      4. Swaps Left Hand Fingers (`CH50..69`) <-> Right Hand Fingers (`CH70..89`).
    """
    out: Dict[int, float] = dict(values)
    for cid in MIRROR_NEGATE_CHANNEL_IDS:
        if cid in values:
            v = -float(values[cid])
            out[cid] = 0.0 if abs(v) < 1e-7 else max(-1.0, min(1.0, v))
    # Swap Left Leg (16..23) <-> Right Leg (24..31)
    for k in range(8):
        c_l, c_r = 16 + k, 24 + k
        out[c_l] = float(values.get(c_r, MUSCLE_TABLE[c_l - 1].rest_value))
        out[c_r] = float(values.get(c_l, MUSCLE_TABLE[c_r - 1].rest_value))
    # Swap Left Arm/Shoulder/Wrist (32..40) <-> Right Arm/Shoulder/Wrist (41..49)
    for k in range(9):
        c_l, c_r = 32 + k, 41 + k
        out[c_l] = float(values.get(c_r, MUSCLE_TABLE[c_l - 1].rest_value))
        out[c_r] = float(values.get(c_l, MUSCLE_TABLE[c_r - 1].rest_value))
    # Swap Left Hand Fingers (50..69) <-> Right Hand Fingers (70..89)
    for k in range(20):
        c_l, c_r = 50 + k, 70 + k
        out[c_l] = float(values.get(c_r, MUSCLE_TABLE[c_l - 1].rest_value))
        out[c_r] = float(values.get(c_l, MUSCLE_TABLE[c_r - 1].rest_value))
    return out


def map_mirrored_output_channel_to_raw(channel_id: int) -> Tuple[int, float]:
    """
    Maps a channel in the final mirrored pose displayed by the UI back to the
    raw, pre-mirror channel and sign used by the additive fine-tuning store.

    Public fine-tuning APIs operate in output-channel space so a Gizmo ring
    always moves the joint it is drawn around. Pose mirroring still applies to
    the complete editable pose because raw storage remains pre-mirror.
    """
    cid = int(channel_id)
    if 16 <= cid <= 23:
        return cid + 8, 1.0
    if 24 <= cid <= 31:
        return cid - 8, 1.0
    if 32 <= cid <= 40:
        return cid + 9, 1.0
    if 41 <= cid <= 49:
        return cid - 9, 1.0
    if 50 <= cid <= 69:
        return cid + 20, 1.0
    if 70 <= cid <= 89:
        return cid - 20, 1.0
    if cid in MIRROR_NEGATE_CHANNEL_IDS:
        return cid, -1.0
    return cid, 1.0


class TDMStreamEngine:
    PARAM_ENABLE = "/avatar/parameters/APC/OSC/Enable"
    PARAM_FREEZE = "/avatar/parameters/APC/OSC/Freeze"
    PARAM_HEIGHT = "/avatar/parameters/APC/OSC/Height"

    def __init__(
        self,
        osc_client: ApcOSCClient,
        *,
        clock: Optional[Callable[[], float]] = None,
        waiter: Optional[Callable[[float], None]] = None,
    ):
        self.osc = osc_client
        self._clock = clock or time.perf_counter
        self._waiter = waiter or time.sleep
        self.anim: Optional[ParsedAnimation] = None

        self.is_playing: bool = False
        self.loop: bool = True
        self.current_time: float = 0.0
        self.playback_speed: float = 1.0
        self.tick_rate_hz: float = 45.0

        self.use_tdm_sync: bool = True
        self.tdm_buses: int = 2
        self.use_natural_rest_fallback: bool = True
        self.pose_enabled: bool = False
        self.pose_frozen: bool = False
        self.pose_mirrored: bool = False

        self.menu_height_radial: float = 0.5

        # Live Pose Fine-Tuning & Output Mirroring (Head, Wrists, Full-Body Additive Offsets & Left/Right Mirror)
        self.base_values: Dict[int, float] = {m.channel_id: m.rest_value for m in MUSCLE_TABLE}
        self.channel_offsets: Dict[int, float] = {}
        self.channel_overrides: Dict[int, float] = {}
        self.coupled_head_neck: bool = True
        self.head_neck_coupling_ratio: float = 0.45
        self.keep_offsets_on_pose_switch: bool = True
        self._recently_tweaked_ts: Dict[int, float] = {}

        self.current_values: Dict[int, float] = {m.channel_id: m.rest_value for m in MUSCLE_TABLE}
        self.last_sent_values: Dict[int, float] = {m.channel_id: -999.0 for m in MUSCLE_TABLE}
        self.last_direct_values: Dict[int, float] = {m.channel_id: -999.0 for m in MUSCLE_TABLE}
        self._rr_cursor: int = 0
        self._tick_counter: int = 0
        self._lock = threading.Lock()

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def load_animation(self, parsed: ParsedAnimation, force_resync: bool = True) -> None:
        with self._lock:
            self.anim = parsed
            self.current_time = 0.0
            if not self.keep_offsets_on_pose_switch:
                self.channel_offsets.clear()
                self.channel_overrides.clear()
                self._recently_tweaked_ts.clear()
            self._evaluate_unlocked(0.0)
            if force_resync:
                self._rr_cursor = 0
                for m in MUSCLE_TABLE:
                    self.last_direct_values[m.channel_id] = -999.0

    def get_effective_channel_offset_unlocked(self, ch_id: int) -> float:
        off = float(self.channel_offsets.get(ch_id, 0.0))
        if self.coupled_head_neck:
            if ch_id in (CH_NECK_NOD, CH_NECK_TILT, CH_NECK_TURN):
                head_ch = ch_id + 3  # 10->13 (Nod), 11->14 (Tilt), 12->15 (Turn)
                head_off = float(self.channel_offsets.get(head_ch, 0.0))
                off += head_off * self.head_neck_coupling_ratio
            elif ch_id in (7, 8, 9):
                chest_ch = ch_id - 3  # 7<-4 (FB), 8<-5 (LR), 9<-6 (Twist)
                chest_off = float(self.channel_offsets.get(chest_ch, 0.0))
                off += chest_off * 0.50
        return max(-2.0, min(2.0, off))

    def get_effective_channel_offset(self, ch_id: int) -> float:
        with self._lock:
            raw_ch, sign = (
                map_mirrored_output_channel_to_raw(ch_id)
                if self.pose_mirrored
                else (int(ch_id), 1.0)
            )
            return sign * self.get_effective_channel_offset_unlocked(raw_ch)

    def get_channel_offset(self, ch_id: int) -> float:
        with self._lock:
            raw_ch, sign = (
                map_mirrored_output_channel_to_raw(ch_id)
                if self.pose_mirrored
                else (int(ch_id), 1.0)
            )
            return sign * float(self.channel_offsets.get(raw_ch, 0.0))

    def get_active_offset_count(self) -> int:
        with self._lock:
            return sum(1 for v in self.channel_offsets.values() if abs(v) > 1e-4) + len(self.channel_overrides)

    def set_channel_offset(self, ch_id: int, offset: float, transmit_now: bool = True) -> float:
        clamped_off = max(-1.5, min(1.5, float(offset)))
        now = time.monotonic()
        with self._lock:
            output_ch = int(ch_id)
            raw_ch, sign = (
                map_mirrored_output_channel_to_raw(output_ch)
                if self.pose_mirrored
                else (output_ch, 1.0)
            )
            raw_off = clamped_off * sign
            if abs(clamped_off) < 1e-4:
                self.channel_offsets.pop(raw_ch, None)
                clamped_off = 0.0
            else:
                self.channel_offsets[raw_ch] = raw_off
            for cid in (output_ch, raw_ch):
                self._recently_tweaked_ts[cid] = now
                self.last_sent_values[cid] = -999.0
                self.last_direct_values[cid] = -999.0
            if self.coupled_head_neck and raw_ch in (CH_HEAD_NOD, CH_HEAD_TILT, CH_HEAD_TURN):
                neck_ch = raw_ch - 3
                self._recently_tweaked_ts[neck_ch] = now
                self.last_sent_values[neck_ch] = -999.0
                self.last_direct_values[neck_ch] = -999.0
            elif self.coupled_head_neck and raw_ch in (4, 5, 6):
                uc_ch = raw_ch + 3
                self._recently_tweaked_ts[uc_ch] = now
                self.last_sent_values[uc_ch] = -999.0
                self.last_direct_values[uc_ch] = -999.0
            self._evaluate_unlocked(self.current_time)
        if transmit_now:
            self.transmit_current_state()
        return clamped_off

    def set_head_direction_offsets(
        self,
        turn_lr: Optional[float] = None,
        nod_du: Optional[float] = None,
        tilt_lr: Optional[float] = None,
        transmit_now: bool = True,
    ) -> None:
        """Adjusts Head Direction (Yaw Turn CH15, Pitch Nod CH13, Roll Tilt CH14) and coupled Neck channels."""
        if turn_lr is not None:
            self.set_channel_offset(CH_HEAD_TURN, turn_lr, transmit_now=False)
        if nod_du is not None:
            self.set_channel_offset(CH_HEAD_NOD, nod_du, transmit_now=False)
        if tilt_lr is not None:
            self.set_channel_offset(CH_HEAD_TILT, tilt_lr, transmit_now=False)
        if transmit_now:
            self.transmit_current_state()

    def get_head_direction_offsets(self) -> Dict[str, float]:
        with self._lock:
            return {
                "turn_lr": self._get_output_channel_offset_unlocked(CH_HEAD_TURN),
                "nod_du": self._get_output_channel_offset_unlocked(CH_HEAD_NOD),
                "tilt_lr": self._get_output_channel_offset_unlocked(CH_HEAD_TILT),
                "neck_turn": self._get_output_channel_offset_unlocked(CH_NECK_TURN),
                "neck_nod": self._get_output_channel_offset_unlocked(CH_NECK_NOD),
                "neck_tilt": self._get_output_channel_offset_unlocked(CH_NECK_TILT),
            }

    def _get_output_channel_offset_unlocked(self, ch_id: int) -> float:
        raw_ch, sign = (
            map_mirrored_output_channel_to_raw(ch_id)
            if self.pose_mirrored
            else (int(ch_id), 1.0)
        )
        return sign * float(self.channel_offsets.get(raw_ch, 0.0))

    def set_wrist_angle_offsets(
        self,
        side: str = "left",
        down_up: Optional[float] = None,
        in_out: Optional[float] = None,
        forearm_twist: Optional[float] = None,
        transmit_now: bool = True,
    ) -> None:
        """Adjusts Left or Right Wrist Flex/Extend (Down-Up), Deviation (In-Out), and Forearm Twist (Roll)."""
        is_left = side.strip().lower().startswith("l")
        ch_du = CH_L_WRIST_DOWN_UP if is_left else CH_R_WRIST_DOWN_UP
        ch_io = CH_L_WRIST_IN_OUT if is_left else CH_R_WRIST_IN_OUT
        ch_tw = CH_L_FOREARM_TWIST if is_left else CH_R_FOREARM_TWIST
        if down_up is not None:
            self.set_channel_offset(ch_du, down_up, transmit_now=False)
        if in_out is not None:
            self.set_channel_offset(ch_io, in_out, transmit_now=False)
        if forearm_twist is not None:
            self.set_channel_offset(ch_tw, forearm_twist, transmit_now=False)
        if transmit_now:
            self.transmit_current_state()

    def get_wrist_angle_offsets(self, side: str = "left") -> Dict[str, float]:
        is_left = side.strip().lower().startswith("l")
        ch_du = CH_L_WRIST_DOWN_UP if is_left else CH_R_WRIST_DOWN_UP
        ch_io = CH_L_WRIST_IN_OUT if is_left else CH_R_WRIST_IN_OUT
        ch_tw = CH_L_FOREARM_TWIST if is_left else CH_R_FOREARM_TWIST
        with self._lock:
            return {
                "down_up": self._get_output_channel_offset_unlocked(ch_du),
                "in_out": self._get_output_channel_offset_unlocked(ch_io),
                "forearm_twist": self._get_output_channel_offset_unlocked(ch_tw),
            }

    def mirror_wrist_offsets(self, source_side: str = "left", transmit_now: bool = True) -> None:
        src = self.get_wrist_angle_offsets(source_side)
        dst_side = "right" if source_side.strip().lower().startswith("l") else "left"
        self.set_wrist_angle_offsets(
            side=dst_side,
            down_up=src["down_up"],
            in_out=src["in_out"],
            forearm_twist=src["forearm_twist"],
            transmit_now=transmit_now,
        )

    def mirror_limb_offsets(
        self,
        source_side: str = "left",
        limb: str = "all",
        transmit_now: bool = True,
    ) -> None:
        """
        Copies fine-tuning offsets from Left -> Right (`source_side="left"`) or Right -> Left (`source_side="right"`)
        across homologous Major Limb Joints:
          - Arms (`CH 32..40` <-> `CH 41..49`: Shoulder, UpperArm, ForeArm/Elbow, Hand/Wrist)
          - Legs (`CH 16..23` <-> `CH 24..31`: UpperLeg/Thigh, LowerLeg/Knee, Foot/Ankle, Toes)
          - Hands (`CH 38..40 <-> 47..49`, wrist roll/flex/deviation plus
            finger channels `CH 50..69 <-> 70..89`)
        """
        src_is_left = source_side.strip().lower().startswith("l")
        limb_mode = limb.strip().lower()
        pairs: List[Tuple[int, int]] = []
        if limb_mode in ("all", "arms", "arm"):
            for k in range(9):
                pairs.append((32 + k, 41 + k) if src_is_left else (41 + k, 32 + k))
        if limb_mode in ("all", "legs", "leg"):
            for k in range(8):
                pairs.append((16 + k, 24 + k) if src_is_left else (24 + k, 16 + k))
        if limb_mode in ("wrists", "wrist"):
            for k in (6, 7, 8):
                pairs.append((32 + k, 41 + k) if src_is_left else (41 + k, 32 + k))
        if limb_mode in ("hands", "hand"):
            for k in (6, 7, 8):
                pairs.append((32 + k, 41 + k) if src_is_left else (41 + k, 32 + k))
            for k in range(20):
                pairs.append((50 + k, 70 + k) if src_is_left else (70 + k, 50 + k))
        if limb_mode in ("fingers", "finger"):
            for k in range(20):
                pairs.append((50 + k, 70 + k) if src_is_left else (70 + k, 50 + k))

        now = time.monotonic()
        with self._lock:
            for src_ch, dst_ch in pairs:
                src_raw, src_sign = (
                    map_mirrored_output_channel_to_raw(src_ch)
                    if self.pose_mirrored
                    else (int(src_ch), 1.0)
                )
                dst_raw, dst_sign = (
                    map_mirrored_output_channel_to_raw(dst_ch)
                    if self.pose_mirrored
                    else (int(dst_ch), 1.0)
                )
                src_value = src_sign * float(self.channel_offsets.get(src_raw, 0.0))
                dst_raw_value = dst_sign * src_value
                if abs(src_value) < 1e-4:
                    self.channel_offsets.pop(dst_raw, None)
                else:
                    self.channel_offsets[dst_raw] = dst_raw_value
                for cid in (dst_ch, dst_raw):
                    self._recently_tweaked_ts[cid] = now
                    self.last_sent_values[cid] = -999.0
                    self.last_direct_values[cid] = -999.0
            self._evaluate_unlocked(self.current_time)
        if transmit_now:
            self.transmit_current_state()

    def reset_channel_offsets(
        self,
        channel_ids: Optional[List[int]] = None,
        transmit_now: bool = True,
    ) -> None:
        now = time.monotonic()
        with self._lock:
            if channel_ids is None:
                affected = list(self.channel_offsets.keys()) + list(self.channel_overrides.keys())
                self.channel_offsets.clear()
                self.channel_overrides.clear()
            else:
                affected = []
                for output_ch in channel_ids:
                    raw_ch, _sign = (
                        map_mirrored_output_channel_to_raw(output_ch)
                        if self.pose_mirrored
                        else (int(output_ch), 1.0)
                    )
                    affected.extend((int(output_ch), raw_ch))
                    self.channel_offsets.pop(raw_ch, None)
                    self.channel_overrides.pop(raw_ch, None)
            for cid in affected:
                self._recently_tweaked_ts[int(cid)] = now
                self.last_sent_values[int(cid)] = -999.0
                self.last_direct_values[int(cid)] = -999.0
                if int(cid) in (CH_HEAD_NOD, CH_HEAD_TILT, CH_HEAD_TURN):
                    neck_ch = int(cid) - 3
                    self._recently_tweaked_ts[neck_ch] = now
                    self.last_sent_values[neck_ch] = -999.0
                    self.last_direct_values[neck_ch] = -999.0
            self._evaluate_unlocked(self.current_time)
        if transmit_now:
            self.transmit_current_state()

    def export_current_pose_to_anim_file(self, filepath: str, clip_name: Optional[str] = None) -> str:
        """Exports the currently evaluated pose (including all head/wrist/body fine-tuning offsets) as a Unity .anim YAML file."""
        with self._lock:
            snap = dict(self.current_values)
            base_name = clip_name or (f"{self.anim.name}_Tweaked" if self.anim else "Tweaked_Pose")

        pitch_deg = snap.get(CHANNEL_ROOT_PITCH, 0.0) * 180.0
        roll_deg = snap.get(CHANNEL_ROOT_ROLL, 0.0) * 180.0
        yaw_deg = snap.get(CHANNEL_ROOT_YAW, 0.0) * 180.0
        qx, qy, qz, qw = _compose_root_yxz_deg_to_quat(pitch_deg, yaw_deg, roll_deg)
        root_ty = STANDING_HIP_HEIGHT_NORM + snap.get(CHANNEL_ROOT_HEIGHT, 0.0) * MAX_HEIGHT_OFFSET_METERS

        attr_pairs: List[Tuple[str, float]] = [
            ("RootT.y", round(root_ty, 5)),
            ("RootQ.x", round(qx, 6)),
            ("RootQ.y", round(qy, 6)),
            ("RootQ.z", round(qz, 6)),
            ("RootQ.w", round(qw, 6)),
        ]
        for m in MUSCLE_TABLE:
            if 1 <= m.channel_id <= 89:
                attr_pairs.append((m.anim_attr_names[0], round(float(snap.get(m.channel_id, m.rest_value)), 5)))

        lines = [
            "%YAML 1.1",
            "%TAG !u! tag:unity3d.com,2011:",
            "--- !u!74 &7400000",
            "AnimationClip:",
            f"  m_Name: {base_name}",
            "  m_SampleRate: 60",
            "  m_MuscleClip:",
            "    m_StopTime: 0.016666668",
            "  m_FloatCurves:",
        ]
        for attr_name, val in attr_pairs:
            lines.extend([
                "  - serializedVersion: 2",
                "    curve:",
                "      serializedVersion: 2",
                "      m_Curve:",
                "      - serializedVersion: 3",
                "        time: 0",
                f"        value: {val}",
                "        inSlope: 0",
                "        outSlope: 0",
                f"    attribute: {attr_name}",
                "    path: ",
                "    classID: 95",
                "    script: {fileID: 0}",
            ])
        os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        return os.path.abspath(filepath)

    def _evaluate_unlocked(self, t: float) -> None:
        sampled = self.anim.sample_all(t) if self.anim else {}
        for m in MUSCLE_TABLE:
            ch_id = m.channel_id
            fallback = m.rest_value if self.use_natural_rest_fallback else 0.0
            base_v = sampled.get(ch_id, fallback)
            self.base_values[ch_id] = base_v
            if ch_id in self.channel_overrides:
                final_v = float(self.channel_overrides[ch_id])
            else:
                eff_off = self.get_effective_channel_offset_unlocked(ch_id)
                final_v = base_v + eff_off
            self.current_values[ch_id] = max(-1.0, min(1.0, final_v))
        if self.pose_mirrored:
            self.current_values = apply_humanoid_pose_mirror(self.current_values)

    def set_pose_mirrored(self, mirrored: bool, transmit_now: bool = True) -> None:
        with self._lock:
            self.pose_mirrored = bool(mirrored)
            self._evaluate_unlocked(self.current_time)
            for m in MUSCLE_TABLE:
                self.last_sent_values[m.channel_id] = -999.0
                self.last_direct_values[m.channel_id] = -999.0
        if transmit_now:
            self.transmit_current_state()

    def evaluate_frame(self, t: float) -> None:
        with self._lock:
            self._evaluate_unlocked(t)

    def set_menu_height_radial(self, radial_01: float) -> None:
        self.menu_height_radial = max(0.0, min(1.0, float(radial_01)))
        self.osc.send_message(self.PARAM_HEIGHT, self.menu_height_radial)

    def force_resend_all(self) -> None:
        with self._lock:
            for m in MUSCLE_TABLE:
                self.last_sent_values[m.channel_id] = -999.0
                self.last_direct_values[m.channel_id] = -999.0
        if self.pose_enabled:
            self.osc.send_message(self.PARAM_ENABLE, True)
            self.osc.send_message(self.PARAM_FREEZE, bool(self.pose_frozen))

    def start_background_loop(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop_background_loop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=1.0)

    def set_pose_enabled(self, enabled: bool) -> None:
        self.pose_enabled = enabled
        self.osc.send_message(self.PARAM_ENABLE, bool(enabled))
        if enabled:
            self.force_resend_all()
        else:
            self._clear_tdm_buses()

    def set_pose_frozen(self, frozen: bool) -> None:
        self.pose_frozen = frozen
        self.osc.send_message(self.PARAM_FREEZE, bool(frozen))
        if frozen:
            self._clear_tdm_buses()

    def _clear_tdm_buses(self) -> None:
        msgs: List[Tuple[str, object]] = []
        for b in range(1, self.tdm_buses + 1):
            suffix = "" if b == 1 else f"_{b}"
            msgs.append((f"/avatar/parameters/APC/OSC/Index{suffix}", 0))
        self.osc.send_bundle(msgs)

    def select_tdm_channels_for_tick(self, k: int) -> List[int]:
        if k <= 0:
            return []

        all_channels = [m.channel_id for m in MUSCLE_TABLE]
        scored: List[Tuple[float, int]] = []
        now_ts = time.monotonic()
        for ch_id in all_channels:
            delta = abs(self.current_values[ch_id] - self.last_sent_values[ch_id])
            if delta > 0.004:
                is_recent_tweak = (now_ts - self._recently_tweaked_ts.get(ch_id, 0.0)) < 1.5
                mult = 12.0 if is_recent_tweak else (4.0 if ch_id >= 90 else 1.0)
                priority_weight = delta * mult
                scored.append((priority_weight, ch_id))

        scored.sort(key=lambda item: item[0], reverse=True)
        selected: List[int] = [ch_id for _, ch_id in scored[:k]]

        refresh_pool = all_channels
        attempts = 0
        n = len(refresh_pool)
        while len(selected) < min(k, n) and attempts < n:
            candidate = refresh_pool[self._rr_cursor % n]
            self._rr_cursor = (self._rr_cursor + 1) % n
            attempts += 1
            if candidate not in selected:
                selected.append(candidate)

        return selected

    def transmit_current_state(self) -> None:
        if not self.pose_enabled or self.pose_frozen:
            return

        with self._lock:
            self._tick_counter += 1
            bundle_msgs: List[Tuple[str, object]] = []

            if self._tick_counter % 45 == 1:
                bundle_msgs.append((self.PARAM_ENABLE, True))

            for m in MUSCLE_TABLE:
                ch_id = m.channel_id
                val = float(self.current_values[ch_id])
                if abs(val - self.last_direct_values[ch_id]) > 0.001:
                    bundle_msgs.append((f"/avatar/parameters/APC/Muscle/{ch_id}", val))
                    self.last_direct_values[ch_id] = val

            if self.use_tdm_sync:
                chosen = self.select_tdm_channels_for_tick(self.tdm_buses)
                for bus_idx, ch_id in enumerate(chosen, start=1):
                    suffix = "" if bus_idx == 1 else f"_{bus_idx}"
                    val = float(self.current_values[ch_id])
                    bundle_msgs.append((f"/avatar/parameters/APC/OSC/Value{suffix}", val))
                    bundle_msgs.append((f"/avatar/parameters/APC/OSC/Index{suffix}", int(ch_id)))
                    self.last_sent_values[ch_id] = val

            if bundle_msgs:
                self.osc.send_bundle(bundle_msgs)

    def _run_loop(self) -> None:
        last_wall = self._clock()
        while not self._stop_event.is_set():
            now = self._clock()
            dt = now - last_wall
            last_wall = now

            if self.is_playing and self.anim and not self.pose_frozen:
                self.current_time += dt * self.playback_speed
                if self.current_time >= self.anim.duration:
                    if self.loop:
                        self.current_time %= self.anim.duration
                    else:
                        self.current_time = self.anim.duration
                        self.is_playing = False
                self.evaluate_frame(self.current_time)

            try:
                self.transmit_current_state()
            except OSError:
                pass

            sleep_sec = max(0.005, 1.0 / max(5.0, self.tick_rate_hz))
            self._waiter(sleep_sec)
