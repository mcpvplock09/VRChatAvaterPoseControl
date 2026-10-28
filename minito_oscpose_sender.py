#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Minito_OSCPOSE - Standalone Unity .anim to VRChat OSC Pose Streamer
===================================================================
UI Design System:
  Faithfully modeled after `46-dimensional-layering.html` (`joshhu/uitest` #46 Dimensional Layering):
  - Sticky Frosted Top Navbar (`#46 Dimensional Layering` · `Design in Depth`)
  - Hero "Stacked Perspectives" Banner with rotated/offset multi-layer RGBA gradients (zero corner artifacts):
    * Back Layer: `from-indigo-500 to-purple-600` (#6366F1 -> #9333EA)
    * Middle Layer: `from-violet-500 to-indigo-600` (#8B5CF6 -> #4F46E5)
    * Front Layer: `from-blue-500 to-violet-600` (#3B82F6 -> #7C3AED)
  - Three Feature Columns with Offset Gradient Backing Cards (`translate-x-2 translate-y-2` -> `translate-x-3 translate-y-3` on hover):
    * Layer 1 (Category Cover Gallery): `from-pink-500 to-rose-500` (#EC4899 -> #F43F5E) + `bg-pink-100` swatch icon
    * Layer 2 (Pose Stack Deck): `from-amber-500 to-orange-500` (#F59E0B -> #F97316) + `bg-amber-100` stack icon
    * Layer 3 (93-Channel Telemetry): `from-emerald-500 to-teal-500` (#10B981 -> #14B8A6) + `bg-emerald-100` bulb icon
  - "Floating Elements" Dark Slate Console (`from-slate-900 to-slate-800` rounded-3xl) with internal clipped glow orbs,
    Mac-style traffic-light frosted glass telemetry card (`CH90..CH93`), and non-overlapping `Menu Height` badge.
  - Native Traditional Chinese Typography (`Microsoft JhengHei UI` / `PingFang TC` / `Noto Sans CJK TC`) — prevents
    half-width monospace (`Consolas`) CJK character squishing/overlapping.
  - True RGBA Alpha-Masked Rounded Corners & Trigonometric Arc Polygons — eliminates black corner spikes.
  - Automatic OS Dark Mode Detection & Live Auto-Switching.
"""

import base64
import hashlib
import io
import json
import zlib
import math
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    HAS_TK = True
except ImportError:
    HAS_TK = False

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageOps
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

try:
    from PIL import ImageTk
    HAS_IMAGETK = True
except ImportError:
    HAS_IMAGETK = False


# ==============================================================================
# 0. NATIVE TRADITIONAL CHINESE (CJK) FONT RESOLVER
#    Prevents half-width `Consolas` from squishing/overlapping CJK characters!
# ==============================================================================

def get_cjk_ui_font_family() -> str:
    """
    Returns a native Traditional Chinese-capable UI font family so CJK characters
    never fall back to half-width `Consolas` or bitmap `MingLiU` and never squish together.
    """
    if sys.platform.startswith("win"):
        return "Microsoft JhengHei UI"
    elif sys.platform == "darwin":
        return "PingFang TC"
    return "Noto Sans CJK TC"


UI_FONT = get_cjk_ui_font_family()


# ==============================================================================
# 1. HUMANOID MUSCLE & ROOT POSE TABLE (Channels 1..93)
#    Indices 15..20 (Eyes & Jaw) are intentionally skipped for FaceEmo!
# ==============================================================================

CHANNEL_ROOT_PITCH = 90   # [-1.0, +1.0] -> [-180°, +180°] around X (Prone = +0.5, Supine = -0.5)
CHANNEL_ROOT_ROLL = 91    # [-1.0, +1.0] -> [-180°, +180°] around Z (Side-lying = ±0.5)
CHANNEL_ROOT_YAW = 92     # [-1.0, +1.0] -> [-180°, +180°] around Y
CHANNEL_ROOT_HEIGHT = 93  # [-1.0, +1.0] -> [-1.5m, +1.5m] from standing hip height (~0.95)
MAX_HEIGHT_OFFSET_METERS = 1.5
STANDING_HIP_HEIGHT_NORM = 0.95


@dataclass(frozen=True)
class MuscleDef:
    channel_id: int                   # 1..93 (TDM Index sent over OSC; 0 = Idle)
    unity_index: int                  # 0..94 for muscles, or -1..-4 for Root Pose channels
    human_name: str                   # Display name
    anim_attr_names: Tuple[str, ...]  # Possible attribute strings in Unity .anim YAML
    group: str                        # "Torso & Head", "Legs", "Arms", "Left Hand", "Right Hand", "Root & Height"
    rest_value: float = 0.0           # Natural standing rest value


UNITY_REST_POSE_BY_INDEX: Dict[int, float] = {
    21: 0.55,   # Left Upper Leg Front-Back
    24: 1.00,   # Left Lower Leg Stretch (Straight Knee)
    29: 0.55,   # Right Upper Leg Front-Back
    32: 1.00,   # Right Lower Leg Stretch (Straight Knee)
    39: -0.50,  # Left Arm Down-Up
    42: 0.90,   # Left Forearm Stretch (Straight Elbow)
    48: -0.50,  # Right Arm Down-Up
    51: 0.90,   # Right Forearm Stretch (Straight Elbow)
}


def _build_muscle_table() -> List[MuscleDef]:
    raw_unity_muscles: List[Tuple[int, str, Tuple[str, ...], str, float]] = [
        # --- Torso & Head (Unity 0..14 -> Channels 1..15) ---
        (0, "Spine Front-Back", ("Spine Front-Back", "Animator.Spine Front-Back"), "Torso & Head", 0.0),
        (1, "Spine Left-Right", ("Spine Left-Right", "Animator.Spine Left-Right"), "Torso & Head", 0.0),
        (2, "Spine Twist Left-Right", ("Spine Twist Left-Right", "Animator.Spine Twist Left-Right"), "Torso & Head", 0.0),
        (3, "Chest Front-Back", ("Chest Front-Back", "Animator.Chest Front-Back"), "Torso & Head", 0.0),
        (4, "Chest Left-Right", ("Chest Left-Right", "Animator.Chest Left-Right", "Chest Tilt Left-Right"), "Torso & Head", 0.0),
        (5, "Chest Twist Left-Right", ("Chest Twist Left-Right", "Animator.Chest Twist Left-Right"), "Torso & Head", 0.0),
        (6, "UpperChest Front-Back", ("UpperChest Front-Back", "Upper Chest Front-Back", "Animator.UpperChest Front-Back"), "Torso & Head", 0.0),
        (7, "UpperChest Left-Right", ("UpperChest Left-Right", "Upper Chest Left-Right", "Animator.UpperChest Left-Right"), "Torso & Head", 0.0),
        (8, "UpperChest Twist Left-Right", ("UpperChest Twist Left-Right", "Upper Chest Twist Left-Right", "Animator.UpperChest Twist Left-Right"), "Torso & Head", 0.0),
        (9, "Neck Nod Down-Up", ("Neck Nod Down-Up", "Animator.Neck Nod Down-Up"), "Torso & Head", 0.0),
        (10, "Neck Tilt Left-Right", ("Neck Tilt Left-Right", "Animator.Neck Tilt Left-Right"), "Torso & Head", 0.0),
        (11, "Neck Turn Left-Right", ("Neck Turn Left-Right", "Animator.Neck Turn Left-Right"), "Torso & Head", 0.0),
        (12, "Head Nod Down-Up", ("Head Nod Down-Up", "Animator.Head Nod Down-Up"), "Torso & Head", 0.0),
        (13, "Head Tilt Left-Right", ("Head Tilt Left-Right", "Animator.Head Tilt Left-Right"), "Torso & Head", 0.0),
        (14, "Head Turn Left-Right", ("Head Turn Left-Right", "Animator.Head Turn Left-Right"), "Torso & Head", 0.0),

        # --- Legs (Unity 21..36 -> Channels 16..31) ---
        (21, "Left Upper Leg Front-Back", ("Left Upper Leg Front-Back", "LeftLeg.Upper Leg Front-Back"), "Legs", UNITY_REST_POSE_BY_INDEX[21]),
        (22, "Left Upper Leg In-Out", ("Left Upper Leg In-Out", "LeftLeg.Upper Leg In-Out"), "Legs", 0.0),
        (23, "Left Upper Leg Twist In-Out", ("Left Upper Leg Twist In-Out", "LeftLeg.Upper Leg Twist In-Out"), "Legs", 0.0),
        (24, "Left Lower Leg Stretch", ("Left Lower Leg Stretch", "LeftLeg.Lower Leg Stretch"), "Legs", UNITY_REST_POSE_BY_INDEX[24]),
        (25, "Left Lower Leg Twist In-Out", ("Left Lower Leg Twist In-Out", "LeftLeg.Lower Leg Twist In-Out"), "Legs", 0.0),
        (26, "Left Foot Up-Down", ("Left Foot Up-Down", "LeftLeg.Foot Up-Down"), "Legs", 0.0),
        (27, "Left Foot Twist In-Out", ("Left Foot Twist In-Out", "LeftLeg.Foot Twist In-Out"), "Legs", 0.0),
        (28, "Left Toes Up-Down", ("Left Toes Up-Down", "LeftLeg.Toes Up-Down"), "Legs", 0.0),
        (29, "Right Upper Leg Front-Back", ("Right Upper Leg Front-Back", "RightLeg.Upper Leg Front-Back"), "Legs", UNITY_REST_POSE_BY_INDEX[29]),
        (30, "Right Upper Leg In-Out", ("Right Upper Leg In-Out", "RightLeg.Upper Leg In-Out"), "Legs", 0.0),
        (31, "Right Upper Leg Twist In-Out", ("Right Upper Leg Twist In-Out", "RightLeg.Upper Leg Twist In-Out"), "Legs", 0.0),
        (32, "Right Lower Leg Stretch", ("Right Lower Leg Stretch", "RightLeg.Lower Leg Stretch"), "Legs", UNITY_REST_POSE_BY_INDEX[32]),
        (33, "Right Lower Leg Twist In-Out", ("Right Lower Leg Twist In-Out", "RightLeg.Lower Leg Twist In-Out"), "Legs", 0.0),
        (34, "Right Foot Up-Down", ("Right Foot Up-Down", "RightLeg.Foot Up-Down"), "Legs", 0.0),
        (35, "Right Foot Twist In-Out", ("Right Foot Twist In-Out", "RightLeg.Foot Twist In-Out"), "Legs", 0.0),
        (36, "Right Toes Up-Down", ("Right Toes Up-Down", "RightLeg.Toes Up-Down"), "Legs", 0.0),

        # --- Arms & Shoulders (Unity 37..54 -> Channels 32..49) ---
        (37, "Left Shoulder Down-Up", ("Left Shoulder Down-Up", "LeftArm.Shoulder Down-Up"), "Arms", 0.0),
        (38, "Left Shoulder Front-Back", ("Left Shoulder Front-Back", "LeftArm.Shoulder Front-Back"), "Arms", 0.0),
        (39, "Left Arm Down-Up", ("Left Arm Down-Up", "LeftArm.Arm Down-Up"), "Arms", UNITY_REST_POSE_BY_INDEX[39]),
        (40, "Left Arm Front-Back", ("Left Arm Front-Back", "LeftArm.Arm Front-Back"), "Arms", 0.0),
        (41, "Left Arm Twist In-Out", ("Left Arm Twist In-Out", "LeftArm.Arm Twist In-Out"), "Arms", 0.0),
        (42, "Left Forearm Stretch", ("Left Forearm Stretch", "LeftArm.Forearm Stretch"), "Arms", UNITY_REST_POSE_BY_INDEX[42]),
        (43, "Left Forearm Twist In-Out", ("Left Forearm Twist In-Out", "LeftArm.Forearm Twist In-Out"), "Arms", 0.0),
        (44, "Left Hand Down-Up", ("Left Hand Down-Up", "LeftArm.Hand Down-Up"), "Arms", 0.0),
        (45, "Left Hand In-Out", ("Left Hand In-Out", "LeftArm.Hand In-Out"), "Arms", 0.0),
        (46, "Right Shoulder Down-Up", ("Right Shoulder Down-Up", "RightArm.Shoulder Down-Up"), "Arms", 0.0),
        (47, "Right Shoulder Front-Back", ("Right Shoulder Front-Back", "RightArm.Shoulder Front-Back"), "Arms", 0.0),
        (48, "Right Arm Down-Up", ("Right Arm Down-Up", "RightArm.Arm Down-Up"), "Arms", UNITY_REST_POSE_BY_INDEX[48]),
        (49, "Right Arm Front-Back", ("Right Arm Front-Back", "RightArm.Arm Front-Back"), "Arms", 0.0),
        (50, "Right Arm Twist In-Out", ("Right Arm Twist In-Out", "RightArm.Arm Twist In-Out"), "Arms", 0.0),
        (51, "Right Forearm Stretch", ("Right Forearm Stretch", "RightArm.Forearm Stretch"), "Arms", UNITY_REST_POSE_BY_INDEX[51]),
        (52, "Right Forearm Twist In-Out", ("Right Forearm Twist In-Out", "RightArm.Forearm Twist In-Out"), "Arms", 0.0),
        (53, "Right Hand Down-Up", ("Right Hand Down-Up", "RightArm.Hand Down-Up"), "Arms", 0.0),
        (54, "Right Hand In-Out", ("Right Hand In-Out", "RightArm.Hand In-Out"), "Arms", 0.0),
    ]

    # --- Left & Right Hand Fingers (Unity 55..94 -> Channels 50..89) ---
    finger_names = ["Thumb", "Index", "Middle", "Ring", "Little"]
    finger_sub_props = ["1 Stretched", "Spread", "2 Stretched", "3 Stretched"]

    unity_idx = 55
    for side in ("Left", "Right"):
        group_name = f"{side} Hand"
        for fname in finger_names:
            for sub in finger_sub_props:
                human_name = f"{side} {fname} {sub}"
                yaml_dot_name = f"{side}Hand.{fname}.{sub}"
                yaml_alt_name = f"{side}Hand.{fname}.{sub.replace(' ', '_')}"
                yaml_animator_dot = f"Animator.{side}Hand.{fname}.{sub}"
                yaml_animator_human = f"Animator.{human_name}"
                f_rest = 0.65 if "Stretched" in sub else 0.0
                raw_unity_muscles.append(
                    (
                        unity_idx,
                        human_name,
                        (human_name, yaml_dot_name, yaml_alt_name, yaml_animator_dot, yaml_animator_human),
                        group_name,
                        f_rest,
                    )
                )
                unity_idx += 1

    # --- Root Orientation (Prone/Lying Down) & Root Height Channels (Channels 90..93) ---
    raw_unity_muscles.extend([
        (-1, "Root Pitch (前後俯仰/臥倒)", ("RootPitch", "Minito.RootPitch"), "Root & Height", 0.0),
        (-2, "Root Roll (左右側傾/側臥)", ("RootRoll", "Minito.RootRoll"), "Root & Height", 0.0),
        (-3, "Root Yaw (水平朝向旋轉)", ("RootYaw", "Minito.RootYaw"), "Root & Height", 0.0),
        (-4, "Root Height Offset (動作高低位移)", ("RootHeight", "Minito.RootHeight"), "Root & Height", 0.0),
    ])

    table: List[MuscleDef] = []
    for ch_idx, (u_idx, h_name, attr_names, grp, rest_val) in enumerate(raw_unity_muscles, start=1):
        table.append(
            MuscleDef(
                channel_id=ch_idx,
                unity_index=u_idx,
                human_name=h_name,
                anim_attr_names=attr_names,
                group=grp,
                rest_value=rest_val,
            )
        )
    return table


MUSCLE_TABLE: List[MuscleDef] = _build_muscle_table()
ATTR_TO_CHANNEL: Dict[str, int] = {}
UNITY_IDX_TO_CHANNEL: Dict[int, int] = {}

for _m in MUSCLE_TABLE:
    if _m.unity_index >= 0:
        UNITY_IDX_TO_CHANNEL[_m.unity_index] = _m.channel_id
    for _attr in _m.anim_attr_names:
        ATTR_TO_CHANNEL[_attr] = _m.channel_id
        ATTR_TO_CHANNEL[_attr.lower()] = _m.channel_id
        norm_key = re.sub(r"[\s._]+", "", _attr.lower())
        ATTR_TO_CHANNEL[norm_key] = _m.channel_id


def resolve_muscle_channel_by_attr(attr: str) -> Optional[int]:
    if not attr:
        return None
    attr_clean = attr.strip().strip("'\"")
    if attr_clean.startswith("blendShape.") or "Eye" in attr_clean or "Jaw" in attr_clean:
        return None
    if attr_clean in ATTR_TO_CHANNEL:
        return ATTR_TO_CHANNEL[attr_clean]
    low = attr_clean.lower()
    if low in ATTR_TO_CHANNEL:
        return ATTR_TO_CHANNEL[low]
    norm = re.sub(r"[\s._]+", "", low)
    return ATTR_TO_CHANNEL.get(norm)


# ==============================================================================
# 2. BUILT-IN OSC 1.0 UDP CLIENT
# ==============================================================================

def _osc_pad_string(s: str) -> bytes:
    raw = s.encode("utf-8") + b"\x00"
    pad = (4 - (len(raw) % 4)) % 4
    return raw + (b"\x00" * pad)


def encode_osc_message(address: str, value) -> bytes:
    addr_bytes = _osc_pad_string(address)
    if isinstance(value, bool):
        tag = ",T" if value else ",F"
        return addr_bytes + _osc_pad_string(tag)
    elif isinstance(value, int):
        return addr_bytes + _osc_pad_string(",i") + struct.pack(">i", value)
    elif isinstance(value, float):
        return addr_bytes + _osc_pad_string(",f") + struct.pack(">f", float(value))
    else:
        raise TypeError(f"Unsupported OSC type: {type(value)}")


def encode_osc_bundle(messages: List[Tuple[str, object]], timetag: int = 1) -> bytes:
    out = bytearray(_osc_pad_string("#bundle"))
    out.extend(struct.pack(">Q", timetag))
    for addr, val in messages:
        msg_bytes = encode_osc_message(addr, val)
        out.extend(struct.pack(">i", len(msg_bytes)))
        out.extend(msg_bytes)
    return bytes(out)


class MinitoOSCClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 9000):
        self.host = host
        self.port = port
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def set_target(self, host: str, port: int) -> None:
        self.host = host
        self.port = int(port)

    def send_message(self, address: str, value) -> None:
        pkt = encode_osc_message(address, value)
        self.sock.sendto(pkt, (self.host, self.port))

    def send_bundle(self, messages: List[Tuple[str, object]]) -> None:
        if not messages:
            return
        chunk_size = 32
        for i in range(0, len(messages), chunk_size):
            pkt = encode_osc_bundle(messages[i : i + chunk_size])
            self.sock.sendto(pkt, (self.host, self.port))


# ==============================================================================
# 3. KEYFRAME CURVE & HERMITE INTERPOLATOR
# ==============================================================================

@dataclass
class Keyframe:
    time: float
    value: float
    in_slope: float = 0.0
    out_slope: float = 0.0


@dataclass
class AnimCurve:
    channel_id: int
    attribute: str
    keyframes: List[Keyframe] = field(default_factory=list)

    def evaluate(self, t: float) -> float:
        if not self.keyframes:
            return 0.0
        if t <= self.keyframes[0].time:
            return max(-1.0, min(1.0, self.keyframes[0].value))
        if t >= self.keyframes[-1].time:
            return max(-1.0, min(1.0, self.keyframes[-1].value))

        lo, hi = 0, len(self.keyframes) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            if self.keyframes[mid].time < t:
                lo = mid + 1
            else:
                hi = mid - 1

        k0 = self.keyframes[max(0, lo - 1)]
        k1 = self.keyframes[min(len(self.keyframes) - 1, lo)]
        dt = k1.time - k0.time
        if dt <= 1e-6:
            return max(-1.0, min(1.0, k0.value))

        if math.isinf(k0.out_slope) or math.isinf(k1.in_slope):
            return max(-1.0, min(1.0, k0.value))

        u = (t - k0.time) / dt
        u2 = u * u
        u3 = u2 * u
        h00 = 2.0 * u3 - 3.0 * u2 + 1.0
        h10 = u3 - 2.0 * u2 + u
        h01 = -2.0 * u3 + 3.0 * u2
        h11 = u3 - u2

        val = (
            h00 * k0.value
            + h10 * dt * k0.out_slope
            + h01 * k1.value
            + h11 * dt * k1.in_slope
        )
        return max(-1.0, min(1.0, val))


@dataclass
class ParsedAnimation:
    name: str
    duration: float
    sample_rate: float
    curves: Dict[int, AnimCurve]  # channel_id (1..93) -> AnimCurve
    source_format: str = "Humanoid YAML"

    def sample_all(self, t: float) -> Dict[int, float]:
        result: Dict[int, float] = {}
        for ch_id, curve in self.curves.items():
            result[ch_id] = curve.evaluate(t)
        return result


# ==============================================================================
# 4. ROOT QUATERNION (YXZ) & HEIGHT DECOMPOSITION + BOOTH .ANIM PARSER
# ==============================================================================

def _parse_float(val_str: str, default: float = 0.0) -> float:
    val_str = val_str.strip().rstrip(",")
    if val_str in ("Infinity", "inf", ".inf", "+Infinity"):
        return float("inf")
    if val_str in ("-Infinity", "-inf", "-.inf"):
        return float("-inf")
    try:
        v = float(val_str)
        return default if math.isnan(v) else v
    except ValueError:
        return default


def _decompose_root_quat_to_yxz_deg(x: float, y: float, z: float, w: float) -> Tuple[float, float, float]:
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if norm > 1e-8:
        x, y, z, w = x / norm, y / norm, z / norm, w / norm
    else:
        return (0.0, 0.0, 0.0)

    if w < 0.0:
        x, y, z, w = -x, -y, -z, -w

    sin_p = 2.0 * (w * x - y * z)

    if abs(sin_p) < 0.9999:
        pitch_x = math.asin(max(-1.0, min(1.0, sin_p)))
        yaw_y = math.atan2(2.0 * (x * z + w * y), 1.0 - 2.0 * (x * x + y * y))
        roll_z = math.atan2(2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z))
    else:
        pitch_x = math.copysign(math.pi / 2.0, sin_p)
        roll_z = 0.0
        yaw_y = math.atan2(2.0 * (w * y - x * z), 1.0 - 2.0 * (y * y + z * z))

    return (math.degrees(pitch_x), math.degrees(yaw_y), math.degrees(roll_z))


def _norm_root_height_offset(root_t_y: float) -> float:
    delta_y = root_t_y - STANDING_HIP_HEIGHT_NORM
    return max(-1.0, min(1.0, delta_y / MAX_HEIGHT_OFFSET_METERS))


def _inject_root_quat_and_height_curves(
    raw_root_curves: Dict[str, List[Keyframe]],
    curves_out: Dict[int, AnimCurve],
) -> None:
    if "RootT.y" in raw_root_curves and raw_root_curves["RootT.y"]:
        kfs_y = [
            Keyframe(time=k.time, value=_norm_root_height_offset(k.value), in_slope=0.0, out_slope=0.0)
            for k in raw_root_curves["RootT.y"]
        ]
        curves_out[CHANNEL_ROOT_HEIGHT] = AnimCurve(
            channel_id=CHANNEL_ROOT_HEIGHT,
            attribute="RootHeight",
            keyframes=kfs_y,
        )

    if all(k in raw_root_curves and raw_root_curves[k] for k in ("RootQ.x", "RootQ.y", "RootQ.z", "RootQ.w")):
        cx = AnimCurve(channel_id=0, attribute="RootQ.x", keyframes=raw_root_curves["RootQ.x"])
        cy = AnimCurve(channel_id=0, attribute="RootQ.y", keyframes=raw_root_curves["RootQ.y"])
        cz = AnimCurve(channel_id=0, attribute="RootQ.z", keyframes=raw_root_curves["RootQ.z"])
        cw = AnimCurve(channel_id=0, attribute="RootQ.w", keyframes=raw_root_curves["RootQ.w"])

        all_times = sorted(
            {
                round(k.time, 5)
                for c in (cx, cy, cz, cw)
                for k in c.keyframes
            }
        )
        if not all_times:
            all_times = [0.0]

        pitch_kfs: List[Keyframe] = []
        roll_kfs: List[Keyframe] = []
        yaw_kfs: List[Keyframe] = []

        for t_val in all_times:
            qx = cx.evaluate(t_val)
            qy = cy.evaluate(t_val)
            qz = cz.evaluate(t_val)
            qw = cw.evaluate(t_val)
            pitch_deg, yaw_deg, roll_deg = _decompose_root_quat_to_yxz_deg(qx, qy, qz, qw)
            pitch_kfs.append(Keyframe(time=t_val, value=max(-1.0, min(1.0, pitch_deg / 180.0))))
            roll_kfs.append(Keyframe(time=t_val, value=max(-1.0, min(1.0, roll_deg / 180.0))))
            yaw_kfs.append(Keyframe(time=t_val, value=max(-1.0, min(1.0, yaw_deg / 180.0))))

        curves_out[CHANNEL_ROOT_PITCH] = AnimCurve(
            channel_id=CHANNEL_ROOT_PITCH, attribute="RootPitch", keyframes=pitch_kfs
        )
        curves_out[CHANNEL_ROOT_ROLL] = AnimCurve(
            channel_id=CHANNEL_ROOT_ROLL, attribute="RootRoll", keyframes=roll_kfs
        )
        curves_out[CHANNEL_ROOT_YAW] = AnimCurve(
            channel_id=CHANNEL_ROOT_YAW, attribute="RootYaw", keyframes=yaw_kfs
        )


def _quat_to_euler_deg(x: float, y: float, z: float, w: float) -> Tuple[float, float, float]:
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if norm > 1e-8:
        x, y, z, w = x / norm, y / norm, z / norm, w / norm

    sinr_cosp = 2.0 * (w * x + y * z)
    cosr_cosp = 1.0 - 2.0 * (x * x + y * y)
    rx = math.atan2(sinr_cosp, cosr_cosp)

    sinp = 2.0 * (w * y - z * x)
    if abs(sinp) >= 1.0:
        ry = math.copysign(math.pi / 2.0, sinp)
    else:
        ry = math.asin(sinp)

    siny_cosp = 2.0 * (w * z + x * y)
    cosy_cosp = 1.0 - 2.0 * (y * y + z * z)
    rz = math.atan2(siny_cosp, cosy_cosp)

    return (math.degrees(rx), math.degrees(ry), math.degrees(rz))


def _wrap_deg(angle: float) -> float:
    return (angle + 180.0) % 360.0 - 180.0


BONE_TRANSFORM_TO_UNITY_MUSCLE: List[Tuple[re.Pattern, Dict[str, Tuple[int, float]]]] = [
    (re.compile(r"^(j_bip_c_)?upper_?chest$"), {"x": (6, 25.0), "z": (7, 25.0), "y": (8, 25.0)}),
    (re.compile(r"^(j_bip_c_)?chest$|^spine2$|^spine_02$"), {"x": (3, 35.0), "z": (4, 35.0), "y": (5, 35.0)}),
    (re.compile(r"^(j_bip_c_)?spine$|^spine1$|^spine_01$"), {"x": (0, 35.0), "z": (1, 35.0), "y": (2, 35.0)}),
    (re.compile(r"^(j_bip_c_)?neck$"), {"x": (9, 35.0), "z": (10, 35.0), "y": (11, 35.0)}),
    (re.compile(r"^(j_bip_c_)?head$"), {"x": (12, 40.0), "z": (13, 40.0), "y": (14, 45.0)}),

    (re.compile(r"^(j_bip_l_)?(upper_?leg|thigh)[._]?l?$|^[l][._](upper_?leg|thigh)$"), {"x": (21, 70.0), "z": (22, 50.0), "y": (23, 50.0)}),
    (re.compile(r"^(j_bip_l_)?(lower_?leg|calf|shin|knee)[._]?l?$|^[l][._](lower_?leg|calf|shin|knee)$"), {"x": (24, 80.0), "y": (25, 45.0)}),
    (re.compile(r"^(j_bip_l_)?(foot|ankle)[._]?l?$|^[l][._](foot|ankle)$"), {"x": (26, 45.0), "z": (27, 30.0)}),
    (re.compile(r"^(j_bip_l_)?(toe|toes|toebase)[._]?l?$|^[l][._](toe|toes|toebase)$"), {"x": (28, 45.0)}),

    (re.compile(r"^(j_bip_r_)?(upper_?leg|thigh)[._]?r?$|^[r][._](upper_?leg|thigh)$"), {"x": (29, 70.0), "z": (30, 50.0), "y": (31, 50.0)}),
    (re.compile(r"^(j_bip_r_)?(lower_?leg|calf|shin|knee)[._]?r?$|^[r][._](lower_?leg|calf|shin|knee)$"), {"x": (32, 80.0), "y": (33, 45.0)}),
    (re.compile(r"^(j_bip_r_)?(foot|ankle)[._]?r?$|^[r][._](foot|ankle)$"), {"x": (34, 45.0), "z": (35, 30.0)}),
    (re.compile(r"^(j_bip_r_)?(toe|toes|toebase)[._]?r?$|^[r][._](toe|toes|toebase)$"), {"x": (36, 45.0)}),

    (re.compile(r"^(j_bip_l_)?(shoulder|clavicle)[._]?l?$|^[l][._](shoulder|clavicle)$"), {"z": (37, 30.0), "y": (38, 30.0)}),
    (re.compile(r"^(j_bip_l_)?(upper_?arm|arm)[._]?l?$|^[l][._](upper_?arm|arm)$"), {"z": (39, 90.0), "y": (40, 90.0), "x": (41, 90.0)}),
    (re.compile(r"^(j_bip_l_)?(lower_?arm|forearm|elbow)[._]?l?$|^[l][._](lower_?arm|forearm|elbow)$"), {"z": (42, 80.0), "x": (43, 80.0)}),
    (re.compile(r"^(j_bip_l_)?(hand|wrist)[._]?l?$|^[l][._](hand|wrist)$"), {"z": (44, 60.0), "y": (45, 40.0)}),

    (re.compile(r"^(j_bip_r_)?(shoulder|clavicle)[._]?r?$|^[r][._](shoulder|clavicle)$"), {"z": (46, 30.0), "y": (47, 30.0)}),
    (re.compile(r"^(j_bip_r_)?(upper_?arm|arm)[._]?r?$|^[r][._](upper_?arm|arm)$"), {"z": (48, 90.0), "y": (49, 90.0), "x": (50, 90.0)}),
    (re.compile(r"^(j_bip_r_)?(lower_?arm|forearm|elbow)[._]?r?$|^[r][._](lower_?arm|forearm|elbow)$"), {"z": (51, 80.0), "x": (52, 80.0)}),
    (re.compile(r"^(j_bip_r_)?(hand|wrist)[._]?r?$|^[r][._](hand|wrist)$"), {"z": (53, 60.0), "y": (54, 40.0)}),
]


def _is_hips_bone_path(path: str) -> bool:
    if not path:
        return False
    leaf = path.strip().split("/")[-1].lower()
    leaf_clean = re.sub(r"[\s\-]+", "_", leaf)
    return bool(re.search(r"^(j_bip_c_)?(hips|pelvis|root)$", leaf_clean))


def _resolve_generic_bone_path(path: str) -> Dict[str, Tuple[int, float]]:
    if not path:
        return {}
    leaf = path.strip().split("/")[-1].lower()
    leaf_clean = re.sub(r"[\s\-]+", "_", leaf)

    if _is_hips_bone_path(path):
        return {
            "x": (CHANNEL_ROOT_PITCH, 180.0),
            "z": (CHANNEL_ROOT_ROLL, 180.0),
            "y": (CHANNEL_ROOT_YAW, 180.0),
        }

    side_idx = None
    path_low = path.lower()
    if any(tok in path_low for tok in ("left", "_l", ".l", "l_", "l.")):
        side_idx = 0
    elif any(tok in path_low for tok in ("right", "_r", ".r", "r_", "r.")):
        side_idx = 1

    if side_idx is not None:
        finger_map = {
            "thumb": 0,
            "index": 1,
            "middle": 2,
            "ring": 3,
            "little": 4,
            "pinky": 4,
        }
        for f_key, f_offset in finger_map.items():
            if f_key in leaf_clean:
                seg = 1
                if any(k in leaf_clean for k in ("3", "distal", "tip")):
                    seg = 3
                elif any(k in leaf_clean for k in ("2", "intermediate", "middle_2", "mid")):
                    seg = 2
                else:
                    seg = 1

                base_u_idx = 55 + (side_idx * 20) + (f_offset * 4)
                if seg == 1:
                    ch_stretch = UNITY_IDX_TO_CHANNEL[base_u_idx + 0]
                    ch_spread = UNITY_IDX_TO_CHANNEL[base_u_idx + 1]
                    return {"z": (ch_stretch, 75.0), "x": (ch_stretch, 75.0), "y": (ch_spread, 30.0)}
                elif seg == 2:
                    ch_stretch = UNITY_IDX_TO_CHANNEL[base_u_idx + 2]
                    return {"z": (ch_stretch, 75.0), "x": (ch_stretch, 75.0)}
                else:
                    ch_stretch = UNITY_IDX_TO_CHANNEL[base_u_idx + 3]
                    return {"z": (ch_stretch, 75.0), "x": (ch_stretch, 75.0)}

    for pattern, axis_to_u_idx in BONE_TRANSFORM_TO_UNITY_MUSCLE:
        if pattern.search(leaf_clean):
            out: Dict[str, Tuple[int, float]] = {}
            for ax, (u_idx, deg_scale) in axis_to_u_idx.items():
                if u_idx in UNITY_IDX_TO_CHANNEL:
                    out[ax] = (UNITY_IDX_TO_CHANNEL[u_idx], deg_scale)
            return out

    return {}


def _extract_yaml_section(text: str, section_name: str) -> str:
    pattern = re.compile(
        rf"^  {re.escape(section_name)}:\s*\n(.*?)(?=^  [a-zA-Z0-9_]+:|\Z)",
        re.MULTILINE | re.DOTALL,
    )
    m = pattern.search(text)
    return m.group(1) if m else ""


ROOT_ATTR_ALIASES: Dict[str, str] = {
    "roott.y": "RootT.y",
    "animator.roott.y": "RootT.y",
    "motiont.y": "RootT.y",
    "rootq.x": "RootQ.x",
    "rootq.y": "RootQ.y",
    "rootq.z": "RootQ.z",
    "rootq.w": "RootQ.w",
    "animator.rootq.x": "RootQ.x",
    "animator.rootq.y": "RootQ.y",
    "animator.rootq.z": "RootQ.z",
    "animator.rootq.w": "RootQ.w",
    "motionq.x": "RootQ.x",
    "motionq.y": "RootQ.y",
    "motionq.z": "RootQ.z",
    "motionq.w": "RootQ.w",
}


def _parse_float_or_editor_curves_section(
    section_text: str,
    curves_out: Dict[int, AnimCurve],
    raw_root_curves: Dict[str, List[Keyframe]],
) -> float:
    max_time = 0.0
    if not section_text.strip():
        return max_time

    entries = re.split(r"(?m)^  -\s+", section_text)

    kf_multiline_re = re.compile(
        r"time:\s*([^\s\n,}]+)\s*\n"
        r"\s*value:\s*([^\s\n,}]+)"
        r"(?:\s*\n\s*inSlope:\s*([^\s\n,}]+))?"
        r"(?:\s*\n\s*outSlope:\s*([^\s\n,}]+))?",
        re.DOTALL,
    )
    kf_inline_re = re.compile(
        r"\{\s*(?:serializedVersion:\s*\d+\s*,\s*)?"
        r"time:\s*([^,}]+)\s*,\s*value:\s*([^,}]+)"
        r"(?:\s*,\s*inSlope:\s*([^,}]+))?"
        r"(?:\s*,\s*outSlope:\s*([^,}]+))?",
    )

    for entry in entries:
        if not entry.strip():
            continue

        attr_m = re.search(r"^\s*attribute:\s*(.+)$", entry, re.MULTILINE)
        path_m = re.search(r"^\s*path:\s*(.*)$", entry, re.MULTILINE)
        if not attr_m:
            continue

        raw_attr = attr_m.group(1).strip().strip("'\"")
        raw_path = path_m.group(1).strip().strip("'\"") if path_m else ""

        root_canonical = ROOT_ATTR_ALIASES.get(raw_attr.lower())
        if not root_canonical and _is_hips_bone_path(raw_path):
            low_attr = raw_attr.lower()
            if low_attr in ("m_localposition.y", "localposition.y"):
                root_canonical = "RootT.y"
            elif low_attr.endswith("localrotation.x"):
                root_canonical = "RootQ.x"
            elif low_attr.endswith("localrotation.y"):
                root_canonical = "RootQ.y"
            elif low_attr.endswith("localrotation.z"):
                root_canonical = "RootQ.z"
            elif low_attr.endswith("localrotation.w"):
                root_canonical = "RootQ.w"

        ch_id = resolve_muscle_channel_by_attr(raw_attr) if not root_canonical else None
        scale_div = 1.0

        if ch_id is None and not root_canonical and ("Euler" in raw_attr or "localEuler" in raw_attr) and raw_path:
            axis = raw_attr.split(".")[-1].lower()
            axis_map = _resolve_generic_bone_path(raw_path)
            if axis in axis_map:
                ch_id, scale_div = axis_map[axis]

        if ch_id is None and not root_canonical:
            continue

        kfs: List[Keyframe] = []
        for km in kf_multiline_re.finditer(entry):
            t_val = _parse_float(km.group(1), 0.0)
            v_val = _parse_float(km.group(2), 0.0)
            if scale_div != 1.0:
                v_val = _wrap_deg(v_val) / scale_div
            in_s = _parse_float(km.group(3) or "0", 0.0) / scale_div
            out_s = _parse_float(km.group(4) or "0", 0.0) / scale_div
            kfs.append(Keyframe(time=t_val, value=v_val, in_slope=in_s, out_slope=out_s))
            if t_val > max_time:
                max_time = t_val

        if not kfs:
            for km in kf_inline_re.finditer(entry):
                t_val = _parse_float(km.group(1), 0.0)
                v_val = _parse_float(km.group(2), 0.0)
                if scale_div != 1.0:
                    v_val = _wrap_deg(v_val) / scale_div
                in_s = _parse_float(km.group(3) or "0", 0.0) / scale_div
                out_s = _parse_float(km.group(4) or "0", 0.0) / scale_div
                kfs.append(Keyframe(time=t_val, value=v_val, in_slope=in_s, out_slope=out_s))
                if t_val > max_time:
                    max_time = t_val

        if kfs:
            kfs.sort(key=lambda k: k.time)
            if root_canonical:
                raw_root_curves[root_canonical] = kfs
            elif ch_id is not None:
                curves_out[ch_id] = AnimCurve(channel_id=ch_id, attribute=raw_attr, keyframes=kfs)

    return max_time


def _parse_muscle_clip_baked_data(
    text: str,
    sample_rate: float,
    curves_out: Dict[int, AnimCurve],
    raw_root_curves: Dict[str, List[Keyframe]],
) -> float:
    max_time = 0.0
    binding_section = _extract_yaml_section(text, "m_ClipBindingConstant")
    muscle_section = _extract_yaml_section(text, "m_MuscleClip")
    if not muscle_section:
        return max_time

    raw_bindings: List[Tuple[int, int, int, int]] = []
    if binding_section:
        gb_entries = re.split(r"(?m)^    -\s+", binding_section)
        for gb in gb_entries[1:]:
            type_m = re.search(r"typeID:\s*(\d+)", gb)
            custom_m = re.search(r"customType:\s*(\d+)", gb)
            attr_m = re.search(r"attribute:\s*(\d+)", gb)
            is_pptr_m = re.search(r"isPPtrCurve:\s*(\d+)", gb)

            type_id = int(type_m.group(1)) if type_m else 0
            custom_type = int(custom_m.group(1)) if custom_m else 0
            attr_id = int(attr_m.group(1)) if attr_m else -1
            is_pptr = int(is_pptr_m.group(1)) if is_pptr_m else 0
            raw_bindings.append((type_id, custom_type, attr_id, is_pptr))

    binding_targets: List[Optional[object]] = []
    root_attr_map = {
        1: "RootT.y",
        3: "RootQ.x",
        4: "RootQ.y",
        5: "RootQ.z",
        6: "RootQ.w",
    }

    for type_id, custom_type, attr_id, is_pptr in raw_bindings:
        if is_pptr != 0:
            continue
        if type_id == 4:
            num_floats = 4 if attr_id == 2 else 3
            binding_targets.extend([None] * num_floats)
        elif type_id == 95 and custom_type == 8:
            if attr_id in root_attr_map:
                binding_targets.append(root_attr_map[attr_id])
            elif 7 <= attr_id <= 101:
                u_idx = attr_id - 7
                binding_targets.append(UNITY_IDX_TO_CHANNEL.get(u_idx))
            else:
                binding_targets.append(None)
        else:
            binding_targets.append(None)

    streamed_curve_count = 0
    sc_m = re.search(r"m_StreamedClip:.*?curveCount:\s*(\d+)", muscle_section, re.DOTALL)
    if sc_m:
        streamed_curve_count = int(sc_m.group(1))

    dense_frame_count = 0
    dense_curve_count = 0
    dense_sample_rate = sample_rate
    dense_begin_time = 0.0
    dense_samples: List[float] = []

    dc_m = re.search(
        r"m_DenseClip:\s*\n"
        r"\s*m_FrameCount:\s*(\d+)\s*\n"
        r"\s*m_CurveCount:\s*(\d+)\s*\n"
        r"\s*m_SampleRate:\s*([0-9.eE+-]+)\s*\n"
        r"\s*m_BeginTime:\s*([0-9.eE+-]+)\s*\n"
        r"\s*m_SampleArray:\s*\[(.*?)\]",
        muscle_section,
        re.DOTALL,
    )
    if dc_m:
        dense_frame_count = int(dc_m.group(1))
        dense_curve_count = int(dc_m.group(2))
        dense_sample_rate = _parse_float(dc_m.group(3), sample_rate)
        dense_begin_time = _parse_float(dc_m.group(4), 0.0)
        raw_arr = dc_m.group(5).strip()
        if raw_arr:
            dense_samples = [_parse_float(x, 0.0) for x in raw_arr.split(",") if x.strip()]

    constant_data: List[float] = []
    cc_m = re.search(r"m_ConstantClip:\s*\n\s*data:\s*\[(.*?)\]", muscle_section, re.DOTALL)
    if cc_m:
        raw_cc = cc_m.group(1).strip()
        if raw_cc:
            constant_data = [_parse_float(x, 0.0) for x in raw_cc.split(",") if x.strip()]

    total_curves = streamed_curve_count + dense_curve_count + len(constant_data)
    if not binding_targets and total_curves > 0:
        root_slots: List[Optional[object]] = [None, "RootT.y", None, "RootQ.x", "RootQ.y", "RootQ.z", "RootQ.w"]
        if total_curves >= 102:
            binding_targets = root_slots + [UNITY_IDX_TO_CHANNEL.get(i) for i in range(95)] + [None] * max(0, total_curves - 102)
        elif total_curves >= 95:
            binding_targets = [UNITY_IDX_TO_CHANNEL.get(i) for i in range(95)]

    if dense_frame_count > 0 and dense_curve_count > 0 and dense_samples:
        dt = 1.0 / max(1.0, dense_sample_rate)
        for c_idx in range(dense_curve_count):
            global_curve_idx = streamed_curve_count + c_idx
            if global_curve_idx >= len(binding_targets):
                break
            target = binding_targets[global_curve_idx]
            if target is None:
                continue
            kfs: List[Keyframe] = []
            for f_idx in range(dense_frame_count):
                sample_pos = f_idx * dense_curve_count + c_idx
                if sample_pos < len(dense_samples):
                    t_val = dense_begin_time + f_idx * dt
                    val = dense_samples[sample_pos]
                    kfs.append(Keyframe(time=t_val, value=val, in_slope=0.0, out_slope=0.0))
                    if t_val > max_time:
                        max_time = t_val
            if kfs:
                if isinstance(target, int) and target not in curves_out:
                    curves_out[target] = AnimCurve(
                        channel_id=target,
                        attribute=MUSCLE_TABLE[target - 1].human_name,
                        keyframes=kfs,
                    )
                elif isinstance(target, str) and target not in raw_root_curves:
                    raw_root_curves[target] = kfs

    if constant_data:
        const_start_idx = streamed_curve_count + dense_curve_count
        for c_offset, val in enumerate(constant_data):
            global_curve_idx = const_start_idx + c_offset
            if global_curve_idx >= len(binding_targets):
                break
            target = binding_targets[global_curve_idx]
            if target is None:
                continue
            if isinstance(target, int) and target not in curves_out:
                curves_out[target] = AnimCurve(
                    channel_id=target,
                    attribute=MUSCLE_TABLE[target - 1].human_name,
                    keyframes=[Keyframe(time=0.0, value=val, in_slope=0.0, out_slope=0.0)],
                )
            elif isinstance(target, str) and target not in raw_root_curves:
                raw_root_curves[target] = [Keyframe(time=0.0, value=val, in_slope=0.0, out_slope=0.0)]

    if streamed_curve_count > 0:
        sc_data_m = re.search(r"m_StreamedClip:\s*\n\s*data:\s*\[(.*?)\]", muscle_section, re.DOTALL)
        if sc_data_m and sc_data_m.group(1).strip():
            words = [int(x.strip()) & 0xFFFFFFFF for x in sc_data_m.group(1).split(",") if x.strip()]
            idx = 0
            n_words = len(words)
            while idx + 2 <= n_words:
                time_bits = words[idx]
                frame_time = struct.unpack("<f", struct.pack("<I", time_bits))[0]
                count = words[idx + 1]
                idx += 2
                if count > 500 or idx + (count * 5) > n_words:
                    break
                is_valid_time = (not math.isnan(frame_time)) and (frame_time <= 10000.0)
                t_clamped = 0.0 if frame_time < 0.0 else frame_time
                for _ in range(count):
                    c_index = words[idx]
                    val = struct.unpack("<f", struct.pack("<I", words[idx + 4]))[0]
                    idx += 5
                    if is_valid_time and 0 <= c_index < len(binding_targets):
                        target = binding_targets[c_index]
                        if isinstance(target, int) and not math.isnan(val) and abs(val) <= 2.5:
                            if target not in curves_out:
                                curves_out[target] = AnimCurve(
                                    channel_id=target,
                                    attribute=MUSCLE_TABLE[target - 1].human_name,
                                    keyframes=[],
                                )
                            curves_out[target].keyframes.append(
                                Keyframe(time=t_clamped, value=val, in_slope=0.0, out_slope=0.0)
                            )
                            if t_clamped > max_time:
                                max_time = t_clamped
                        elif isinstance(target, str) and not math.isnan(val) and abs(val) <= 10.0:
                            raw_root_curves.setdefault(target, []).append(
                                Keyframe(time=t_clamped, value=val, in_slope=0.0, out_slope=0.0)
                            )

    startx_block_m = re.search(r"m_StartX:\s*\n\s*t:\s*\{([^}]+)\}\s*\n\s*q:\s*\{([^}]+)\}", muscle_section, re.DOTALL)
    if startx_block_m:
        t_inner = startx_block_m.group(1)
        q_inner = startx_block_m.group(2)
        ty_m = re.search(r"y:\s*([^,\s}]+)", t_inner)
        qx_m = re.search(r"x:\s*([^,\s}]+)", q_inner)
        qy_m = re.search(r"y:\s*([^,\s}]+)", q_inner)
        qz_m = re.search(r"z:\s*([^,\s}]+)", q_inner)
        qw_m = re.search(r"w:\s*([^,\s}]+)", q_inner)

        if ty_m and "RootT.y" not in raw_root_curves:
            ty = _parse_float(ty_m.group(1), STANDING_HIP_HEIGHT_NORM)
            if abs(ty - STANDING_HIP_HEIGHT_NORM) > 0.02:
                raw_root_curves["RootT.y"] = [Keyframe(time=0.0, value=ty)]

        if qx_m and qy_m and qz_m and qw_m and "RootQ.w" not in raw_root_curves:
            qx = _parse_float(qx_m.group(1), 0.0)
            qy = _parse_float(qy_m.group(1), 0.0)
            qz = _parse_float(qz_m.group(1), 0.0)
            qw = _parse_float(qw_m.group(1), 1.0)
            if (qx * qx + qy * qy + qz * qz + qw * qw) > 0.1:
                raw_root_curves["RootQ.x"] = [Keyframe(time=0.0, value=qx)]
                raw_root_curves["RootQ.y"] = [Keyframe(time=0.0, value=qy)]
                raw_root_curves["RootQ.z"] = [Keyframe(time=0.0, value=qz)]
                raw_root_curves["RootQ.w"] = [Keyframe(time=0.0, value=qw)]

    return max_time


def _parse_rotation_and_euler_curves(
    text: str,
    curves_out: Dict[int, AnimCurve],
) -> float:
    max_time = 0.0

    pos_section = _extract_yaml_section(text, "m_PositionCurves")
    if pos_section.strip() and CHANNEL_ROOT_HEIGHT not in curves_out:
        entries = re.split(r"(?m)^  -\s+", pos_section)
        vec3_kf_re = re.compile(
            r"time:\s*([^\s\n,}]+)\s*\n"
            r"\s*value:\s*\{\s*x:\s*([^,}]+),\s*y:\s*([^,}]+),\s*z:\s*([^}]+)\}",
            re.DOTALL,
        )
        for entry in entries:
            path_m = re.search(r"^\s*path:\s*(.+)$", entry, re.MULTILINE)
            if not path_m or not _is_hips_bone_path(path_m.group(1).strip().strip("'\"")):
                continue
            y_kfs: List[Keyframe] = []
            for km in vec3_kf_re.finditer(entry):
                t_val = _parse_float(km.group(1), 0.0)
                vy = _parse_float(km.group(3), STANDING_HIP_HEIGHT_NORM)
                y_kfs.append(Keyframe(time=t_val, value=_norm_root_height_offset(vy)))
            if y_kfs:
                curves_out[CHANNEL_ROOT_HEIGHT] = AnimCurve(
                    channel_id=CHANNEL_ROOT_HEIGHT, attribute="RootHeight", keyframes=y_kfs
                )

    euler_section = _extract_yaml_section(text, "m_EulerCurves")
    if euler_section.strip():
        entries = re.split(r"(?m)^  -\s+", euler_section)
        vec3_kf_re = re.compile(
            r"time:\s*([^\s\n,}]+)\s*\n"
            r"\s*value:\s*\{\s*x:\s*([^,}]+),\s*y:\s*([^,}]+),\s*z:\s*([^}]+)\}",
            re.DOTALL,
        )
        for entry in entries:
            path_m = re.search(r"^\s*path:\s*(.+)$", entry, re.MULTILINE)
            if not path_m:
                continue
            raw_path = path_m.group(1).strip().strip("'\"")
            axis_map = _resolve_generic_bone_path(raw_path)
            if not axis_map:
                continue

            axis_kfs: Dict[str, List[Keyframe]] = {"x": [], "y": [], "z": []}
            for km in vec3_kf_re.finditer(entry):
                t_val = _parse_float(km.group(1), 0.0)
                vx = _wrap_deg(_parse_float(km.group(2), 0.0))
                vy = _wrap_deg(_parse_float(km.group(3), 0.0))
                vz = _wrap_deg(_parse_float(km.group(4), 0.0))
                axis_kfs["x"].append(Keyframe(time=t_val, value=vx))
                axis_kfs["y"].append(Keyframe(time=t_val, value=vy))
                axis_kfs["z"].append(Keyframe(time=t_val, value=vz))
                if t_val > max_time:
                    max_time = t_val

            for ax, (ch_id, deg_scale) in axis_map.items():
                if ch_id not in curves_out and axis_kfs[ax]:
                    scaled = [
                        Keyframe(time=k.time, value=max(-1.0, min(1.0, k.value / deg_scale)))
                        for k in axis_kfs[ax]
                    ]
                    curves_out[ch_id] = AnimCurve(
                        channel_id=ch_id,
                        attribute=MUSCLE_TABLE[ch_id - 1].human_name,
                        keyframes=scaled,
                    )

    rot_section = _extract_yaml_section(text, "m_RotationCurves")
    if rot_section.strip():
        entries = re.split(r"(?m)^  -\s+", rot_section)
        quat_kf_re = re.compile(
            r"time:\s*([^\s\n,}]+)\s*\n"
            r"\s*value:\s*\{\s*x:\s*([^,}]+),\s*y:\s*([^,}]+),\s*z:\s*([^,}]+),\s*w:\s*([^}]+)\}",
            re.DOTALL,
        )
        for entry in entries:
            path_m = re.search(r"^\s*path:\s*(.+)$", entry, re.MULTILINE)
            if not path_m:
                continue
            raw_path = path_m.group(1).strip().strip("'\"")
            axis_map = _resolve_generic_bone_path(raw_path)
            if not axis_map:
                continue

            axis_kfs = {"x": [], "y": [], "z": []}
            for km in quat_kf_re.finditer(entry):
                t_val = _parse_float(km.group(1), 0.0)
                qx = _parse_float(km.group(2), 0.0)
                qy = _parse_float(km.group(3), 0.0)
                qz = _parse_float(km.group(4), 0.0)
                qw = _parse_float(km.group(5), 1.0)
                if _is_hips_bone_path(raw_path):
                    ex, ey, ez = _decompose_root_quat_to_yxz_deg(qx, qy, qz, qw)
                else:
                    ex, ey, ez = _quat_to_euler_deg(qx, qy, qz, qw)
                axis_kfs["x"].append(Keyframe(time=t_val, value=ex))
                axis_kfs["y"].append(Keyframe(time=t_val, value=ey))
                axis_kfs["z"].append(Keyframe(time=t_val, value=ez))
                if t_val > max_time:
                    max_time = t_val

            for ax, (ch_id, deg_scale) in axis_map.items():
                if ch_id not in curves_out and axis_kfs[ax]:
                    scaled = [
                        Keyframe(time=k.time, value=max(-1.0, min(1.0, k.value / deg_scale)))
                        for k in axis_kfs[ax]
                    ]
                    curves_out[ch_id] = AnimCurve(
                        channel_id=ch_id,
                        attribute=MUSCLE_TABLE[ch_id - 1].human_name,
                        keyframes=scaled,
                    )

    return max_time


def _parse_unity_anim_file_uncached(filepath: str) -> ParsedAnimation:
    with open(filepath, "rb") as bf:
        raw_bytes = bf.read()

    if raw_bytes[:8].startswith(b"UnityFS") or (b"%YAML" not in raw_bytes[:256] and not raw_bytes.lstrip().startswith(b"{")):
        raise ValueError(
            "此 .anim 檔案為 Unity 二進位 (Binary) 序列化格式。\n"
            "請在 Unity 的 Edit -> Project Settings -> Editor 將 Asset Serialization 設為 Force Text，\n"
            "或使用 Tools -> Minito_OSCPOSE -> 匯出選取的動作至 AvaterPose 工具轉換。"
        )

    text = raw_bytes.decode("utf-8", errors="ignore").replace("\r\n", "\n").replace("\r", "\n")
    raw_root_curves: Dict[str, List[Keyframe]] = {}

    if text.lstrip().startswith("{"):
        data = json.loads(text)
        name = data.get("name", os.path.basename(filepath))
        duration = float(data.get("duration", 1.0))
        sample_rate = float(data.get("sample_rate", 60.0))
        curves: Dict[int, AnimCurve] = {}
        for attr_name, kfs in data.get("curves", {}).items():
            root_can = ROOT_ATTR_ALIASES.get(attr_name.lower())
            ch_id = resolve_muscle_channel_by_attr(attr_name) if not root_can else None
            if not ch_id and not root_can:
                continue
            kf_list: List[Keyframe] = []
            for kf in kfs:
                if isinstance(kf, (int, float)):
                    kf_list.append(Keyframe(time=0.0, value=float(kf)))
                else:
                    kf_list.append(
                        Keyframe(
                            time=float(kf.get("time", 0.0)),
                            value=float(kf.get("value", 0.0)),
                            in_slope=float(kf.get("in_slope", 0.0)),
                            out_slope=float(kf.get("out_slope", 0.0)),
                        )
                    )
            if root_can:
                raw_root_curves[root_can] = kf_list
            elif ch_id is not None:
                curves[ch_id] = AnimCurve(channel_id=ch_id, attribute=attr_name, keyframes=kf_list)

        _inject_root_quat_and_height_curves(raw_root_curves, curves)
        return ParsedAnimation(
            name=name,
            duration=max(0.0167, duration),
            sample_rate=sample_rate,
            curves=curves,
            source_format="JSON Pose",
        )

    name_match = re.search(r"m_Name:\s*(.+)", text)
    clip_name = name_match.group(1).strip().strip("'\"") if name_match else os.path.splitext(os.path.basename(filepath))[0]

    sr_match = re.search(r"m_SampleRate:\s*([0-9.]+)", text)
    sample_rate = float(sr_match.group(1)) if sr_match else 60.0

    curves = {}
    max_time = 0.0
    detected_formats: List[str] = []

    float_sec = _extract_yaml_section(text, "m_FloatCurves")
    editor_sec = _extract_yaml_section(text, "m_EditorCurves")
    t1 = _parse_float_or_editor_curves_section(float_sec, curves, raw_root_curves)
    t2 = _parse_float_or_editor_curves_section(editor_sec, curves, raw_root_curves)
    max_time = max(max_time, t1, t2)
    if curves:
        detected_formats.append("Float/EditorCurves")

    before_baked = len(curves)
    t3 = _parse_muscle_clip_baked_data(text, sample_rate, curves, raw_root_curves)
    max_time = max(max_time, t3)
    if len(curves) > before_baked:
        detected_formats.append("Baked MuscleClip")

    _inject_root_quat_and_height_curves(raw_root_curves, curves)

    before_rot = len(curves)
    t4 = _parse_rotation_and_euler_curves(text, curves)
    max_time = max(max_time, t4)
    if len(curves) > before_rot and "Bone Rotation/Euler" not in detected_formats:
        detected_formats.append("Bone Rotation/Euler")

    stop_time_match = re.search(r"m_StopTime:\s*([0-9.eE+-]+)", text)
    if stop_time_match:
        stop_t = _parse_float(stop_time_match.group(1), 0.0)
        if 0.0 < stop_t < 3600.0:
            max_time = max(max_time, stop_t)

    fmt_label = " + ".join(detected_formats) if detected_formats else "Unknown"
    return ParsedAnimation(
        name=clip_name,
        duration=max(0.0167, max_time),
        sample_rate=sample_rate,
        curves=curves,
        source_format=fmt_label,
    )


def parse_unity_anim_file(filepath: str, use_cache: bool = True) -> ParsedAnimation:
    """
    Parses a Unity `.anim` or `.json` pose file with automatic two-tier caching:
      - Tier 1: In-Memory RAM cache (`0.001 ms`) keyed by `(norm_path, st_mtime_ns, st_size)`.
      - Tier 2: Persistent On-Disk compressed cache (`<AvaterPose>/.minito_cache/anims/<sha1>.mcache`, `< 0.4 ms`).
      - Automatically invalidates and updates whenever the `.anim` file is modified!
    """
    if use_cache and "GLOBAL_CACHE_MANAGER" in globals():
        return GLOBAL_CACHE_MANAGER.load_or_parse_anim(filepath)
    return _parse_unity_anim_file_uncached(filepath)


def create_builtin_demo_animation() -> ParsedAnimation:
    curves: Dict[int, AnimCurve] = {}
    duration = 3.0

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
    for ch_id in range(50, 90):
        m = MUSCLE_TABLE[ch_id - 1]
        if "Spread" in m.human_name:
            demo_specs.append((ch_id, m.human_name, [(0.0, 0.0), (3.0, 0.0)]))
        else:
            phase = (ch_id - 50) * 0.12
            demo_specs.append(
                (
                    ch_id,
                    m.human_name,
                    [
                        (0.0, 0.25 + math.sin(phase) * 0.45),
                        (1.5, 0.25 + math.sin(phase + math.pi) * 0.45),
                        (3.0, 0.25 + math.sin(phase) * 0.45),
                    ],
                )
            )

    for ch_id, attr, pts in demo_specs:
        kfs = [Keyframe(time=t, value=v, in_slope=0.0, out_slope=0.0) for t, v in pts]
        curves[ch_id] = AnimCurve(channel_id=ch_id, attribute=attr, keyframes=kfs)

    return ParsedAnimation(
        name="BuiltIn_Wave_And_Fingers_Demo",
        duration=duration,
        sample_rate=60.0,
        curves=curves,
        source_format="Built-In Demo",
    )


# ==============================================================================
# 5. `AvaterPose` DIRECTORY SCANNER, `cover.jpg` RESOLVER & COVER GENERATOR
# ==============================================================================

@dataclass
class PoseFileEntry:
    display_name: str
    filepath: str
    category: str


@dataclass
class CategoryInfo:
    category_name: str
    folder_path: str
    entries: List[PoseFileEntry]
    cover_path: Optional[str] = None
    is_all_bucket: bool = False

    @property
    def has_custom_cover(self) -> bool:
        return bool(self.cover_path and os.path.isfile(self.cover_path))


def resolve_category_cover_path(folder_path: str) -> Optional[str]:
    if not folder_path or not os.path.isdir(folder_path):
        return None

    exact_jpg = os.path.join(folder_path, "cover.jpg")
    if os.path.isfile(exact_jpg) and os.path.getsize(exact_jpg) > 0:
        return exact_jpg

    try:
        files = os.listdir(folder_path)
    except OSError:
        return None

    lower_map = {f.lower(): f for f in files}
    for candidate in ("cover.jpg", "cover.jpeg", "cover.png"):
        if candidate in lower_map:
            full = os.path.join(folder_path, lower_map[candidate])
            if os.path.isfile(full) and os.path.getsize(full) > 0:
                return full

    return None


CONFIG_FILENAME = "minito_oscpose_config.json"


def get_application_base_dir() -> str:
    """
    Resolves the true local directory of the application:
      - When packaged by PyInstaller / Nuitka / cx_Freeze (`getattr(sys, "frozen", False)` is True):
        Uses `os.path.dirname(os.path.abspath(sys.executable))` (the folder where the `.exe` is located),
        NEVER `__file__` (which points inside the temporary `_MEIPASS` extraction dir or `_internal`).
      - On macOS `.app` bundles (`.../AppName.app/Contents/MacOS/AppName`):
        Resolves to the parent folder containing the `.app` bundle.
      - When running as a normal `.py` script:
        Uses `os.path.dirname(os.path.abspath(__file__))`.
    """
    env_base = os.environ.get("MINITO_APP_BASE_DIR", "").strip()
    if env_base:
        return os.path.abspath(env_base)

    if getattr(sys, "frozen", False) and getattr(sys, "executable", None):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        norm_exe_dir = exe_dir.replace("\\", "/")
        if sys.platform == "darwin" and ".app/Contents/MacOS" in norm_exe_dir:
            bundle_parent = os.path.abspath(os.path.join(exe_dir, "..", "..", ".."))
            if os.path.isdir(bundle_parent):
                return bundle_parent
        return exe_dir

    return os.path.dirname(os.path.abspath(__file__))


def get_config_file_path() -> str:
    """Returns the path to `minito_oscpose_config.json` in the local executable/script directory."""
    base_dir = get_application_base_dir()
    primary_cfg = os.path.join(base_dir, CONFIG_FILENAME)
    if os.path.isfile(primary_cfg) or os.access(base_dir, os.W_OK):
        return primary_cfg
    return os.path.expanduser(f"~/.{CONFIG_FILENAME}")


def load_user_config() -> Dict[str, object]:
    cfg_path = get_config_file_path()
    if os.path.isfile(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
    return {}


def save_user_config(cfg_updates: Dict[str, object]) -> str:
    cfg = load_user_config()
    cfg.update(cfg_updates)
    cfg_path = get_config_file_path()
    try:
        os.makedirs(os.path.dirname(os.path.abspath(cfg_path)), exist_ok=True)
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except OSError:
        fallback_path = os.path.expanduser(f"~/.{CONFIG_FILENAME}")
        with open(fallback_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        return fallback_path
    return cfg_path


def _has_any_anim_files(root_dir: str) -> bool:
    if not os.path.isdir(root_dir):
        return False
    for _dirpath, _dirnames, filenames in os.walk(root_dir):
        if any(fn.lower().endswith((".anim", ".json")) for fn in filenames):
            return True
    return False


def create_local_avaterpose_dir(base_dir: Optional[str] = None, populate_samples: bool = True) -> str:
    """
    Explicitly creates the `AvaterPose` directory in the local executable/script folder
    (or `base_dir` if provided), populates starter pose categories if empty, and saves it to config.
    """
    target_base = os.path.abspath(base_dir) if base_dir else get_application_base_dir()
    local_pose_dir = os.path.join(target_base, "AvaterPose")
    os.makedirs(local_pose_dir, exist_ok=True)
    if populate_samples and not _has_any_anim_files(local_pose_dir):
        _create_sample_avaterpose_library(local_pose_dir)
    save_user_config({"avaterpose_dir": local_pose_dir})
    return local_pose_dir


def set_custom_avaterpose_root_dir(custom_dir: str, create_if_missing: bool = True, populate_if_empty: bool = False) -> str:
    """
    Sets and persists a user-chosen `AvaterPose` root directory in `minito_oscpose_config.json`.
    """
    resolved = os.path.abspath(custom_dir.strip())
    if create_if_missing:
        os.makedirs(resolved, exist_ok=True)
    if populate_if_empty and not _has_any_anim_files(resolved):
        _create_sample_avaterpose_library(resolved)
    save_user_config({"avaterpose_dir": resolved})
    return resolved


def get_avaterpose_root_dir(custom_dir: Optional[str] = None) -> str:
    """
    Resolves, creates (if needed), and returns the active `AvaterPose` root folder:
      1. Explicit `custom_dir` argument if provided.
      2. Saved `"avaterpose_dir"` in `minito_oscpose_config.json` (if set by the user).
      3. Local `AvaterPose` (or `AvatarPose`) next to the packaged `.exe` (`get_application_base_dir()`)
         or in the current working directory (`os.getcwd()`).
      4. Automatically creates `<local_exe_dir>/AvaterPose` if it does not exist yet!
    """
    if custom_dir and custom_dir.strip():
        target = os.path.abspath(custom_dir.strip())
        os.makedirs(target, exist_ok=True)
        return target

    cfg = load_user_config()
    saved_dir = str(cfg.get("avaterpose_dir", "")).strip()
    if saved_dir:
        try:
            os.makedirs(saved_dir, exist_ok=True)
            if os.path.isdir(saved_dir):
                return os.path.abspath(saved_dir)
        except OSError:
            pass

    base_dir = get_application_base_dir()
    primary_path = os.path.join(base_dir, "AvaterPose")
    alt_path = os.path.join(base_dir, "AvatarPose")

    if os.path.isdir(primary_path):
        if not _has_any_anim_files(primary_path):
            _create_sample_avaterpose_library(primary_path)
        return primary_path
    if os.path.isdir(alt_path):
        if not _has_any_anim_files(alt_path):
            _create_sample_avaterpose_library(alt_path)
        return alt_path

    # Also check current working directory in case the user launched the .exe from another folder containing AvaterPose
    cwd = os.path.abspath(os.getcwd())
    if cwd != base_dir:
        cwd_primary = os.path.join(cwd, "AvaterPose")
        cwd_alt = os.path.join(cwd, "AvatarPose")
        if os.path.isdir(cwd_primary):
            return cwd_primary
        if os.path.isdir(cwd_alt):
            return cwd_alt

    # Otherwise create `AvaterPose` in the local executable directory (or CWD if exe dir is read-only)
    try:
        os.makedirs(primary_path, exist_ok=True)
        _create_sample_avaterpose_library(primary_path)
        return primary_path
    except OSError:
        fallback_cwd = os.path.join(cwd, "AvaterPose")
        os.makedirs(fallback_cwd, exist_ok=True)
        _create_sample_avaterpose_library(fallback_cwd)
        return fallback_cwd


def _create_sample_avaterpose_library(root_dir: str) -> None:
    samples = {
        "01_Standing_站姿": {
            "Cute_Peace_Pose.anim": {
                "RootT.y": 0.95,
                "RootQ.x": 0.0,
                "RootQ.y": 0.0,
                "RootQ.z": 0.0,
                "RootQ.w": 1.0,
                "Spine Front-Back": 0.05,
                "Chest Left-Right": 0.10,
                "Head Tilt Left-Right": -0.18,
                "Head Turn Left-Right": 0.12,
                "Left Upper Leg Front-Back": 0.55,
                "Left Lower Leg Stretch": 1.00,
                "Right Upper Leg Front-Back": 0.55,
                "Right Lower Leg Stretch": 1.00,
                "Left Arm Down-Up": -0.50,
                "Left Forearm Stretch": 0.85,
                "Right Arm Down-Up": 0.35,
                "Right Arm Front-Back": 0.40,
                "Right Forearm Stretch": -0.45,
                "RightHand.Thumb.1 Stretched": -0.5,
                "RightHand.Thumb.2 Stretched": -0.6,
                "RightHand.Index.1 Stretched": 0.7,
                "RightHand.Index.2 Stretched": 0.7,
                "RightHand.Index.3 Stretched": 0.7,
                "RightHand.Index.Spread": 0.35,
                "RightHand.Middle.1 Stretched": 0.7,
                "RightHand.Middle.2 Stretched": 0.7,
                "RightHand.Middle.3 Stretched": 0.7,
                "RightHand.Middle.Spread": -0.35,
                "RightHand.Ring.1 Stretched": -0.8,
                "RightHand.Ring.2 Stretched": -0.85,
                "RightHand.Ring.3 Stretched": -0.8,
                "RightHand.Little.1 Stretched": -0.8,
                "RightHand.Little.2 Stretched": -0.85,
                "RightHand.Little.3 Stretched": -0.8,
            },
            "Model_Hip_Sway.anim": {
                "RootT.y": 0.94,
                "RootQ.x": 0.0,
                "RootQ.y": 0.0,
                "RootQ.z": 0.0,
                "RootQ.w": 1.0,
                "Spine Left-Right": -0.18,
                "Chest Left-Right": 0.15,
                "Head Tilt Left-Right": 0.12,
                "Left Upper Leg Front-Back": 0.65,
                "Left Lower Leg Stretch": 0.75,
                "Right Upper Leg Front-Back": 0.55,
                "Right Upper Leg In-Out": -0.12,
                "Right Lower Leg Stretch": 1.00,
                "Left Arm Down-Up": -0.45,
                "Left Forearm Stretch": 0.50,
                "Right Arm Down-Up": -0.50,
                "Right Forearm Stretch": 0.90,
            },
        },
        "02_Sitting_坐姿": {
            "Relaxed_Sit_Pose.anim": {
                "RootT.y": 0.45,
                "RootQ.x": 0.0,
                "RootQ.y": 0.0,
                "RootQ.z": 0.0,
                "RootQ.w": 1.0,
                "Spine Front-Back": -0.10,
                "Chest Front-Back": 0.08,
                "Left Upper Leg Front-Back": 0.95,
                "Left Upper Leg In-Out": 0.10,
                "Left Lower Leg Stretch": -0.35,
                "Right Upper Leg Front-Back": 0.95,
                "Right Upper Leg In-Out": 0.10,
                "Right Lower Leg Stretch": -0.35,
                "Left Arm Down-Up": -0.45,
                "Left Forearm Stretch": 0.65,
                "Right Arm Down-Up": -0.45,
                "Right Forearm Stretch": 0.65,
            },
        },
        "03_Prone_And_Lying_臥姿與趴姿": {
            "Prone_Cute_Kick_趴姿托腮.anim": {
                "RootT.y": 0.18,
                "RootQ.x": 0.67559,
                "RootQ.y": 0.0,
                "RootQ.z": 0.0,
                "RootQ.w": 0.73728,
                "Spine Front-Back": -0.45,
                "Chest Front-Back": -0.40,
                "Neck Nod Down-Up": -0.35,
                "Head Nod Down-Up": -0.25,
                "Left Upper Leg Front-Back": 0.45,
                "Left Lower Leg Stretch": -0.25,
                "Right Upper Leg Front-Back": 0.50,
                "Right Lower Leg Stretch": 0.40,
                "Left Arm Down-Up": 0.45,
                "Left Arm Front-Back": 0.60,
                "Left Forearm Stretch": -0.75,
                "Right Arm Down-Up": 0.45,
                "Right Arm Front-Back": 0.60,
                "Right Forearm Stretch": -0.75,
            },
            "Supine_Sleep_仰臥平躺.anim": {
                "RootT.y": 0.15,
                "RootQ.x": -0.69466,
                "RootQ.y": 0.0,
                "RootQ.z": 0.0,
                "RootQ.w": 0.71934,
                "Spine Front-Back": 0.05,
                "Chest Front-Back": 0.05,
                "Head Turn Left-Right": 0.15,
                "Left Upper Leg Front-Back": 0.55,
                "Left Lower Leg Stretch": 0.95,
                "Right Upper Leg Front-Back": 0.55,
                "Right Lower Leg Stretch": 0.95,
                "Left Arm Down-Up": -0.45,
                "Left Forearm Stretch": 0.75,
                "Right Arm Down-Up": -0.45,
                "Right Forearm Stretch": 0.75,
            },
        },
    }

    for folder_name, files_dict in samples.items():
        cat_dir = os.path.join(root_dir, folder_name)
        os.makedirs(cat_dir, exist_ok=True)
        for filename, muscle_dict in files_dict.items():
            fpath = os.path.join(cat_dir, filename)
            clip_title = os.path.splitext(filename)[0]
            lines = [
                "%YAML 1.1",
                "%TAG !u! tag:unity3d.com,2011:",
                "--- !u!74 &7400000",
                "AnimationClip:",
                f"  m_Name: {clip_title}",
                "  m_SampleRate: 60",
                "  m_MuscleClip:",
                "    m_StopTime: 0.016666668",
                "  m_FloatCurves:",
            ]
            for attr, val in muscle_dict.items():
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
                    f"    attribute: {attr}",
                    "    path: ",
                    "    classID: 95",
                    "    script: {fileID: 0}",
                ])
            if not os.path.isfile(fpath):
                with open(fpath, "w", encoding="utf-8") as f:
                    f.write("\n".join(lines) + "\n")


def scan_avaterpose_directory(root_dir: str) -> Dict[str, List[PoseFileEntry]]:
    categories: Dict[str, List[PoseFileEntry]] = {}
    if not os.path.isdir(root_dir):
        return categories

    for dirpath, dirnames, filenames in os.walk(root_dir):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        rel_dir = os.path.relpath(dirpath, root_dir)
        category_name = "[根目錄 Root]" if rel_dir == "." else rel_dir.replace("\\", " / ")

        anim_files = sorted(
            f for f in filenames if f.lower().endswith((".anim", ".json"))
        )
        if not anim_files:
            continue

        entries: List[PoseFileEntry] = []
        for fname in anim_files:
            full_path = os.path.join(dirpath, fname)
            disp = os.path.splitext(fname)[0]
            entries.append(PoseFileEntry(display_name=disp, filepath=full_path, category=category_name))

        categories[category_name] = entries

    return categories


def scan_avaterpose_categories_with_covers(root_dir: str, use_cache: bool = True) -> List[CategoryInfo]:
    if use_cache and "GLOBAL_CACHE_MANAGER" in globals():
        cached_cats = GLOBAL_CACHE_MANAGER.load_cached_category_infos(root_dir)
        if cached_cats is not None:
            return cached_cats

    raw_map = scan_avaterpose_directory(root_dir)
    all_entries: List[PoseFileEntry] = []
    category_infos: List[CategoryInfo] = []

    for cat_name, entries in raw_map.items():
        all_entries.extend(entries)
        if cat_name == "[根目錄 Root]":
            folder_path = root_dir
        else:
            rel_os_path = cat_name.replace(" / ", os.sep)
            folder_path = os.path.join(root_dir, rel_os_path)
        cover_path = resolve_category_cover_path(folder_path)
        category_infos.append(
            CategoryInfo(
                category_name=cat_name,
                folder_path=folder_path,
                entries=entries,
                cover_path=cover_path,
                is_all_bucket=False,
            )
        )

    # Also include immediate subfolders inside `root_dir` even if the user has not dropped `.anim` files in yet
    if os.path.isdir(root_dir):
        existing_folders = {os.path.normcase(os.path.abspath(c.folder_path)) for c in category_infos}
        try:
            for item in sorted(os.listdir(root_dir)):
                sub_full = os.path.join(root_dir, item)
                if os.path.isdir(sub_full) and not item.startswith("."):
                    norm_sub = os.path.normcase(os.path.abspath(sub_full))
                    if norm_sub not in existing_folders:
                        category_infos.append(
                            CategoryInfo(
                                category_name=item,
                                folder_path=sub_full,
                                entries=[],
                                cover_path=resolve_category_cover_path(sub_full),
                                is_all_bucket=False,
                            )
                        )
                        existing_folders.add(norm_sub)
        except OSError:
            pass

    root_cover = resolve_category_cover_path(root_dir)
    all_info = CategoryInfo(
        category_name="全部動作 (All Poses)",
        folder_path=root_dir,
        entries=all_entries,
        cover_path=root_cover,
        is_all_bucket=True,
    )
    result = [all_info] + category_infos
    if "GLOBAL_CACHE_MANAGER" in globals():
        GLOBAL_CACHE_MANAGER.save_cached_category_infos(root_dir, result)
    return result


def filter_categories_by_query(
    categories: List[CategoryInfo],
    query: str,
) -> List[CategoryInfo]:
    """
    Fast search filter for Category Folders (`Layer 1 · 分類封面`):
      - Supports case-insensitive multi-keyword search (space-separated).
      - Matches category folder name (`category_name`), folder basename, or any `.anim` pose
        display name inside that category folder.
    """
    q = query.strip().lower()
    if not q:
        return list(categories)

    tokens = [tok for tok in q.split() if tok]
    matched: List[CategoryInfo] = []
    for cat in categories:
        cat_haystack = f"{cat.category_name} {os.path.basename(cat.folder_path)}".lower()
        if all(tok in cat_haystack for tok in tokens):
            matched.append(cat)
            continue
        if not cat.is_all_bucket:
            if any(all(tok in entry.display_name.lower() for tok in tokens) for entry in cat.entries):
                matched.append(cat)
    return matched


# ==============================================================================
# 5B. AUTOMATIC MULTI-LAYER PERSISTENT CACHE ENGINE (`.minito_cache`)
#     - Tier 1: L1 RAM Cache + L2 Compressed `.mcache` Disk Cache for `.anim` files
#     - Tier 2: Directory & Category Index Disk Cache (`dir_index_v1.json`)
#     - Tier 3: Pre-Masked RGBA Rounded `cover.jpg` Thumbnail Disk Cache (`thumbs/*.png`)
#     - Tier 4: Background Non-Blocking Pre-Warming Daemon Thread
# ==============================================================================

CACHE_DIR_NAME = ".minito_cache"
CACHE_SCHEMA_VERSION = 1


class MinitoCacheManager:
    """
    Automatically creates and manages persistent cache files inside `<AvaterPose>/.minito_cache/`
    (or fallback `<exe_dir>/.minito_cache/`) to accelerate startup, directory scanning,
    `cover.jpg` thumbnail rendering, and `.anim` switching by 50x-200x.
    """

    def __init__(self):
        self._lock = threading.RLock()
        self._ram_anim_cache: Dict[str, Tuple[int, int, ParsedAnimation]] = {}
        self._active_pose_root: Optional[str] = None
        self._warmup_thread: Optional[threading.Thread] = None
        self._warmup_stop_flag = threading.Event()
        self.warmup_done_count: int = 0
        self.warmup_total_count: int = 0
        self.is_warming_up: bool = False
        self.cache_hits: int = 0
        self.cache_misses: int = 0

    def get_cache_root_dir(self, pose_root: Optional[str] = None) -> str:
        target_root = pose_root or self._active_pose_root or get_application_base_dir()
        primary_cache = os.path.join(os.path.abspath(target_root), CACHE_DIR_NAME)
        try:
            os.makedirs(os.path.join(primary_cache, "anims"), exist_ok=True)
            os.makedirs(os.path.join(primary_cache, "thumbs"), exist_ok=True)
            return primary_cache
        except OSError:
            fallback_cache = os.path.join(get_application_base_dir(), CACHE_DIR_NAME)
            try:
                os.makedirs(os.path.join(fallback_cache, "anims"), exist_ok=True)
                os.makedirs(os.path.join(fallback_cache, "thumbs"), exist_ok=True)
                return fallback_cache
            except OSError:
                tmp_cache = os.path.join(os.path.expanduser("~"), CACHE_DIR_NAME)
                os.makedirs(os.path.join(tmp_cache, "anims"), exist_ok=True)
                os.makedirs(os.path.join(tmp_cache, "thumbs"), exist_ok=True)
                return tmp_cache

    @staticmethod
    def _file_stat_sig(filepath: str) -> Tuple[int, int]:
        st = os.stat(filepath)
        mtime_ns = getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9))
        return (int(mtime_ns), int(st.st_size))

    @staticmethod
    def _path_hash(filepath: str) -> str:
        norm = os.path.normcase(os.path.abspath(filepath))
        return hashlib.sha1(norm.encode("utf-8", errors="ignore")).hexdigest()

    def get_anim_cache_filepath(self, anim_filepath: str, pose_root: Optional[str] = None) -> str:
        cache_root = self.get_cache_root_dir(pose_root)
        h = self._path_hash(anim_filepath)
        return os.path.join(cache_root, "anims", f"{h}.mcache")

    def get_cover_thumb_cache_filepath(
        self,
        cover_path: str,
        width: int,
        height: int,
        is_dark: bool,
        pose_root: Optional[str] = None,
    ) -> Optional[str]:
        try:
            mtime_ns, fsize = self._file_stat_sig(cover_path)
        except OSError:
            return None
        cache_root = self.get_cache_root_dir(pose_root)
        theme_tag = "dark" if is_dark else "light"
        raw_key = f"{os.path.normcase(os.path.abspath(cover_path))}::{mtime_ns}::{fsize}::{width}x{height}::{theme_tag}"
        digest = hashlib.sha1(raw_key.encode("utf-8", errors="ignore")).hexdigest()
        return os.path.join(cache_root, "thumbs", f"thumb_{digest}.png")

    @staticmethod
    def _serialize_parsed_anim(parsed: ParsedAnimation, mtime_ns: int, fsize: int) -> bytes:
        payload = {
            "v": CACHE_SCHEMA_VERSION,
            "mtime_ns": mtime_ns,
            "size": fsize,
            "name": parsed.name,
            "duration": parsed.duration,
            "sample_rate": parsed.sample_rate,
            "source_format": parsed.source_format,
            "curves": {
                str(ch_id): [
                    curve.attribute,
                    [[k.time, k.value, k.in_slope, k.out_slope] for k in curve.keyframes],
                ]
                for ch_id, curve in parsed.curves.items()
            },
        }
        raw_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return zlib.compress(raw_json, level=1)

    @staticmethod
    def _deserialize_parsed_anim(blob: bytes, expected_mtime_ns: int, expected_size: int) -> Optional[ParsedAnimation]:
        try:
            raw_json = zlib.decompress(blob).decode("utf-8")
            data = json.loads(raw_json)
            if (
                not isinstance(data, dict)
                or data.get("v") != CACHE_SCHEMA_VERSION
                or int(data.get("mtime_ns", -1)) != expected_mtime_ns
                or int(data.get("size", -1)) != expected_size
            ):
                return None

            curves: Dict[int, AnimCurve] = {}
            for ch_str, c_val in data.get("curves", {}).items():
                ch_id = int(ch_str)
                attr_name = str(c_val[0])
                kf_rows = c_val[1]
                kfs = [
                    Keyframe(time=float(r[0]), value=float(r[1]), in_slope=float(r[2]), out_slope=float(r[3]))
                    for r in kf_rows
                ]
                curves[ch_id] = AnimCurve(channel_id=ch_id, attribute=attr_name, keyframes=kfs)

            return ParsedAnimation(
                name=str(data.get("name", "CachedClip")),
                duration=float(data.get("duration", 0.0167)),
                sample_rate=float(data.get("sample_rate", 60.0)),
                curves=curves,
                source_format=str(data.get("source_format", "Cached")),
            )
        except Exception:
            return None

    def load_or_parse_anim(self, filepath: str, pose_root: Optional[str] = None) -> ParsedAnimation:
        norm_path = os.path.normcase(os.path.abspath(filepath))
        mtime_ns, fsize = self._file_stat_sig(filepath)

        # 1. Check L1 In-Memory RAM Cache
        with self._lock:
            ram_entry = self._ram_anim_cache.get(norm_path)
            if ram_entry is not None and ram_entry[0] == mtime_ns and ram_entry[1] == fsize:
                self.cache_hits += 1
                return ram_entry[2]

        # 2. Check L2 On-Disk `.mcache` File
        cache_file = self.get_anim_cache_filepath(filepath, pose_root=pose_root)
        if os.path.isfile(cache_file):
            try:
                with open(cache_file, "rb") as cf:
                    blob = cf.read()
                cached_anim = self._deserialize_parsed_anim(blob, mtime_ns, fsize)
                if cached_anim is not None:
                    with self._lock:
                        self._ram_anim_cache[norm_path] = (mtime_ns, fsize, cached_anim)
                        self.cache_hits += 1
                    return cached_anim
            except OSError:
                pass

        # 3. Cache Miss -> Parse `.anim` from source and write `.mcache` atomically
        parsed = _parse_unity_anim_file_uncached(filepath)
        with self._lock:
            self._ram_anim_cache[norm_path] = (mtime_ns, fsize, parsed)
            self.cache_misses += 1

        try:
            blob = self._serialize_parsed_anim(parsed, mtime_ns, fsize)
            tmp_file = f"{cache_file}.tmp.{threading.get_ident()}"
            with open(tmp_file, "wb") as tf:
                tf.write(blob)
            os.replace(tmp_file, cache_file)
        except OSError:
            pass

        return parsed

    # --------------------------------------------------------------------------
    # DIRECTORY & CATEGORY INDEX CACHE (`dir_index_v1.json`)
    # --------------------------------------------------------------------------

    @staticmethod
    def _compute_dir_tree_signature(root_dir: str) -> List[List[object]]:
        sig: List[List[object]] = []
        if not os.path.isdir(root_dir):
            return sig
        for dirpath, dirnames, filenames in os.walk(root_dir):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            rel_dir = os.path.relpath(dirpath, root_dir).replace("\\", "/")
            try:
                st = os.stat(dirpath)
                d_mtime = int(getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9)))
            except OSError:
                d_mtime = 0
            anim_cnt = sum(1 for f in filenames if f.lower().endswith((".anim", ".json")))
            cover_f = resolve_category_cover_path(dirpath)
            c_mtime = 0
            if cover_f:
                try:
                    cst = os.stat(cover_f)
                    c_mtime = int(getattr(cst, "st_mtime_ns", int(cst.st_mtime * 1e9)))
                except OSError:
                    c_mtime = 0
            sig.append([rel_dir, d_mtime, anim_cnt, os.path.basename(cover_f) if cover_f else "", c_mtime])
        return sig

    def get_dir_index_cache_path(self, root_dir: str) -> str:
        return os.path.join(self.get_cache_root_dir(root_dir), "dir_index_v1.json")

    def load_cached_category_infos(self, root_dir: str) -> Optional[List[CategoryInfo]]:
        idx_path = self.get_dir_index_cache_path(root_dir)
        if not os.path.isfile(idx_path):
            return None
        try:
            with open(idx_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict) or data.get("v") != CACHE_SCHEMA_VERSION:
                return None
            current_sig = self._compute_dir_tree_signature(root_dir)
            if data.get("tree_sig") != current_sig:
                return None

            out: List[CategoryInfo] = []
            for c_dict in data.get("categories", []):
                entries = [
                    PoseFileEntry(
                        display_name=str(e["display_name"]),
                        filepath=str(e["filepath"]),
                        category=str(e["category"]),
                    )
                    for e in c_dict.get("entries", [])
                ]
                out.append(
                    CategoryInfo(
                        category_name=str(c_dict["category_name"]),
                        folder_path=str(c_dict["folder_path"]),
                        entries=entries,
                        cover_path=c_dict.get("cover_path"),
                        is_all_bucket=bool(c_dict.get("is_all_bucket", False)),
                    )
                )
            return out if out else None
        except Exception:
            return None

    def save_cached_category_infos(self, root_dir: str, categories: List[CategoryInfo]) -> str:
        self._active_pose_root = os.path.abspath(root_dir)
        idx_path = self.get_dir_index_cache_path(root_dir)
        payload = {
            "v": CACHE_SCHEMA_VERSION,
            "root_dir": os.path.abspath(root_dir),
            "tree_sig": self._compute_dir_tree_signature(root_dir),
            "categories": [
                {
                    "category_name": c.category_name,
                    "folder_path": c.folder_path,
                    "cover_path": c.cover_path,
                    "is_all_bucket": c.is_all_bucket,
                    "entries": [
                        {
                            "display_name": e.display_name,
                            "filepath": e.filepath,
                            "category": e.category,
                        }
                        for e in c.entries
                    ],
                }
                for c in categories
            ],
        }
        try:
            tmp_path = f"{idx_path}.tmp.{threading.get_ident()}"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, idx_path)
        except OSError:
            pass
        return idx_path

    # --------------------------------------------------------------------------
    # BACKGROUND PRE-WARMING & CACHE CLEAR / REBUILD
    # --------------------------------------------------------------------------

    def start_background_warmup(
        self,
        pose_root: str,
        entries: List[PoseFileEntry],
        on_complete: Optional[Callable[[], None]] = None,
    ) -> None:
        self._warmup_stop_flag.set()
        if self._warmup_thread and self._warmup_thread.is_alive():
            self._warmup_thread.join(timeout=0.15)

        self._warmup_stop_flag.clear()
        self._active_pose_root = os.path.abspath(pose_root)
        unique_paths = list(dict.fromkeys(e.filepath for e in entries if os.path.isfile(e.filepath)))
        self.warmup_total_count = len(unique_paths)
        self.warmup_done_count = 0
        self.is_warming_up = bool(unique_paths)

        def _worker():
            try:
                for idx, fp in enumerate(unique_paths, start=1):
                    if self._warmup_stop_flag.is_set():
                        return
                    try:
                        self.load_or_parse_anim(fp, pose_root=pose_root)
                    except Exception:
                        pass
                    self.warmup_done_count = idx
            finally:
                self.is_warming_up = False
                if on_complete is not None:
                    try:
                        on_complete()
                    except Exception:
                        pass

        self._warmup_thread = threading.Thread(target=_worker, daemon=True)
        self._warmup_thread.start()

    def warm_all_synchronously(self, pose_root: str, entries: Optional[List[PoseFileEntry]] = None) -> int:
        """Synchronously builds/updates disk and RAM cache for all `.anim` files in `pose_root`."""
        self._active_pose_root = os.path.abspath(pose_root)
        if entries is None:
            cats = scan_avaterpose_categories_with_covers(pose_root, use_cache=False)
            entries = cats[0].entries if cats else []
        unique_paths = list(dict.fromkeys(e.filepath for e in entries if os.path.isfile(e.filepath)))
        self.warmup_total_count = len(unique_paths)
        self.warmup_done_count = 0
        for idx, fp in enumerate(unique_paths, start=1):
            try:
                self.load_or_parse_anim(fp, pose_root=pose_root)
            except Exception:
                pass
            self.warmup_done_count = idx
        self.is_warming_up = False
        return self.warmup_done_count

    def clear_all_caches(self, pose_root: Optional[str] = None) -> str:
        """Clears both in-memory RAM caches and on-disk `.minito_cache` files, then recreates the cache dir."""
        self._warmup_stop_flag.set()
        with self._lock:
            self._ram_anim_cache.clear()
            self.cache_hits = 0
            self.cache_misses = 0
            self.warmup_done_count = 0
            self.warmup_total_count = 0
            self.is_warming_up = False

        cache_dir = self.get_cache_root_dir(pose_root)
        if os.path.isdir(cache_dir):
            shutil.rmtree(cache_dir, ignore_errors=True)
        return self.get_cache_root_dir(pose_root)

    def get_status_badge_text(self) -> str:
        if self.is_warming_up:
            return f"⚡ 建立快取中 {self.warmup_done_count}/{self.warmup_total_count}"
        if self.warmup_total_count > 0:
            return f"⚡ 快取就緒 ({self.warmup_done_count}/{self.warmup_total_count})"
        return "⚡ 快取就緒"


GLOBAL_CACHE_MANAGER = MinitoCacheManager()


# ==============================================================================
# 6. HYBRID DUAL-STREAM ENGINE (93 Channels + Non-Intrusive Menu Height Radial)
# ==============================================================================

class TDMStreamEngine:
    PARAM_ENABLE = "/avatar/parameters/Minito/OSC/Enable"
    PARAM_FREEZE = "/avatar/parameters/Minito/OSC/Freeze"
    PARAM_HEIGHT = "/avatar/parameters/Minito/OSC/Height"

    def __init__(self, osc_client: MinitoOSCClient):
        self.osc = osc_client
        self.anim: Optional[ParsedAnimation] = create_builtin_demo_animation()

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

        self.menu_height_radial: float = 0.5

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
            self._evaluate_unlocked(0.0)
            if force_resync:
                self._rr_cursor = 0
                for m in MUSCLE_TABLE:
                    self.last_direct_values[m.channel_id] = -999.0

    def _evaluate_unlocked(self, t: float) -> None:
        if not self.anim:
            return
        sampled = self.anim.sample_all(t)
        for m in MUSCLE_TABLE:
            fallback = m.rest_value if self.use_natural_rest_fallback else 0.0
            self.current_values[m.channel_id] = sampled.get(m.channel_id, fallback)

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
            msgs.append((f"/avatar/parameters/Minito/OSC/Index{suffix}", 0))
        self.osc.send_bundle(msgs)

    def select_tdm_channels_for_tick(self, k: int) -> List[int]:
        if k <= 0:
            return []

        all_channels = [m.channel_id for m in MUSCLE_TABLE]
        scored: List[Tuple[float, int]] = []
        for ch_id in all_channels:
            delta = abs(self.current_values[ch_id] - self.last_sent_values[ch_id])
            if delta > 0.004:
                priority_weight = delta * (4.0 if ch_id >= 90 else 1.0)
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
        if not self.pose_enabled or self.pose_frozen or not self.anim:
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
                    bundle_msgs.append((f"/avatar/parameters/Minito/Muscle/{ch_id}", val))
                    self.last_direct_values[ch_id] = val

            if self.use_tdm_sync:
                chosen = self.select_tdm_channels_for_tick(self.tdm_buses)
                for bus_idx, ch_id in enumerate(chosen, start=1):
                    suffix = "" if bus_idx == 1 else f"_{bus_idx}"
                    val = float(self.current_values[ch_id])
                    bundle_msgs.append((f"/avatar/parameters/Minito/OSC/Value{suffix}", val))
                    bundle_msgs.append((f"/avatar/parameters/Minito/OSC/Index{suffix}", int(ch_id)))
                    self.last_sent_values[ch_id] = val

            if bundle_msgs:
                self.osc.send_bundle(bundle_msgs)

    def _run_loop(self) -> None:
        last_wall = time.perf_counter()
        while not self._stop_event.is_set():
            now = time.perf_counter()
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
            time.sleep(sleep_sec)


# ==============================================================================
# 7. OS DARK MODE AUTO-DETECTOR (Windows Registry / macOS / Linux)
# ==============================================================================

def detect_system_dark_mode() -> bool:
    """
    Detects whether the host operating system is currently using Dark Mode:
      1. Environment variable override `MINITO_THEME=dark|light` (for testing/overrides).
      2. Windows 10/11: Reads `HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize`
         -> `AppsUseLightTheme` (`0` = Dark Mode, `1` = Light Mode).
      3. macOS: Reads `defaults read -g AppleInterfaceStyle` (`Dark`).
      4. Linux (GNOME / KDE / GTK): Checks `gsettings org.gnome.desktop.interface color-scheme`
         (`prefer-dark`), `gtk-theme`, or `GTK_THEME` / `kdeglobals`.
    """
    env_override = os.environ.get("MINITO_THEME", "").strip().lower()
    if env_override in ("dark", "1", "true"):
        return True
    if env_override in ("light", "0", "false"):
        return False

    if sys.platform.startswith("win"):
        try:
            import winreg  # type: ignore
            reg_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path) as key:
                for val_name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
                    try:
                        val, _ = winreg.QueryValueEx(key, val_name)
                        return int(val) == 0
                    except OSError:
                        continue
        except Exception:
            pass

    elif sys.platform == "darwin":
        try:
            res = subprocess.run(
                ["defaults", "read", "-g", "AppleInterfaceStyle"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=1.0,
            )
            return res.returncode == 0 and "dark" in res.stdout.lower()
        except Exception:
            pass

    else:
        gtk_env = os.environ.get("GTK_THEME", "").lower()
        if "dark" in gtk_env:
            return True
        try:
            if shutil.which("gsettings"):
                res = subprocess.run(
                    ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=0.8,
                )
                if res.returncode == 0 and "dark" in res.stdout.lower():
                    return True
                res2 = subprocess.run(
                    ["gsettings", "get", "org.gnome.desktop.interface", "gtk-theme"],
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=0.8,
                )
                if res2.returncode == 0 and "dark" in res2.stdout.lower():
                    return True
        except Exception:
            pass

        kde_cfg = os.path.expanduser("~/.config/kdeglobals")
        if os.path.isfile(kde_cfg):
            try:
                with open(kde_cfg, "r", encoding="utf-8", errors="ignore") as f:
                    if "dark" in f.read().lower():
                        return True
            except OSError:
                pass

    return False


# ==============================================================================
# 8. `46-dimensional-layering.html` EXACT COLOR PALETTES (LIGHT & DARK MODES)
# ==============================================================================

@dataclass(frozen=True)
class DimensionalPalette:
    is_dark: bool
    page_bg: str
    nav_bg: str
    nav_border: str
    text_primary: str
    text_secondary: str
    text_muted: str

    card_bg: str
    card_hover_bg: str
    card_active_bg: str
    card_border: str
    card_hover_border: str
    input_bg: str
    input_border: str

    # Hero "Stacked Perspectives" 3-Layer Gradients (from `46-dimensional-layering.html`)
    hero_back_start: Tuple[int, int, int] = (99, 102, 241)     # #6366F1 indigo-500
    hero_back_end: Tuple[int, int, int] = (147, 51, 234)       # #9333EA purple-600
    hero_mid_start: Tuple[int, int, int] = (139, 92, 246)      # #8B5CF6 violet-500
    hero_mid_end: Tuple[int, int, int] = (79, 70, 229)         # #4F46E5 indigo-600
    hero_front_start: Tuple[int, int, int] = (59, 130, 246)    # #3B82F6 blue-500
    hero_front_end: Tuple[int, int, int] = (124, 58, 237)      # #7C3AED violet-600

    # Feature Card 1 (Layer 1 — Pink to Rose `from-pink-500 to-rose-500`)
    layer1_grad_start: Tuple[int, int, int] = (236, 72, 153)   # #EC4899 pink-500
    layer1_grad_end: Tuple[int, int, int] = (244, 63, 94)      # #F43F5E rose-500
    layer1_hex: str = "#EC4899"
    layer1_icon_bg: str = "#FCE7F3"
    layer1_icon_fg: str = "#DB2777"

    # Feature Card 2 (Layer 2 — Amber to Orange `from-amber-500 to-orange-500`)
    layer2_grad_start: Tuple[int, int, int] = (245, 158, 11)   # #F59E0B amber-500
    layer2_grad_end: Tuple[int, int, int] = (249, 115, 22)     # #F97316 orange-500
    layer2_hex: str = "#F59E0B"
    layer2_icon_bg: str = "#FEF3C7"
    layer2_icon_fg: str = "#D97706"

    # Feature Card 3 (Layer 3 — Emerald to Teal `from-emerald-500 to-teal-500`)
    layer3_grad_start: Tuple[int, int, int] = (16, 185, 129)   # #10B981 emerald-500
    layer3_grad_end: Tuple[int, int, int] = (20, 184, 166)     # #14B8A6 teal-500
    layer3_hex: str = "#10B981"
    layer3_icon_bg: str = "#D1FAE5"
    layer3_icon_fg: str = "#059669"

    # Floating UI Elements Console (`bg-gradient-to-br from-slate-900 to-slate-800`)
    floating_bg_start: Tuple[int, int, int] = (15, 23, 42)     # #0F172A slate-900
    floating_bg_end: Tuple[int, int, int] = (30, 41, 59)       # #1E293B slate-800
    floating_glass_bg: str = "#1E293B"
    floating_glass_border: str = "#334155"


LIGHT_PALETTE = DimensionalPalette(
    is_dark=False,
    page_bg="#F1F5F9",          # Tailwind `bg-slate-100`
    nav_bg="#FFFFFF",           # Tailwind `bg-white/80`
    nav_border="#E2E8F0",       # Tailwind `border-slate-200`
    text_primary="#0F172A",     # Tailwind `text-slate-900`
    text_secondary="#475569",   # Tailwind `text-slate-600`
    text_muted="#94A3B8",       # Tailwind `text-slate-400`
    card_bg="#FFFFFF",          # Tailwind `bg-white`
    card_hover_bg="#F8FAFC",    # Tailwind `bg-slate-50`
    card_active_bg="#EEF2FF",   # Tailwind `bg-indigo-50`
    card_border="#E2E8F0",      # Tailwind `border-slate-200`
    card_hover_border="#CBD5E1",
    input_bg="#F8FAFC",
    input_border="#CBD5E1",
    layer1_icon_bg="#FCE7F3",   # `bg-pink-100`
    layer1_icon_fg="#DB2777",   # `text-pink-600`
    layer2_icon_bg="#FEF3C7",   # `bg-amber-100`
    layer2_icon_fg="#D97706",   # `text-amber-600`
    layer3_icon_bg="#D1FAE5",   # `bg-emerald-100`
    layer3_icon_fg="#059669",   # `text-emerald-600`
)

DARK_PALETTE = DimensionalPalette(
    is_dark=True,
    page_bg="#0B0F19",          # Deep Slate-950 canvas
    nav_bg="#111827",           # Frosted Dark Slate-900 navbar
    nav_border="#1E293B",       # Slate-800 border
    text_primary="#F8FAFC",     # Crisp Slate-50 headline text
    text_secondary="#94A3B8",   # Slate-400 secondary text
    text_muted="#64748B",       # Slate-500 muted labels
    card_bg="#111827",          # Elevated dark card surface
    card_hover_bg="#1E293B",    # Hovered dark card surface
    card_active_bg="#1E1B4B",   # Indigo-950 active card surface
    card_border="#1E293B",      # Slate-800 card border
    card_hover_border="#334155",
    input_bg="#1E293B",
    input_border="#334155",
    layer1_icon_bg="#500724",   # `bg-pink-950`
    layer1_icon_fg="#F472B6",   # `text-pink-400`
    layer2_icon_bg="#451A03",   # `bg-amber-950`
    layer2_icon_fg="#FBBF24",   # `text-amber-400`
    layer3_icon_bg="#022C22",   # `bg-emerald-950`
    layer3_icon_fg="#34D399",   # `text-emerald-400`
)


class DesignInDepthTheme:
    L0_CANVAS = LIGHT_PALETTE.page_bg
    L1_SURFACE = LIGHT_PALETTE.card_bg
    TEXT_PRIMARY = LIGHT_PALETTE.text_primary
    TEXT_SECONDARY = LIGHT_PALETTE.text_secondary
    BORDER_HAIRLINE = LIGHT_PALETTE.card_border


# ==============================================================================
# 9. TRUE RGBA GRADIENT CARD & FOLDER COVER GENERATORS (ZERO BLACK CORNERS!)
# ==============================================================================

def _in_rounded_rect(x: float, y: float, x0: float, y0: float, x1: float, y1: float, r: float) -> bool:
    if x < x0 or x > x1 or y < y0 or y > y1:
        return False
    if x0 + r <= x <= x1 - r or y0 + r <= y <= y1 - r:
        return True
    cx = x0 + r if x < x0 + r else x1 - r
    cy = y0 + r if y < y0 + r else y1 - r
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def _hex_to_rgb(hex_str: str) -> Tuple[int, int, int]:
    h = hex_str.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def build_folder_cover_ppm_bytes(
    width: int = 88,
    height: int = 58,
    is_all_bucket: bool = False,
    is_dark: bool = False,
    card_bg_rgb: Optional[Tuple[int, int, int]] = None,
) -> bytes:
    """
    Pure-Python (zero external dependency) generator for the 3D Dimensional Layering
    Folder Image (`資料夾圖片`) in binary PPM (`P6`) format.
    Uses `card_bg_rgb` outside the rounded border so the 4 corners NEVER show dark/black spikes!
    """
    out = bytearray(f"P6\n{width} {height}\n255\n".encode("ascii"))

    outer_rgb = card_bg_rgb if card_bg_rgb is not None else ((17, 24, 39) if is_dark else (255, 255, 255))

    if is_all_bucket:
        back_col = (99, 102, 241)     # indigo-500
        front_top = (59, 130, 246)    # blue-500
        front_bot = (124, 58, 237)    # violet-600
        rim_col = (199, 210, 254)     # indigo-200
        badge_col = (255, 255, 255)
    else:
        back_col = (236, 72, 153)     # pink-500
        front_top = (139, 92, 246)    # violet-500
        front_bot = (79, 70, 229)     # indigo-600
        rim_col = (221, 214, 254)     # violet-200
        badge_col = (255, 255, 255)

    fx0, fy0, fx1, fy1 = width * 0.16, height * 0.24, width * 0.84, height * 0.84
    tab_x0, tab_y0, tab_x1, tab_y1 = width * 0.16, height * 0.15, width * 0.44, height * 0.28
    flap_y0 = height * 0.36

    sheet2_x0, sheet2_y0, sheet2_x1, sheet2_y1 = width * 0.26, height * 0.20, width * 0.78, height * 0.42
    sheet1_x0, sheet1_y0, sheet1_x1, sheet1_y1 = width * 0.22, height * 0.25, width * 0.74, height * 0.44

    for y in range(height):
        v_grad = y / max(1, height - 1)
        if is_dark:
            bg_r = int(30 - 6 * v_grad)
            bg_g = int(41 - 8 * v_grad)
            bg_b = int(59 - 10 * v_grad)
        else:
            bg_r = int(248 - 8 * v_grad)
            bg_g = int(250 - 8 * v_grad)
            bg_b = int(252 - 5 * v_grad)

        for x in range(width):
            # Clip outer corners to `outer_rgb` so corners are never black!
            if not _in_rounded_rect(x, y, 0, 0, width - 1, height - 1, 10.0):
                out.extend(outer_rgb)
                continue

            r, g, b = bg_r, bg_g, bg_b

            if _in_rounded_rect(x, y, fx0 + 3, fy0 + 4, fx1 + 3, fy1 + 4, 6.0):
                r, g, b = (236, 72, 153) if not is_all_bucket else (99, 102, 241)

            if _in_rounded_rect(x, y, fx0, fy0, fx1, fy1, 5.0) or _in_rounded_rect(x, y, tab_x0, tab_y0, tab_x1, tab_y1, 4.0):
                r, g, b = back_col

            if _in_rounded_rect(x, y, sheet2_x0, sheet2_y0, sheet2_x1, sheet2_y1, 3.0):
                r, g, b = (226, 232, 240)

            if _in_rounded_rect(x, y, sheet1_x0, sheet1_y0, sheet1_x1, sheet1_y1, 3.0):
                r, g, b = (255, 255, 255)

            if _in_rounded_rect(x, y, fx0, flap_y0, fx1, fy1, 5.0):
                t_flap = ((x - fx0) / max(1.0, fy1 - flap_y0) + (y - flap_y0) / max(1.0, fy1 - flap_y0)) * 0.5
                t_flap = max(0.0, min(1.0, t_flap))
                r = int(front_top[0] * (1.0 - t_flap) + front_bot[0] * t_flap)
                g = int(front_top[1] * (1.0 - t_flap) + front_bot[1] * t_flap)
                b = int(front_top[2] * (1.0 - t_flap) + front_bot[2] * t_flap)

                if flap_y0 <= y <= flap_y0 + 1.5:
                    r, g, b = rim_col

                cx, cy = width * 0.50, (flap_y0 + fy1) * 0.52
                if abs(x - cx) <= 10 and abs(y - cy) <= 5:
                    if abs(abs(x - cx) - 10) <= 1 or abs(abs(y - cy) - 5) <= 1:
                        r, g, b = badge_col

            out.extend((r, g, b))

    return bytes(out)


class CoverThumbnailEngine:
    """
    Renders true **RGBA transparent-corner** rounded thumbnails and multi-layer gradient cards
    so overlapping rounded cards NEVER exhibit black/dark rectangular corner spikes!
    """

    def __init__(self, thumb_width: int = 88, thumb_height: int = 58):
        self.thumb_width = thumb_width
        self.thumb_height = thumb_height
        self._photo_cache: Dict[str, "tk.PhotoImage"] = {}
        self._gradient_cache: Dict[str, "tk.PhotoImage"] = {}

    def clear_cache(self) -> None:
        self._photo_cache.clear()
        self._gradient_cache.clear()

    def _make_diagonal_gradient_rgb(
        self,
        width: int,
        height: int,
        c_start: Tuple[int, int, int],
        c_end: Tuple[int, int, int],
    ) -> "Image.Image":
        gw, gh = 32, 32
        grad = Image.new("RGB", (gw, gh))
        g_px = []
        for gy in range(gh):
            for gx in range(gw):
                t = (gx / (gw - 1) * 0.65) + (gy / (gh - 1) * 0.35)
                r = int(c_start[0] * (1.0 - t) + c_end[0] * t)
                g = int(c_start[1] * (1.0 - t) + c_end[1] * t)
                b = int(c_start[2] * (1.0 - t) + c_end[2] * t)
                g_px.append((r, g, b))
        grad.putdata(g_px)
        return grad.resize((max(1, width), max(1, height)), Image.Resampling.BICUBIC)

    def _make_rounded_alpha_mask(self, width: int, height: int, radius: int, alpha: float = 1.0) -> "Image.Image":
        """Generates a 2x-supersampled anti-aliased rounded rectangle alpha mask with `0` at corners."""
        w2, h2 = max(2, width * 2), max(2, height * 2)
        r2 = min(radius * 2, w2 // 2, h2 // 2)
        fill_val = max(0, min(255, int(round(255 * alpha))))
        mask = Image.new("L", (w2, h2), 0)
        mdraw = ImageDraw.Draw(mask)
        mdraw.rounded_rectangle((0, 0, w2 - 1, h2 - 1), radius=r2, fill=fill_val)
        return mask.resize((max(1, width), max(1, height)), Image.Resampling.LANCZOS)

    def get_gradient_card_photo(
        self,
        width: int,
        height: int,
        c_start: Tuple[int, int, int],
        c_end: Tuple[int, int, int],
        bg_rgb: Tuple[int, int, int],
        radius: int = 16,
        alpha: float = 1.0,
    ) -> Optional["tk.PhotoImage"]:
        """
        Renders a diagonal gradient rounded card (`RGBA` with transparent corners!)
        so stacking multiple cards never paints dark/black corner triangles over lower layers!
        """
        if not HAS_TK or not HAS_PIL or not HAS_IMAGETK or width <= 4 or height <= 4:
            return None

        key = f"grad_rgba::{width}x{height}::{c_start}::{c_end}::r{radius}::a{alpha:.2f}"
        if key in self._gradient_cache:
            return self._gradient_cache[key]

        try:
            grad_rgb = self._make_diagonal_gradient_rgb(width, height, c_start, c_end)
            mask = self._make_rounded_alpha_mask(width, height, radius, alpha=alpha)
            rgba = grad_rgb.convert("RGBA")
            rgba.putalpha(mask)

            photo = ImageTk.PhotoImage(rgba)
            if len(self._gradient_cache) > 90:
                self._gradient_cache.clear()
            self._gradient_cache[key] = photo
            return photo
        except Exception:
            return None

    def get_floating_console_photo(
        self,
        width: int,
        height: int,
        c_start: Tuple[int, int, int],
        c_end: Tuple[int, int, int],
        radius: int = 24,
    ) -> Optional["tk.PhotoImage"]:
        """
        Renders the bottom "Floating Elements" Dark Slate Console (`from-slate-900 to-slate-800 rounded-3xl`)
        with the ambient blue/purple glowing orbs clipped INSIDE the rounded-3xl RGBA mask so nothing ever
        spills outside the rounded corners!
        """
        if not HAS_TK or not HAS_PIL or not HAS_IMAGETK or width <= 10 or height <= 10:
            return None

        key = f"floating_console::{width}x{height}::{c_start}::{c_end}::r{radius}"
        if key in self._gradient_cache:
            return self._gradient_cache[key]

        try:
            grad_rgb = self._make_diagonal_gradient_rgb(width, height, c_start, c_end).convert("RGBA")

            # Draw soft ambient blue/purple glow orbs on an overlay and blur inside the image
            glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            gdraw = ImageDraw.Draw(glow)
            gdraw.ellipse((width - 240, -30, width - 50, 130), fill=(59, 130, 246, 48))
            gdraw.ellipse((20, height - 110, 180, height + 30), fill=(168, 85, 247, 45))
            glow = glow.filter(ImageFilter.GaussianBlur(radius=18))

            composited = Image.alpha_composite(grad_rgb, glow)
            mask = self._make_rounded_alpha_mask(width, height, radius, alpha=1.0)
            composited.putalpha(mask)

            photo = ImageTk.PhotoImage(composited)
            self._gradient_cache[key] = photo
            return photo
        except Exception:
            return None

    def get_category_photo(
        self,
        cat_info: CategoryInfo,
        is_dark: bool = False,
        card_bg_hex: Optional[str] = None,
    ) -> Optional["tk.PhotoImage"]:
        if not HAS_TK:
            return None

        bg_tag = card_bg_hex or ("dark" if is_dark else "light")
        if cat_info.has_custom_cover and cat_info.cover_path:
            mtime = 0.0
            try:
                mtime = os.path.getmtime(cat_info.cover_path)
            except OSError:
                pass
            cache_key = f"cover_rgba::{cat_info.cover_path}::{mtime}::{bg_tag}::{self.thumb_width}x{self.thumb_height}"
            if cache_key in self._photo_cache:
                return self._photo_cache[cache_key]

            photo = self._load_custom_cover_photo(cat_info.cover_path, is_dark=is_dark)
            if photo is not None:
                self._photo_cache[cache_key] = photo
                return photo

        fallback_key = (
            f"folder_rgba::{'all' if cat_info.is_all_bucket else 'cat'}::"
            f"{bg_tag}::{self.thumb_width}x{self.thumb_height}"
        )
        if fallback_key not in self._photo_cache:
            card_rgb = _hex_to_rgb(card_bg_hex) if card_bg_hex else None
            self._photo_cache[fallback_key] = self._build_folder_default_photo(
                cat_info.is_all_bucket, is_dark=is_dark, card_bg_rgb=card_rgb
            )
        return self._photo_cache[fallback_key]

    def render_custom_cover_rgba_with_disk_cache(
        self, cover_path: str, is_dark: bool = False
    ) -> Tuple[Optional["Image.Image"], Optional[str]]:
        """
        Loads or generates the 88x58 RGBA rounded thumbnail for `cover.jpg` and persists it
        to `<AvaterPose>/.minito_cache/thumbs/thumb_<sha1>.png` so subsequent startups skip
        decoding and Lanczos-resizing large `cover.jpg` files!
        """
        w, h = self.thumb_width, self.thumb_height
        thumb_cache_path = GLOBAL_CACHE_MANAGER.get_cover_thumb_cache_filepath(cover_path, w, h, is_dark)

        if HAS_PIL:
            if thumb_cache_path and os.path.isfile(thumb_cache_path):
                try:
                    with Image.open(thumb_cache_path) as cached_im:
                        return cached_im.convert("RGBA").copy(), thumb_cache_path
                except Exception:
                    pass

            border_col = (71, 85, 105, 255) if is_dark else (203, 213, 225, 255)
            try:
                with Image.open(cover_path) as img:
                    fitted = ImageOps.fit(img.convert("RGBA"), (w, h), method=Image.Resampling.LANCZOS)
                    mask = self._make_rounded_alpha_mask(w, h, radius=10, alpha=1.0)
                    fitted.putalpha(mask)

                    overlay = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
                    odraw = ImageDraw.Draw(overlay)
                    odraw.rounded_rectangle((1, 1, w * 2 - 2, h * 2 - 2), radius=20, outline=border_col, width=2)
                    overlay = overlay.resize((w, h), Image.Resampling.LANCZOS)
                    final_rgba = Image.alpha_composite(fitted, overlay)

                    if thumb_cache_path:
                        try:
                            tmp_png = f"{thumb_cache_path}.tmp.{threading.get_ident()}"
                            final_rgba.save(tmp_png, format="PNG")
                            os.replace(tmp_png, thumb_cache_path)
                        except OSError:
                            pass
                    return final_rgba, thumb_cache_path
            except Exception:
                pass
        return None, thumb_cache_path

    def _load_custom_cover_photo(self, cover_path: str, is_dark: bool = False) -> Optional["tk.PhotoImage"]:
        w, h = self.thumb_width, self.thumb_height
        final_rgba, thumb_cache_path = self.render_custom_cover_rgba_with_disk_cache(cover_path, is_dark=is_dark)
        if final_rgba is not None and HAS_IMAGETK:
            try:
                return ImageTk.PhotoImage(final_rgba)
            except Exception:
                pass
        if thumb_cache_path and os.path.isfile(thumb_cache_path):
            try:
                return tk.PhotoImage(file=thumb_cache_path)
            except Exception:
                pass

        try:
            raw_photo = tk.PhotoImage(file=cover_path)
            pw, ph = raw_photo.width(), raw_photo.height()
            if pw > w and ph > h:
                raw_photo = raw_photo.subsample(max(1, pw // w), max(1, ph // h))
            return raw_photo
        except Exception:
            pass

        png_bytes = self._convert_jpeg_via_os_native(cover_path, w, h)
        if png_bytes:
            try:
                b64_data = base64.b64encode(png_bytes).decode("ascii")
                return tk.PhotoImage(data=b64_data)
            except Exception:
                pass

        return None

    def _convert_jpeg_via_os_native(self, filepath: str, w: int, h: int) -> Optional[bytes]:
        try:
            if sys.platform.startswith("win"):
                ps_script = (
                    "Add-Type -AssemblyName System.Drawing; "
                    f"$img = [System.Drawing.Image]::FromFile({ json.dumps(filepath) }); "
                    f"$bmp = New-Object System.Drawing.Bitmap({w}, {h}); "
                    "$g = [System.Drawing.Graphics]::FromImage($bmp); "
                    "$g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic; "
                    f"$g.DrawImage($img, 0, 0, {w}, {h}); "
                    "$ms = New-Object System.IO.MemoryStream; "
                    "$bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png); "
                    "$g.Dispose(); $bmp.Dispose(); $img.Dispose(); "
                    "[Convert]::ToBase64String($ms.ToArray())"
                )
                creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
                res = subprocess.run(
                    ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=4.0,
                    creationflags=creation_flags,
                )
                if res.returncode == 0 and res.stdout.strip():
                    return base64.b64decode(res.stdout.strip())
            elif shutil.which("ffmpeg"):
                res = subprocess.run(
                    [
                        "ffmpeg", "-y", "-v", "error", "-i", filepath,
                        "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}",
                        "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"
                    ],
                    capture_output=True,
                    timeout=4.0,
                )
                if res.returncode == 0 and res.stdout:
                    return res.stdout
        except Exception:
            pass
        return None

    def _build_folder_default_photo(
        self,
        is_all_bucket: bool = False,
        is_dark: bool = False,
        card_bg_rgb: Optional[Tuple[int, int, int]] = None,
    ) -> "tk.PhotoImage":
        w, h = self.thumb_width, self.thumb_height
        if HAS_PIL and HAS_IMAGETK:
            try:
                scale = 2
                sw, sh = w * scale, h * scale
                # Start with 100% transparent RGBA so outer corners never show black spikes!
                img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
                draw = ImageDraw.Draw(img)

                bg_fill = (30, 41, 59, 255) if is_dark else (248, 250, 252, 255)
                border_col = (71, 85, 105, 255) if is_dark else (226, 232, 240, 255)
                draw.rounded_rectangle((1, 1, sw - 2, sh - 2), radius=20, fill=bg_fill, outline=border_col, width=2)

                fx0, fy0, fx1, fy1 = int(sw * 0.16), int(sh * 0.24), int(sw * 0.84), int(sh * 0.84)

                offset_col = (99, 102, 241, 255) if is_all_bucket else (236, 72, 153, 255)
                draw.rounded_rectangle((fx0 + 6, fy0 + 6, fx1 + 6, fy1 + 6), radius=12, fill=offset_col)

                back_fill = (79, 70, 229, 255) if is_all_bucket else (219, 39, 119, 255)
                front_fill = (59, 130, 246, 255) if is_all_bucket else (124, 58, 237, 255)
                accent_rim = (199, 210, 254, 255) if is_all_bucket else (244, 114, 182, 255)

                draw.rounded_rectangle(
                    (fx0, int(sh * 0.14), int(sw * 0.46), int(sh * 0.32)),
                    radius=8,
                    fill=back_fill,
                )
                draw.rounded_rectangle((fx0, fy0, fx1, fy1), radius=10, fill=back_fill)

                draw.rounded_rectangle(
                    (int(sw * 0.26), int(sh * 0.19), int(sw * 0.78), int(sh * 0.45)),
                    radius=6,
                    fill=(226, 232, 240, 255),
                )
                draw.rounded_rectangle(
                    (int(sw * 0.21), int(sh * 0.25), int(sw * 0.73), int(sh * 0.48)),
                    radius=6,
                    fill=(255, 255, 255, 255),
                )

                flap_y0 = int(sh * 0.37)
                draw.rounded_rectangle((fx0, flap_y0, fx1, fy1), radius=10, fill=front_fill)
                draw.line([(fx0 + 8, flap_y0 + 2), (fx1 - 8, flap_y0 + 2)], fill=accent_rim, width=3)

                cx, cy = sw // 2, (flap_y0 + fy1) // 2
                draw.rounded_rectangle(
                    (cx - 16, cy - 7, cx + 16, cy + 7),
                    radius=5,
                    outline=(255, 255, 255, 255),
                    width=2,
                )

                img_small = img.resize((w, h), Image.Resampling.LANCZOS)
                return ImageTk.PhotoImage(img_small)
            except Exception:
                pass

        ppm_bytes = build_folder_cover_ppm_bytes(
            w, h, is_all_bucket=is_all_bucket, is_dark=is_dark, card_bg_rgb=card_bg_rgb
        )
        return tk.PhotoImage(data=ppm_bytes)


# ==============================================================================
# 10. EXACT TRIGONOMETRIC ROUNDED RECTANGLES (NO SPLINE SPIKE BUGS!)
# ==============================================================================

def _build_rounded_rect_arc_points(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    radius: float,
    arc_steps: int = 8,
) -> List[float]:
    """
    Computes exact circular arc vertices for all 4 corners of a rounded rectangle.
    Unlike `create_polygon(..., smooth=True)`, `smooth=False` with true circular arc
    vertices never produces Windows GDI spline miter spikes or dark corner artifacts!
    """
    r = max(0.0, min(radius, (x2 - x1) * 0.5, (y2 - y1) * 0.5))
    if r < 0.5:
        return [x1, y1, x2, y1, x2, y2, x1, y2]

    pts: List[float] = []
    # Top-right: -90° -> 0°
    # Bottom-right: 0° -> 90°
    # Bottom-left: 90° -> 180°
    # Top-left: 180° -> 270°
    corners = [
        (x2 - r, y1 + r, -math.pi * 0.5, 0.0),
        (x2 - r, y2 - r, 0.0, math.pi * 0.5),
        (x1 + r, y2 - r, math.pi * 0.5, math.pi),
        (x1 + r, y1 + r, math.pi, math.pi * 1.5),
    ]
    for cx, cy, a_start, a_end in corners:
        for i in range(arc_steps + 1):
            ang = a_start + (a_end - a_start) * (i / arc_steps)
            pts.append(cx + r * math.cos(ang))
            pts.append(cy + r * math.sin(ang))
    return pts


def draw_rounded_rect(
    canvas: "tk.Canvas",
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    radius: float = 16.0,
    **kwargs,
) -> int:
    kwargs.pop("smooth", None)
    kwargs.setdefault("joinstyle", "round")
    pts = _build_rounded_rect_arc_points(x1, y1, x2, y2, radius, arc_steps=8)
    return canvas.create_polygon(pts, smooth=False, **kwargs)


def draw_offset_gradient_feature_card(
    canvas: "tk.Canvas",
    cover_engine: CoverThumbnailEngine,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    grad_start: Tuple[int, int, int],
    grad_end: Tuple[int, int, int],
    grad_fallback_hex: str,
    card_bg: str,
    card_border: str,
    page_bg_rgb: Tuple[int, int, int],
    offset_px: float = 6.0,
    radius: float = 18.0,
    border_width: int = 1,
) -> None:
    w = int(max(10, x2 - x1))
    h = int(max(10, y2 - y1))

    # 1. Offset Gradient Backing Layer (`RGBA` with transparent corners!)
    grad_photo = cover_engine.get_gradient_card_photo(
        w, h, grad_start, grad_end, page_bg_rgb, radius=int(radius), alpha=1.0
    )
    if grad_photo is not None:
        canvas.create_image(x1 + offset_px, y1 + offset_px, image=grad_photo, anchor="nw")
    else:
        draw_rounded_rect(
            canvas,
            x1 + offset_px,
            y1 + offset_px,
            x2 + offset_px,
            y2 + offset_px,
            radius=radius,
            fill=grad_fallback_hex,
            outline="",
        )

    # 2. Foreground Crisp Card (`smooth=False` exact trigonometric arc rounded rectangle!)
    draw_rounded_rect(
        canvas,
        x1,
        y1,
        x2,
        y2,
        radius=radius,
        fill=card_bg,
        outline=card_border,
        width=border_width,
    )


def draw_pill_badge(
    canvas: "tk.Canvas",
    x: float,
    y: float,
    text: str,
    bg: str = "#F1F5F9",
    fg: str = "#475569",
    border: str = "#E2E8F0",
    font_size: int = 9,
    pad_x: int = 9,
    pad_y: int = 4,
    anchor: str = "nw",
    tags: Tuple[str, ...] = (),
) -> Tuple[int, int, float, float]:
    """
    Draws a rounded pill badge using `UI_FONT` (native Traditional Chinese font, minimum 9pt)
    so CJK text inside badges never squishes together!
    """
    effective_size = max(9, int(font_size))
    tid = canvas.create_text(
        0, 0, text=text, font=(UI_FONT, effective_size, "bold"), fill=fg, anchor="nw", tags=tags
    )
    bbox = canvas.bbox(tid)
    tw = (bbox[2] - bbox[0]) if bbox else len(text) * 9
    th = (bbox[3] - bbox[1]) if bbox else 15
    bw = tw + pad_x * 2
    bh = th + pad_y * 2

    if anchor == "ne":
        rx1, ry1 = x - bw, y
    elif anchor == "center":
        rx1, ry1 = x - bw * 0.5, y - bh * 0.5
    else:
        rx1, ry1 = x, y

    rx2, ry2 = rx1 + bw, ry1 + bh
    rid = draw_rounded_rect(
        canvas, rx1, ry1, rx2, ry2, radius=bh * 0.5, fill=bg, outline=border, width=1, tags=tags
    )
    canvas.coords(tid, rx1 + pad_x, ry1 + pad_y)
    canvas.tag_raise(tid, rid)
    return rid, tid, bw, bh


def compute_floating_glass_bar_layout(
    gx1: float,
    gy1: float,
    gx2: float,
    gy2: float,
) -> Dict[str, object]:
    """
    Computes strictly non-overlapping coordinates inside the right-hand Frosted Glass Card
    of the Floating Console so the `Menu Height` badge NEVER overlaps `CH90..CH93` angle/height text!
    Returns a dictionary of coordinates verified by unit tests.
    """
    badge_w = 104.0
    badge_h = 56.0
    badge_x2 = gx2 - 12.0
    badge_x1 = badge_x2 - badge_w
    badge_y2 = gy2 - 12.0
    badge_y1 = badge_y2 - badge_h

    # Reserve at least 14px horizontal clearance to the left of `badge_x1` for CH90..93 values!
    value_right_x = badge_x1 - 14.0
    value_col_width = 58.0
    bar_x1 = gx1 + 104.0
    bar_x2 = max(bar_x1 + 54.0, value_right_x - value_col_width - 8.0)

    row_ys = [gy1 + 36.0 + idx * 23.0 for idx in range(4)]

    return {
        "bar_x1": bar_x1,
        "bar_x2": bar_x2,
        "value_right_x": value_right_x,
        "row_ys": row_ys,
        "badge_bounds": (badge_x1, badge_y1, badge_x2, badge_y2),
    }


# ==============================================================================
# 11. STANDALONE GUI — #46 DIMENSIONAL LAYERING + AUTO OS DARK MODE
# ==============================================================================

class MinitoOSCPoseApp:
    def __init__(self, root: "tk.Tk"):
        self.root = root
        self.root.title("Dimensional Layering - UI Style #46 · Minito_OSCPOSE (Design in Depth)")
        self.root.geometry("1300x890")
        self.root.minsize(1120, 780)

        self.osc_client = MinitoOSCClient("127.0.0.1", 9000)
        self.engine = TDMStreamEngine(self.osc_client)
        self.cover_engine = CoverThumbnailEngine(thumb_width=88, thumb_height=58)

        # Theme state: "auto" (follows OS Dark Mode automatically), "dark", or "light"
        self.theme_mode: str = "auto"
        self.is_dark_mode: bool = detect_system_dark_mode()
        self.palette: DimensionalPalette = DARK_PALETTE if self.is_dark_mode else LIGHT_PALETTE
        self._last_os_dark_check: float = time.monotonic()

        self.avaterpose_root = get_avaterpose_root_dir()
        self.categories_map: Dict[str, List[PoseFileEntry]] = {}
        self.all_category_infos: List[CategoryInfo] = []
        self.category_infos: List[CategoryInfo] = []
        self.selected_category_idx: int = 0
        self.selected_category_name: Optional[str] = None
        self.hovered_category_idx: Optional[int] = None

        self.current_category_entries: List[PoseFileEntry] = []
        self.filtered_entries: List[PoseFileEntry] = []
        self.selected_pose_filepath: Optional[str] = None
        self.hovered_pose_idx: Optional[int] = None
        self.selected_muscle_group: str = "ALL"

        self._build_ui()
        self._apply_theme_palette()
        self._rescan_avaterpose_folder()
        self.engine.evaluate_frame(0.0)
        self._refresh_curve_list()
        self.engine.start_background_loop()
        self._schedule_ui_refresh()

    # --------------------------------------------------------------------------
    # OS DARK MODE DETECTION & DYNAMIC THEME SWITCHING
    # --------------------------------------------------------------------------

    def set_theme_mode(self, mode: str) -> None:
        self.theme_mode = mode
        if mode == "auto":
            target_dark = detect_system_dark_mode()
        elif mode == "dark":
            target_dark = True
        else:
            target_dark = False

        self.is_dark_mode = target_dark
        self.palette = DARK_PALETTE if self.is_dark_mode else LIGHT_PALETTE
        self.cover_engine.clear_cache()
        self._apply_theme_palette()

    def _cycle_theme_mode(self) -> None:
        order = ["auto", "dark", "light"]
        next_idx = (order.index(self.theme_mode) + 1) % len(order) if self.theme_mode in order else 0
        self.set_theme_mode(order[next_idx])

    def _poll_os_dark_mode_if_auto(self) -> None:
        if self.theme_mode != "auto":
            return
        now = time.monotonic()
        if now - self._last_os_dark_check < 1.2:
            return
        self._last_os_dark_check = now

        os_dark = detect_system_dark_mode()
        if os_dark != self.is_dark_mode:
            self.is_dark_mode = os_dark
            self.palette = DARK_PALETTE if self.is_dark_mode else LIGHT_PALETTE
            self.cover_engine.clear_cache()
            self._apply_theme_palette()

    def _get_theme_badge_text(self) -> str:
        if self.theme_mode == "auto":
            state_str = "深色 Dark" if self.is_dark_mode else "淺色 Light"
            return f"🌗 自動跟隨系統 ({state_str})"
        elif self.theme_mode == "dark":
            return "🌙 強制深色模式 (Dark)"
        else:
            return "☀️ 強制淺色模式 (Light)"

    def _apply_theme_palette(self) -> None:
        p = self.palette
        self.root.configure(bg=p.page_bg)
        self.main_container.configure(bg=p.page_bg)
        self.features_grid.configure(bg=p.page_bg)

        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(
            "Depth.Treeview",
            background=p.card_bg,
            fieldbackground=p.card_bg,
            foreground=p.text_primary,
            rowheight=28,
            borderwidth=0,
            font=(UI_FONT, 9),
        )
        style.configure(
            "Depth.Treeview.Heading",
            background=p.card_hover_bg,
            foreground=p.text_primary,
            borderwidth=0,
            font=(UI_FONT, 9, "bold"),
            padding=(6, 5),
        )
        style.map(
            "Depth.Treeview",
            background=[("selected", "#10B981")],
            foreground=[("selected", "#FFFFFF")],
        )
        style.configure(
            "Floating.Horizontal.TScale",
            background="#162033",
            troughcolor="#334155",
            borderwidth=0,
            lightcolor="#162033",
            darkcolor="#162033",
        )

        self.navbar_frame.configure(bg=p.nav_bg, highlightbackground=p.nav_border)
        self.nav_left_lbl.configure(bg=p.nav_bg, fg=p.text_secondary)
        self.nav_center_lbl.configure(bg=p.nav_bg, fg=p.text_primary)
        self.nav_conn_box.configure(bg=p.nav_bg)
        for lbl in self.nav_conn_labels:
            lbl.configure(bg=p.nav_bg, fg=p.text_secondary)
        self.ip_entry.configure(bg=p.input_bg, fg=p.text_primary, insertbackground=p.text_primary)
        self.port_entry.configure(bg=p.input_bg, fg=p.text_primary, insertbackground=p.text_primary)
        self.bus_spin.configure(bg=p.input_bg, fg=p.text_primary)
        self.tdm_chk.configure(
            bg=p.nav_bg, fg=p.text_primary, activebackground=p.nav_bg, selectcolor=p.input_bg
        )
        self.btn_theme_toggle.configure(
            text=self._get_theme_badge_text(),
            bg="#1E293B" if p.is_dark else "#F1F5F9",
            fg="#F8FAFC" if p.is_dark else "#0F172A",
            activebackground="#334155" if p.is_dark else "#E2E8F0",
        )

        self.hero_canvas.configure(bg=p.page_bg)
        for col_canvas in (self.col1_canvas, self.col2_canvas, self.col3_canvas):
            col_canvas.configure(bg=p.page_bg)

        self.col1_inner.configure(bg=p.card_bg)
        self.col1_search_bar.configure(bg=p.card_hover_bg, highlightbackground=p.card_border)
        self.cat_search_icon_lbl.configure(bg=p.card_hover_bg, fg=p.text_secondary)
        self.cat_search_entry.configure(bg=p.card_bg, fg=p.text_primary, insertbackground=p.text_primary)
        self.btn_clear_cat_search.configure(
            bg=p.card_hover_bg, fg=p.text_secondary, activebackground=p.card_border, activeforeground=p.text_primary
        )
        self.btn_choose_pose_dir.configure(
            bg=p.layer1_icon_bg, fg=p.layer1_icon_fg, activebackground=p.card_border
        )
        self.btn_create_local_dir.configure(
            bg=p.card_bg, fg=p.text_primary, activebackground=p.card_border
        )
        self.cat_canvas.configure(bg=p.card_bg)

        self.col2_inner.configure(bg=p.card_bg)
        self.col2_search_bar.configure(bg=p.card_hover_bg, highlightbackground=p.card_border)
        self.search_icon_lbl.configure(bg=p.card_hover_bg, fg=p.text_secondary)
        self.search_entry.configure(bg=p.card_bg, fg=p.text_primary, insertbackground=p.text_primary)
        self.chk_auto_apply.configure(
            bg=p.card_hover_bg, fg=p.text_primary, activebackground=p.card_hover_bg, selectcolor=p.card_bg
        )
        self.chk_rest_pose.configure(
            bg=p.card_hover_bg, fg=p.text_primary, activebackground=p.card_hover_bg, selectcolor=p.card_bg
        )
        self.pose_canvas.configure(bg=p.card_bg)

        self.col3_inner.configure(bg=p.card_bg)
        self.col3_filter_bar.configure(bg=p.card_bg)
        self._set_muscle_group_filter(self.selected_muscle_group)

        self.floating_canvas.configure(bg=p.page_bg)

        self._redraw_hero_section()
        self._redraw_feature_col_1()
        self._redraw_feature_col_2()
        self._redraw_feature_col_3()
        self._redraw_category_cards()
        self._redraw_pose_cards()
        self._redraw_floating_console()

    # --------------------------------------------------------------------------
    # BUILD UI LAYOUT
    # --------------------------------------------------------------------------

    def _build_ui(self) -> None:
        p = self.palette

        # 1. STICKY TOP NAVBAR
        self.navbar_frame = tk.Frame(
            self.root,
            bg=p.nav_bg,
            highlightbackground=p.nav_border,
            highlightthickness=1,
            padx=20,
            pady=8,
        )
        self.navbar_frame.pack(fill="x", side="top")

        self.nav_left_lbl = tk.Label(
            self.navbar_frame,
            text="← Minito_OSCPOSE",
            bg=p.nav_bg,
            fg=p.text_secondary,
            font=(UI_FONT, 10, "bold"),
        )
        self.nav_left_lbl.pack(side="left", padx=(0, 14))

        self.nav_center_lbl = tk.Label(
            self.navbar_frame,
            text="#46 Dimensional Layering · Design in Depth",
            bg=p.nav_bg,
            fg=p.text_primary,
            font=(UI_FONT, 11, "bold"),
        )
        self.nav_center_lbl.pack(side="left")

        self.btn_theme_toggle = tk.Button(
            self.navbar_frame,
            text=self._get_theme_badge_text(),
            command=self._cycle_theme_mode,
            bg="#F1F5F9",
            fg="#0F172A",
            relief="flat",
            bd=0,
            padx=12,
            pady=4,
            cursor="hand2",
            font=(UI_FONT, 9, "bold"),
        )
        self.btn_theme_toggle.pack(side="right", padx=(8, 0))

        self.nav_conn_box = tk.Frame(self.navbar_frame, bg=p.nav_bg)
        self.nav_conn_box.pack(side="right", padx=6)
        self.nav_conn_labels: List[tk.Label] = []

        self.ip_var = tk.StringVar(value="127.0.0.1")
        self.port_var = tk.IntVar(value=9000)
        self.tdm_var = tk.BooleanVar(value=True)
        self.bus_var = tk.IntVar(value=2)
        self.enable_var = tk.BooleanVar(value=False)
        self.freeze_var = tk.BooleanVar(value=False)

        lbl_osc = tk.Label(self.nav_conn_box, text="OSC 目標:", font=(UI_FONT, 9, "bold"))
        lbl_osc.pack(side="left", padx=(0, 4))
        self.nav_conn_labels.append(lbl_osc)

        self.ip_entry = tk.Entry(
            self.nav_conn_box, textvariable=self.ip_var, width=11, relief="solid", bd=1, font=(UI_FONT, 9)
        )
        self.ip_entry.pack(side="left", padx=2, ipady=1)

        lbl_colon = tk.Label(self.nav_conn_box, text=":", font=(UI_FONT, 9, "bold"))
        lbl_colon.pack(side="left")
        self.nav_conn_labels.append(lbl_colon)

        self.port_entry = tk.Entry(
            self.nav_conn_box, textvariable=self.port_var, width=5, relief="solid", bd=1, font=(UI_FONT, 9)
        )
        self.port_entry.pack(side="left", padx=2, ipady=1)

        tk.Button(
            self.nav_conn_box,
            text="套用",
            command=self._apply_connection,
            bg="#6366F1",
            fg="#FFFFFF",
            activebackground="#4F46E5",
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            padx=9,
            pady=2,
            cursor="hand2",
            font=(UI_FONT, 9, "bold"),
        ).pack(side="left", padx=(4, 10))

        self.tdm_chk = tk.Checkbutton(
            self.nav_conn_box,
            text="TDM 多工同步",
            variable=self.tdm_var,
            command=self._on_mode_change,
            font=(UI_FONT, 9, "bold"),
        )
        self.tdm_chk.pack(side="left", padx=2)

        lbl_bus = tk.Label(self.nav_conn_box, text="匯流排:", font=(UI_FONT, 9))
        lbl_bus.pack(side="left", padx=(4, 2))
        self.nav_conn_labels.append(lbl_bus)

        self.bus_spin = tk.Spinbox(
            self.nav_conn_box,
            from_=1,
            to=4,
            textvariable=self.bus_var,
            width=2,
            command=self._on_mode_change,
            relief="solid",
            bd=1,
            font=(UI_FONT, 9, "bold"),
        )
        self.bus_spin.pack(side="left", padx=2)

        # MAIN CONTAINER
        self.main_container = tk.Frame(self.root, bg=p.page_bg)
        self.main_container.pack(fill="both", expand=True, padx=22, pady=(8, 14))

        # 2. HERO WITH LAYERED CARDS
        self.hero_canvas = tk.Canvas(
            self.main_container,
            height=138,
            bg=p.page_bg,
            highlightthickness=0,
            bd=0,
        )
        self.hero_canvas.pack(fill="x", pady=(0, 10))
        self.hero_canvas.bind("<Configure>", lambda _e: self._redraw_hero_section())
        self.hero_canvas.bind("<Button-1>", self._on_hero_canvas_click)

        # 3. FEATURE CARDS WITH OFFSET GRADIENT SHADOWS
        self.features_grid = tk.Frame(self.main_container, bg=p.page_bg)
        self.features_grid.pack(fill="both", expand=True, pady=(0, 10))
        self.features_grid.grid_columnconfigure(0, weight=33, minsize=340)
        self.features_grid.grid_columnconfigure(1, weight=34, minsize=360)
        self.features_grid.grid_columnconfigure(2, weight=33, minsize=350)
        self.features_grid.grid_rowconfigure(0, weight=1)

        # --- FEATURE CARD 1: LAYER 1 (Category Cover Gallery + Category Quick Search + Folder Selector) ---
        self.col1_canvas = tk.Canvas(self.features_grid, bg=p.page_bg, highlightthickness=0, bd=0)
        self.col1_canvas.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.col1_inner = tk.Frame(self.col1_canvas, bg=p.card_bg, bd=0, highlightthickness=0)

        self.col1_search_bar = tk.Frame(
            self.col1_inner,
            bg=p.card_hover_bg,
            highlightbackground=p.card_border,
            highlightthickness=1,
            padx=6,
            pady=5,
        )
        self.col1_search_bar.pack(fill="x", pady=(0, 6))

        self.cat_search_icon_lbl = tk.Label(self.col1_search_bar, text="🔍", font=(UI_FONT, 9))
        self.cat_search_icon_lbl.pack(side="left", padx=(0, 3))

        self.cat_search_var = tk.StringVar(value="")
        self.cat_search_var.trace_add("write", lambda *_: self._filter_category_list())
        self.cat_search_entry = tk.Entry(
            self.col1_search_bar, textvariable=self.cat_search_var, relief="solid", bd=1, font=(UI_FONT, 9)
        )
        self.cat_search_entry.pack(side="left", fill="x", expand=True, ipady=1, padx=(0, 2))

        self.btn_clear_cat_search = tk.Button(
            self.col1_search_bar,
            text="✕",
            command=lambda: self.cat_search_var.set(""),
            relief="flat",
            bd=0,
            padx=4,
            pady=1,
            cursor="hand2",
            font=(UI_FONT, 9, "bold"),
        )
        self.btn_clear_cat_search.pack(side="left", padx=(0, 4))

        self.btn_choose_pose_dir = tk.Button(
            self.col1_search_bar,
            text="📁 選目錄",
            command=self._choose_custom_avaterpose_folder,
            relief="flat",
            bd=0,
            padx=6,
            pady=2,
            cursor="hand2",
            font=(UI_FONT, 9, "bold"),
        )
        self.btn_choose_pose_dir.pack(side="left", padx=(0, 3))

        self.btn_create_local_dir = tk.Button(
            self.col1_search_bar,
            text="➕ 本地建立",
            command=self._create_local_avaterpose_folder_ui,
            relief="solid",
            bd=1,
            padx=6,
            pady=1,
            cursor="hand2",
            font=(UI_FONT, 9, "bold"),
        )
        self.btn_create_local_dir.pack(side="left")

        cat_list_wrap = tk.Frame(self.col1_inner, bg=p.card_bg, bd=0, highlightthickness=0)
        cat_list_wrap.pack(fill="both", expand=True)

        self.cat_canvas = tk.Canvas(cat_list_wrap, bg=p.card_bg, highlightthickness=0, bd=0)
        self.cat_scrollbar = ttk.Scrollbar(cat_list_wrap, orient="vertical", command=self.cat_canvas.yview)
        self.cat_canvas.configure(yscrollcommand=self.cat_scrollbar.set)
        self.cat_canvas.pack(side="left", fill="both", expand=True)
        self.cat_scrollbar.pack(side="right", fill="y")

        self.col1_canvas.bind("<Configure>", lambda _e: self._redraw_feature_col_1())
        self.col1_canvas.bind("<Button-1>", self._on_col1_header_click)
        self.cat_canvas.bind("<Configure>", lambda _e: self._redraw_category_cards())
        self.cat_canvas.bind("<Motion>", self._on_cat_canvas_motion)
        self.cat_canvas.bind("<Leave>", self._on_cat_canvas_leave)
        self.cat_canvas.bind("<Button-1>", self._on_cat_canvas_click)
        self.cat_canvas.bind("<MouseWheel>", lambda e: self.cat_canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))
        self.cat_canvas.bind("<Button-4>", lambda _e: self.cat_canvas.yview_scroll(-1, "units"))
        self.cat_canvas.bind("<Button-5>", lambda _e: self.cat_canvas.yview_scroll(1, "units"))

        # --- FEATURE CARD 2: LAYER 2 ---
        self.col2_canvas = tk.Canvas(self.features_grid, bg=p.page_bg, highlightthickness=0, bd=0)
        self.col2_canvas.grid(row=0, column=1, sticky="nsew", padx=8)
        self.col2_inner = tk.Frame(self.col2_canvas, bg=p.card_bg, bd=0, highlightthickness=0)

        self.col2_search_bar = tk.Frame(
            self.col2_inner,
            bg=p.card_hover_bg,
            highlightbackground=p.card_border,
            highlightthickness=1,
            padx=8,
            pady=5,
        )
        self.col2_search_bar.pack(fill="x", pady=(0, 6))

        self.search_icon_lbl = tk.Label(self.col2_search_bar, text="🔍", font=(UI_FONT, 9))
        self.search_icon_lbl.pack(side="left", padx=(0, 4))

        self.search_var = tk.StringVar(value="")
        self.search_var.trace_add("write", lambda *_: self._filter_anim_list())
        self.search_entry = tk.Entry(
            self.col2_search_bar, textvariable=self.search_var, relief="solid", bd=1, font=(UI_FONT, 9)
        )
        self.search_entry.pack(side="left", fill="x", expand=True, ipady=1, padx=(0, 6))

        self.auto_apply_var = tk.BooleanVar(value=True)
        self.chk_auto_apply = tk.Checkbutton(
            self.col2_search_bar,
            text="點選套用",
            variable=self.auto_apply_var,
            font=(UI_FONT, 9, "bold"),
        )
        self.chk_auto_apply.pack(side="left", padx=2)

        self.rest_fallback_var = tk.BooleanVar(value=True)
        self.chk_rest_pose = tk.Checkbutton(
            self.col2_search_bar,
            text="自然站姿",
            variable=self.rest_fallback_var,
            command=self._on_rest_fallback_toggle,
            font=(UI_FONT, 9, "bold"),
        )
        self.chk_rest_pose.pack(side="left", padx=2)

        pose_list_wrap = tk.Frame(self.col2_inner, bg=p.card_bg, bd=0, highlightthickness=0)
        pose_list_wrap.pack(fill="both", expand=True)

        self.pose_canvas = tk.Canvas(pose_list_wrap, bg=p.card_bg, highlightthickness=0, bd=0)
        self.pose_scrollbar = ttk.Scrollbar(pose_list_wrap, orient="vertical", command=self.pose_canvas.yview)
        self.pose_canvas.configure(yscrollcommand=self.pose_scrollbar.set)
        self.pose_canvas.pack(side="left", fill="both", expand=True)
        self.pose_scrollbar.pack(side="right", fill="y")

        self.col2_canvas.bind("<Configure>", lambda _e: self._redraw_feature_col_2())
        self.col2_canvas.bind("<Button-1>", self._on_col2_header_click)
        self.pose_canvas.bind("<Configure>", lambda _e: self._redraw_pose_cards())
        self.pose_canvas.bind("<Motion>", self._on_pose_canvas_motion)
        self.pose_canvas.bind("<Leave>", self._on_pose_canvas_leave)
        self.pose_canvas.bind("<Button-1>", self._on_pose_canvas_click)
        self.pose_canvas.bind("<MouseWheel>", lambda e: self.pose_canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))
        self.pose_canvas.bind("<Button-4>", lambda _e: self.pose_canvas.yview_scroll(-1, "units"))
        self.pose_canvas.bind("<Button-5>", lambda _e: self.pose_canvas.yview_scroll(1, "units"))

        # --- FEATURE CARD 3: LAYER 3 ---
        self.col3_canvas = tk.Canvas(self.features_grid, bg=p.page_bg, highlightthickness=0, bd=0)
        self.col3_canvas.grid(row=0, column=2, sticky="nsew", padx=(8, 0))
        self.col3_inner = tk.Frame(self.col3_canvas, bg=p.card_bg, bd=0, highlightthickness=0)

        self.col3_filter_bar = tk.Frame(self.col3_inner, bg=p.card_bg, bd=0, highlightthickness=0)
        self.col3_filter_bar.pack(fill="x", pady=(0, 6))

        self.group_buttons: Dict[str, tk.Button] = {}
        groups = [
            ("ALL", "全部(93)"),
            ("Root & Height", "根骨骼(4)"),
            ("Torso & Head", "軀幹(15)"),
            ("Legs", "雙腿(16)"),
            ("Arms", "雙臂(18)"),
            ("Fingers", "手指(40)"),
        ]
        for g_key, g_label in groups:
            btn = tk.Button(
                self.col3_filter_bar,
                text=g_label,
                command=lambda k=g_key: self._set_muscle_group_filter(k),
                relief="flat",
                bd=0,
                padx=7,
                pady=3,
                cursor="hand2",
                font=(UI_FONT, 9, "bold"),
            )
            btn.pack(side="left", padx=(0, 3))
            self.group_buttons[g_key] = btn

        tree_wrap = tk.Frame(self.col3_inner, bg=p.card_bg, bd=0, highlightthickness=0)
        tree_wrap.pack(fill="both", expand=True)

        cols = ("channel_id", "group", "muscle_name", "has_curve", "current_val")
        self.tree = ttk.Treeview(tree_wrap, columns=cols, show="headings", style="Depth.Treeview")
        self.tree.heading("channel_id", text="CH")
        self.tree.heading("group", text="部位")
        self.tree.heading("muscle_name", text="Humanoid 通道名稱")
        self.tree.heading("has_curve", text="狀態")
        self.tree.heading("current_val", text="數值")

        self.tree.column("channel_id", width=36, anchor="center")
        self.tree.column("group", width=78, anchor="center")
        self.tree.column("muscle_name", width=148, anchor="w")
        self.tree.column("has_curve", width=56, anchor="center")
        self.tree.column("current_val", width=62, anchor="e")

        tree_scroll = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        tree_scroll.pack(side="right", fill="y")

        self.col3_canvas.bind("<Configure>", lambda _e: self._redraw_feature_col_3())
        self._populate_tree_rows()

        # ----------------------------------------------------------------------
        # 4. FLOATING UI ELEMENTS SECTION (`bg-gradient-to-br from-slate-900 to-slate-800 rounded-3xl`)
        # ----------------------------------------------------------------------
        self.floating_canvas = tk.Canvas(
            self.main_container,
            height=178,
            bg=p.page_bg,
            highlightthickness=0,
            bd=0,
        )
        self.floating_canvas.pack(fill="x")
        self.floating_canvas.bind("<Configure>", lambda _e: self._redraw_floating_console())
        self.floating_canvas.bind("<Button-1>", self._on_floating_canvas_click)

        # Match the exact mid-slate color `#162033` of the console gradient so there are no dark box corners!
        console_mid_hex = "#162033"
        self.floating_sliders_frame = tk.Frame(self.floating_canvas, bg=console_mid_hex, bd=0, highlightthickness=0)

        # Row 1: Height Radial Slider (`Minito/OSC/Height`)
        h_row = tk.Frame(self.floating_sliders_frame, bg=console_mid_hex, bd=0, highlightthickness=0)
        h_row.pack(fill="x", pady=(0, 6))

        tk.Label(
            h_row,
            text="📏 角色高度調整 (Height):",
            bg=console_mid_hex,
            fg="#F1F5F9",
            font=(UI_FONT, 9, "bold"),
            width=21,
            anchor="w",
        ).pack(side="left")

        self.height_radial_var = tk.DoubleVar(value=0.5)
        self.height_label_var = tk.StringVar(value="50% (+0.00m)")
        self.height_scale = ttk.Scale(
            h_row,
            from_=0.0,
            to=1.0,
            orient="horizontal",
            variable=self.height_radial_var,
            command=self._on_height_slider_change,
            style="Floating.Horizontal.TScale",
        )
        self.height_scale.pack(side="left", fill="x", expand=True, padx=8)

        tk.Label(
            h_row,
            textvariable=self.height_label_var,
            bg="#1E293B",
            fg="#38BDF8",
            padx=6,
            pady=2,
            font=(UI_FONT, 9, "bold"),
            width=13,
        ).pack(side="left", padx=(0, 6))

        tk.Button(
            h_row,
            text="重置 50%",
            command=self._reset_height,
            bg="#334155",
            fg="#FFFFFF",
            activebackground="#475569",
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            padx=8,
            pady=2,
            cursor="hand2",
            font=(UI_FONT, 9, "bold"),
        ).pack(side="left")

        # Row 2: Timeline Scrubber
        t_row = tk.Frame(self.floating_sliders_frame, bg=console_mid_hex, bd=0, highlightthickness=0)
        t_row.pack(fill="x")

        tk.Label(
            t_row,
            text="⏱️ 時間軸與播放進度:",
            bg=console_mid_hex,
            fg="#F1F5F9",
            font=(UI_FONT, 9, "bold"),
            width=21,
            anchor="w",
        ).pack(side="left")

        self.timeline_var = tk.DoubleVar(value=0.0)
        self.timeline_scale = ttk.Scale(
            t_row,
            from_=0.0,
            to=3.0,
            orient="horizontal",
            variable=self.timeline_var,
            command=self._on_scrub,
            style="Floating.Horizontal.TScale",
        )
        self.timeline_scale.pack(side="left", fill="x", expand=True, padx=8)

        self.time_label_var = tk.StringVar(value="0.00s / 3.00s")
        tk.Label(
            t_row,
            textvariable=self.time_label_var,
            bg="#1E293B",
            fg="#A5B4FC",
            padx=6,
            pady=2,
            font=(UI_FONT, 9, "bold"),
            width=13,
        ).pack(side="left", padx=(0, 6))

        self.loop_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            t_row,
            text="循環播放",
            variable=self.loop_var,
            command=lambda: setattr(self.engine, "loop", self.loop_var.get()),
            bg=console_mid_hex,
            fg="#E2E8F0",
            activebackground=console_mid_hex,
            selectcolor="#1E293B",
            font=(UI_FONT, 9, "bold"),
        ).pack(side="left")

        self.speed_var = tk.DoubleVar(value=1.0)
        self.hz_var = tk.DoubleVar(value=45.0)
        self.file_label_var = tk.StringVar(
            value="BuiltIn_Wave_And_Fingers_Demo · 50/93 通道 · 內建範例"
        )

        self.cat_listbox = None
        self.anim_listbox = None

    # --------------------------------------------------------------------------
    # SECTION 2 RENDERER: HERO WITH LAYERED CARDS (`46-dimensional-layering.html`)
    # --------------------------------------------------------------------------

    def _redraw_hero_section(self) -> None:
        c = self.hero_canvas
        c.delete("all")
        w = max(800, c.winfo_width())
        h = max(130, c.winfo_height())
        p = self.palette
        page_rgb = _hex_to_rgb(p.page_bg)

        c.create_text(
            8,
            12,
            text="Design in Depth",
            fill=p.text_primary,
            font=(UI_FONT, 24, "bold"),
            anchor="nw",
        )
        c.create_text(
            10,
            56,
            text="Create visual hierarchy through layered elements, shadows, and depth.\n"
                 "自動顯示分類 cover.jpg 封面 · 無封面自動顯示 3D 資料夾圖片 · 自動偵測系統深色模式。",
            fill=p.text_secondary,
            font=(UI_FONT, 9),
            anchor="nw",
        )

        draw_pill_badge(
            c,
            10,
            102,
            f"🎞️ {self.file_label_var.get()}",
            bg="#1E293B" if p.is_dark else "#E2E8F0",
            fg="#F8FAFC" if p.is_dark else "#0F172A",
            border="#334155" if p.is_dark else "#CBD5E1",
            font_size=9,
            pad_x=10,
            pad_y=4,
        )

        # Right Side: "Stacked Perspectives" 3-Layer RGBA Gradient Card Stack (zero black corner spikes!)
        stack_w = min(510, int(w * 0.45))
        stack_h = h - 22
        sx1 = w - stack_w - 18
        sy1 = 6

        bg_layer_photo = self.cover_engine.get_gradient_card_photo(
            stack_w, stack_h, p.hero_back_start, p.hero_back_end, page_rgb, radius=22, alpha=0.25 if not p.is_dark else 0.35
        )
        if bg_layer_photo:
            c.create_image(sx1 + 14, sy1 + 12, image=bg_layer_photo, anchor="nw")
        else:
            draw_rounded_rect(c, sx1 + 14, sy1 + 12, sx1 + stack_w + 14, sy1 + stack_h + 12, radius=22, fill="#C7D2FE", outline="")

        mid_layer_photo = self.cover_engine.get_gradient_card_photo(
            stack_w, stack_h, p.hero_mid_start, p.hero_mid_end, page_rgb, radius=22, alpha=0.50 if not p.is_dark else 0.60
        )
        if mid_layer_photo:
            c.create_image(sx1 + 7, sy1 + 6, image=mid_layer_photo, anchor="nw")
        else:
            draw_rounded_rect(c, sx1 + 7, sy1 + 6, sx1 + stack_w + 7, sy1 + stack_h + 6, radius=22, fill="#818CF8", outline="")

        front_layer_photo = self.cover_engine.get_gradient_card_photo(
            stack_w, stack_h, p.hero_front_start, p.hero_front_end, page_rgb, radius=22, alpha=1.0
        )
        if front_layer_photo:
            c.create_image(sx1, sy1, image=front_layer_photo, anchor="nw")
        else:
            draw_rounded_rect(c, sx1, sy1, sx1 + stack_w, sy1 + stack_h, radius=22, fill="#4F46E5", outline="")

        c.create_text(
            sx1 + 22,
            sy1 + 12,
            text="Stacked Perspectives · 93 通道動作串流",
            fill="#FFFFFF",
            font=(UI_FONT, 12, "bold"),
            anchor="nw",
        )
        c.create_text(
            sx1 + 22,
            sy1 + 38,
            text="第 0 層 Override (高度與趴姿/臥姿傾角) + 89 層 Additive 全身與手指肌肉",
            fill="#E0E7FF",
            font=(UI_FONT, 9),
            anchor="nw",
        )

        self._hero_btn_bounds: Dict[str, Tuple[float, float, float, float]] = {}

        is_en = self.enable_var.get()
        btn1_bg = "#10B981" if is_en else "#FFFFFF"
        btn1_fg = "#FFFFFF" if is_en else "#4F46E5"
        btn1_txt = "● OSC 串流運行中 (ON)" if is_en else "▶ 啟用 OSC 串流 (OFF)"
        bx1, by1, bx2, by2 = sx1 + 22, sy1 + 66, sx1 + 218, sy1 + 98
        draw_rounded_rect(c, bx1, by1, bx2, by2, radius=10, fill=btn1_bg, outline="")
        c.create_text((bx1 + bx2) * 0.5, (by1 + by2) * 0.5, text=btn1_txt, fill=btn1_fg, font=(UI_FONT, 9, "bold"))
        self._hero_btn_bounds["enable"] = (bx1, by1, bx2, by2)

        is_frz = self.freeze_var.get()
        btn2_bg = "#F59E0B" if is_frz else "#312E81"
        btn2_fg = "#FFFFFF"
        btn2_txt = "❄ 已凍結 (可開 APS)" if is_frz else "❄ 凍結姿勢 (APS 鎖定)"
        fx1, fy1, fx2, fy2 = sx1 + 226, sy1 + 66, sx1 + 392, sy1 + 98
        draw_rounded_rect(c, fx1, fy1, fx2, fy2, radius=10, fill=btn2_bg, outline="#6366F1")
        c.create_text((fx1 + fx2) * 0.5, (fy1 + fy2) * 0.5, text=btn2_txt, fill=btn2_fg, font=(UI_FONT, 9, "bold"))
        self._hero_btn_bounds["freeze"] = (fx1, fy1, fx2, fy2)

        rx1, ry1, rx2, ry2 = sx1 + 400, sy1 + 66, sx1 + stack_w - 16, sy1 + 98
        draw_rounded_rect(c, rx1, ry1, rx2, ry2, radius=10, fill="#4338CA", outline="#818CF8")
        c.create_text((rx1 + rx2) * 0.5, (ry1 + ry2) * 0.5, text="⚡ 重發", fill="#FFFFFF", font=(UI_FONT, 9, "bold"))
        self._hero_btn_bounds["resend"] = (rx1, ry1, rx2, ry2)

    def _on_hero_canvas_click(self, event) -> None:
        for key, (x1, y1, x2, y2) in getattr(self, "_hero_btn_bounds", {}).items():
            if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                if key == "enable":
                    self.enable_var.set(not self.enable_var.get())
                    self._on_toggle_enable()
                elif key == "freeze":
                    self.freeze_var.set(not self.freeze_var.get())
                    self._on_toggle_freeze()
                elif key == "resend":
                    self.engine.force_resend_all()
                break

    # --------------------------------------------------------------------------
    # SECTION 3 RENDERERS: 3 FEATURE CARDS WITH OFFSET GRADIENT BACKINGS
    # --------------------------------------------------------------------------

    def _redraw_feature_col_1(self) -> None:
        c = self.col1_canvas
        c.delete("all")
        w = max(260, c.winfo_width())
        h = max(280, c.winfo_height())
        p = self.palette
        page_rgb = _hex_to_rgb(p.page_bg)

        pad = 10
        x1, y1, x2, y2 = 4, 4, w - pad, h - pad
        draw_offset_gradient_feature_card(
            c,
            self.cover_engine,
            x1,
            y1,
            x2,
            y2,
            p.layer1_grad_start,
            p.layer1_grad_end,
            p.layer1_hex,
            p.card_bg,
            p.card_border,
            page_rgb,
            offset_px=7.0,
            radius=18.0,
        )

        draw_rounded_rect(c, x1 + 14, y1 + 14, x1 + 54, y1 + 54, radius=12, fill=p.layer1_icon_bg, outline="")
        c.create_rectangle(x1 + 24, y1 + 22, x1 + 34, y1 + 45, outline=p.layer1_icon_fg, width=2)
        c.create_polygon(
            x1 + 34, y1 + 25, x1 + 45, y1 + 31, x1 + 36, y1 + 45,
            outline=p.layer1_icon_fg, fill="", width=2
        )

        c.create_text(
            x1 + 64,
            y1 + 14,
            text="Layer 1 · 分類封面",
            fill=p.text_primary,
            font=(UI_FONT, 11, "bold"),
            anchor="nw",
        )

        short_dir = self.avaterpose_root
        if len(short_dir) > 28:
            short_dir = "…" + short_dir[-27:]
        c.create_text(
            x1 + 64,
            y1 + 36,
            text=f"📂 {short_dir}",
            fill=p.text_secondary,
            font=(UI_FONT, 9),
            anchor="nw",
        )

        self._col1_btn_bounds: Dict[str, Tuple[float, float, float, float]] = {}
        b1_x1, b1_y1, b1_x2, b1_y2 = x2 - 148, y1 + 15, x2 - 66, y1 + 39
        draw_rounded_rect(c, b1_x1, b1_y1, b1_x2, b1_y2, radius=8, fill=p.layer1_icon_bg, outline="")
        c.create_text((b1_x1 + b1_x2) * 0.5, (b1_y1 + b1_y2) * 0.5, text="🖼️ 設為封面", fill=p.layer1_icon_fg, font=(UI_FONT, 9, "bold"))
        self._col1_btn_bounds["set_cover"] = (b1_x1, b1_y1, b1_x2, b1_y2)

        b2_x1, b2_y1, b2_x2, b2_y2 = x2 - 60, y1 + 15, x2 - 12, y1 + 39
        draw_rounded_rect(c, b2_x1, b2_y1, b2_x2, b2_y2, radius=8, fill=p.card_hover_bg, outline=p.card_border)
        c.create_text((b2_x1 + b2_x2) * 0.5, (b2_y1 + b2_y2) * 0.5, text="🔄 掃描", fill=p.text_primary, font=(UI_FONT, 9))
        self._col1_btn_bounds["rescan"] = (b2_x1, b2_y1, b2_x2, b2_y2)

        # Inset inner frame by 16px from bottom/sides so rectangular Frame never pokes out of 18px rounded corners!
        c.create_window(
            x1 + 14,
            y1 + 64,
            width=max(100, (x2 - x1) - 28),
            height=max(100, (y2 - y1) - 80),
            window=self.col1_inner,
            anchor="nw",
        )

    def _on_col1_header_click(self, event) -> None:
        for key, (x1, y1, x2, y2) in getattr(self, "_col1_btn_bounds", {}).items():
            if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                if key == "set_cover":
                    self._set_selected_category_cover()
                elif key == "rescan":
                    self._rescan_avaterpose_folder()
                break

    def _redraw_feature_col_2(self) -> None:
        c = self.col2_canvas
        c.delete("all")
        w = max(280, c.winfo_width())
        h = max(280, c.winfo_height())
        p = self.palette
        page_rgb = _hex_to_rgb(p.page_bg)

        pad = 10
        x1, y1, x2, y2 = 4, 4, w - pad, h - pad
        draw_offset_gradient_feature_card(
            c,
            self.cover_engine,
            x1,
            y1,
            x2,
            y2,
            p.layer2_grad_start,
            p.layer2_grad_end,
            p.layer2_hex,
            p.card_bg,
            p.card_border,
            page_rgb,
            offset_px=7.0,
            radius=18.0,
        )

        draw_rounded_rect(c, x1 + 14, y1 + 14, x1 + 54, y1 + 54, radius=12, fill=p.layer2_icon_bg, outline="")
        c.create_rectangle(x1 + 23, y1 + 32, x1 + 45, y1 + 45, outline=p.layer2_icon_fg, width=2)
        c.create_line(x1 + 25, y1 + 27, x1 + 43, y1 + 27, fill=p.layer2_icon_fg, width=2)
        c.create_line(x1 + 28, y1 + 22, x1 + 40, y1 + 22, fill=p.layer2_icon_fg, width=2)

        c.create_text(
            x1 + 64,
            y1 + 14,
            text="Layer 2 · 動作清單",
            fill=p.text_primary,
            font=(UI_FONT, 11, "bold"),
            anchor="nw",
        )
        cache_badge_str = GLOBAL_CACHE_MANAGER.get_status_badge_text()
        c.create_text(
            x1 + 64,
            y1 + 36,
            text=f"點選即串流 · {cache_badge_str}",
            fill=p.text_secondary,
            font=(UI_FONT, 9),
            anchor="nw",
        )

        self._col2_btn_bounds: Dict[str, Tuple[float, float, float, float]] = {}
        btns = [
            ("rebuild_cache", "⚡ 快取", x2 - 218, x2 - 168),
            ("open_dir", "📂 目錄", x2 - 164, x2 - 114),
            ("browse", "📄 .anim", x2 - 110, x2 - 58),
            ("demo", "✨ 範例", x2 - 54, x2 - 10),
        ]
        for key, label, bx1, bx2 in btns:
            by1, by2 = y1 + 15, y1 + 39
            draw_rounded_rect(
                c, bx1, by1, bx2, by2, radius=8,
                fill=p.layer2_icon_bg if key == "browse" else p.card_hover_bg,
                outline="" if key == "browse" else p.card_border,
            )
            c.create_text(
                (bx1 + bx2) * 0.5,
                (by1 + by2) * 0.5,
                text=label,
                fill=p.layer2_icon_fg if key == "browse" else p.text_primary,
                font=(UI_FONT, 9, "bold" if key == "browse" else "normal"),
            )
            self._col2_btn_bounds[key] = (bx1, by1, bx2, by2)

        c.create_window(
            x1 + 14,
            y1 + 64,
            width=max(100, (x2 - x1) - 28),
            height=max(100, (y2 - y1) - 80),
            window=self.col2_inner,
            anchor="nw",
        )

    def _on_col2_header_click(self, event) -> None:
        for key, (x1, y1, x2, y2) in getattr(self, "_col2_btn_bounds", {}).items():
            if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                if key == "rebuild_cache":
                    self._rebuild_cache_ui()
                elif key == "open_dir":
                    self._open_avaterpose_folder()
                elif key == "browse":
                    self._browse_anim_file()
                elif key == "demo":
                    self._load_demo_anim()
                break

    def _redraw_feature_col_3(self) -> None:
        c = self.col3_canvas
        c.delete("all")
        w = max(260, c.winfo_width())
        h = max(280, c.winfo_height())
        p = self.palette
        page_rgb = _hex_to_rgb(p.page_bg)

        pad = 10
        x1, y1, x2, y2 = 4, 4, w - pad, h - pad
        draw_offset_gradient_feature_card(
            c,
            self.cover_engine,
            x1,
            y1,
            x2,
            y2,
            p.layer3_grad_start,
            p.layer3_grad_end,
            p.layer3_hex,
            p.card_bg,
            p.card_border,
            page_rgb,
            offset_px=7.0,
            radius=18.0,
        )

        draw_rounded_rect(c, x1 + 14, y1 + 14, x1 + 54, y1 + 54, radius=12, fill=p.layer3_icon_bg, outline="")
        c.create_oval(x1 + 26, y1 + 21, x1 + 42, y1 + 37, outline=p.layer3_icon_fg, width=2)
        c.create_line(x1 + 30, y1 + 41, x1 + 38, y1 + 41, fill=p.layer3_icon_fg, width=2)
        c.create_line(x1 + 32, y1 + 45, x1 + 36, y1 + 45, fill=p.layer3_icon_fg, width=2)

        c.create_text(
            x1 + 64,
            y1 + 14,
            text="Layer 3 · 93 通道前景監控",
            fill=p.text_primary,
            font=(UI_FONT, 11, "bold"),
            anchor="nw",
        )
        c.create_text(
            x1 + 64,
            y1 + 36,
            text="89 肌肉 + 4 根骨骼 (保護 FaceEmo)",
            fill=p.text_secondary,
            font=(UI_FONT, 9),
            anchor="nw",
        )

        c.create_window(
            x1 + 14,
            y1 + 64,
            width=max(100, (x2 - x1) - 28),
            height=max(100, (y2 - y1) - 80),
            window=self.col3_inner,
            anchor="nw",
        )

    # --------------------------------------------------------------------------
    # CATEGORY COVER GALLERY & POSE CARDS RENDERERS
    # --------------------------------------------------------------------------

    def _redraw_category_cards(self) -> None:
        c = self.cat_canvas
        c.delete("all")
        w = max(240, c.winfo_width())
        p = self.palette

        self._cat_card_bounds: List[Tuple[float, float, float, float, int]] = []
        if not self.category_infos:
            q_str = self.cat_search_var.get().strip() if hasattr(self, "cat_search_var") else ""
            empty_msg = f"找不到符合「{q_str}」的分類資料夾" if q_str else "尚無分類資料夾 (可點擊「➕ 本地建立」或「📁 選目錄」)"
            c.create_text(
                w * 0.5,
                70,
                text=empty_msg,
                fill=p.text_secondary,
                font=(UI_FONT, 10),
            )
            c.configure(scrollregion=(0, 0, w, 140))
            return

        card_h = 80
        gap_y = 12
        pad_x = 6
        y_cursor = 6

        for idx, cat_info in enumerate(self.category_infos):
            is_selected = (idx == self.selected_category_idx)
            is_hovered = (idx == self.hovered_category_idx)

            offset_px = 5.0 if (is_hovered or is_selected) else 3.0
            x1 = pad_x
            y1 = y_cursor
            x2 = w - pad_x - 8
            y2 = y1 + card_h

            back_hex = "#EC4899" if (is_selected or is_hovered) else ("#334155" if p.is_dark else "#F472B6")
            draw_rounded_rect(
                c,
                x1 + offset_px,
                y1 + offset_px,
                x2 + offset_px,
                y2 + offset_px,
                radius=14.0,
                fill=back_hex,
                outline="",
            )

            fg_fill = p.card_active_bg if is_selected else (p.card_hover_bg if is_hovered else p.card_bg)
            fg_border = "#EC4899" if is_selected else (p.card_hover_border if is_hovered else p.card_border)
            draw_rounded_rect(
                c,
                x1,
                y1,
                x2,
                y2,
                radius=14.0,
                fill=fg_fill,
                outline=fg_border,
                width=2 if is_selected else 1,
            )

            # Pass `card_bg_hex=fg_fill` so even without PIL, PPM corners match the card surface!
            photo = self.cover_engine.get_category_photo(cat_info, is_dark=p.is_dark, card_bg_hex=fg_fill)
            thumb_x = x1 + 10
            thumb_y = y1 + (card_h - self.cover_engine.thumb_height) * 0.5
            if photo is not None:
                c.create_image(thumb_x, thumb_y, image=photo, anchor="nw")

            text_x = thumb_x + self.cover_engine.thumb_width + 10

            if cat_info.has_custom_cover:
                b_txt, b_bg, b_fg, b_bd = "COVER.JPG", "#D1FAE5", "#047857", "#A7F3D0"
            else:
                b_txt = "ALL POSES" if cat_info.is_all_bucket else "FOLDER"
                b_bg = p.layer1_icon_bg
                b_fg = p.layer1_icon_fg
                b_bd = p.layer1_icon_bg

            draw_pill_badge(c, text_x, y1 + 9, b_txt, bg=b_bg, fg=b_fg, border=b_bd, font_size=9, pad_x=6, pad_y=2)

            draw_pill_badge(
                c,
                x2 - 8,
                y1 + 9,
                f"{len(cat_info.entries)} 動作",
                bg="#EC4899" if is_selected else p.card_hover_bg,
                fg="#FFFFFF" if is_selected else p.text_secondary,
                border="#EC4899" if is_selected else p.card_border,
                font_size=9,
                pad_x=6,
                pad_y=2,
                anchor="ne",
            )

            disp_title = cat_info.category_name
            if len(disp_title) > 18:
                disp_title = disp_title[:17] + "…"
            c.create_text(
                text_x,
                y1 + 33,
                text=disp_title,
                fill=p.text_primary,
                font=(UI_FONT, 10, "bold"),
                anchor="nw",
            )

            sub_txt = (
                f"🖼️ {os.path.basename(cat_info.cover_path)}"
                if (cat_info.has_custom_cover and cat_info.cover_path)
                else ("📂 整合檢視全部動作" if cat_info.is_all_bucket else "📁 預設資料夾圖片封面")
            )
            c.create_text(
                text_x,
                y1 + 55,
                text=sub_txt,
                fill=p.text_secondary,
                font=(UI_FONT, 9),
                anchor="nw",
            )

            self._cat_card_bounds.append((x1, y1, x2, y2, idx))
            y_cursor += card_h + gap_y

        c.configure(scrollregion=(0, 0, w, max(y_cursor + 6, c.winfo_height())))

    def _redraw_pose_cards(self) -> None:
        c = self.pose_canvas
        c.delete("all")
        w = max(260, c.winfo_width())
        p = self.palette

        if not self.filtered_entries:
            c.create_text(
                w * 0.5,
                70,
                text="找不到符合條件的 .anim 動作檔案",
                fill=p.text_secondary,
                font=(UI_FONT, 10),
            )
            c.configure(scrollregion=(0, 0, w, 140))
            self._pose_card_bounds = []
            return

        card_h = 52
        gap_y = 9
        pad_x = 6
        y_cursor = 6
        self._pose_card_bounds: List[Tuple[float, float, float, float, int]] = []

        for idx, entry in enumerate(self.filtered_entries):
            is_active = (self.selected_pose_filepath == entry.filepath)
            is_hovered = (self.hovered_pose_idx == idx)

            offset_px = 4.5 if (is_active or is_hovered) else 2.5
            x1 = pad_x
            y1 = y_cursor
            x2 = w - pad_x - 8
            y2 = y1 + card_h

            back_col = "#F59E0B" if (is_active or is_hovered) else ("#334155" if p.is_dark else "#FCD34D")
            draw_rounded_rect(
                c,
                x1 + offset_px,
                y1 + offset_px,
                x2 + offset_px,
                y2 + offset_px,
                radius=12.0,
                fill=back_col,
                outline="",
            )

            fg_fill = p.card_active_bg if is_active else (p.card_hover_bg if is_hovered else p.card_bg)
            fg_border = "#F59E0B" if is_active else (p.card_hover_border if is_hovered else p.card_border)
            draw_rounded_rect(
                c,
                x1,
                y1,
                x2,
                y2,
                radius=12.0,
                fill=fg_fill,
                outline=fg_border,
                width=2 if is_active else 1,
            )

            draw_pill_badge(
                c,
                x1 + 10,
                y1 + 13,
                f"#{idx + 1:02d}",
                bg="#F59E0B" if is_active else p.layer2_icon_bg,
                fg="#FFFFFF" if is_active else p.layer2_icon_fg,
                border="#F59E0B" if is_active else p.layer2_icon_bg,
                font_size=9,
                pad_x=7,
                pad_y=3,
            )

            disp_name = entry.display_name
            if len(disp_name) > 24:
                disp_name = disp_name[:23] + "…"
            c.create_text(
                x1 + 56,
                y1 + 8,
                text=disp_name,
                fill=p.text_primary,
                font=(UI_FONT, 10, "bold"),
                anchor="nw",
            )
            c.create_text(
                x1 + 56,
                y1 + 29,
                text=f"📁 {entry.category}",
                fill=p.text_secondary,
                font=(UI_FONT, 9),
                anchor="nw",
            )

            if is_active:
                draw_pill_badge(
                    c, x2 - 8, y1 + 14, "串流中", bg="#D1FAE5", fg="#047857", border="#A7F3D0",
                    font_size=9, pad_x=7, pad_y=2, anchor="ne"
                )
            elif is_hovered:
                draw_pill_badge(
                    c, x2 - 8, y1 + 14, "套用 →", bg=p.layer2_icon_bg, fg=p.layer2_icon_fg, border=p.layer2_icon_bg,
                    font_size=9, pad_x=7, pad_y=2, anchor="ne"
                )

            self._pose_card_bounds.append((x1, y1, x2, y2, idx))
            y_cursor += card_h + gap_y

        c.configure(scrollregion=(0, 0, w, max(y_cursor + 6, c.winfo_height())))

    # --------------------------------------------------------------------------
    # SECTION 4 RENDERER: FLOATING UI ELEMENTS DARK SLATE CONSOLE
    # Fixes:
    #   1. Clipped RGBA console background (no glow ovals spilling into corners)
    #   2. Native `UI_FONT` for Traditional Chinese labels (no squishing)
    #   3. Non-overlapping `CH90..CH93` angles vs right-side `Menu Height` card!
    # --------------------------------------------------------------------------

    def _redraw_floating_console(self) -> None:
        c = self.floating_canvas
        c.delete("all")
        w = max(840, c.winfo_width())
        h = max(172, c.winfo_height())
        p = self.palette

        # 1. Clipped RGBA Dark Slate Rounded-3XL Background (glow orbs are clipped inside the mask!)
        console_photo = self.cover_engine.get_floating_console_photo(
            w - 8, h - 8, p.floating_bg_start, p.floating_bg_end, radius=24
        )
        if console_photo:
            c.create_image(4, 4, image=console_photo, anchor="nw")
        else:
            draw_rounded_rect(c, 4, 4, w - 4, h - 4, radius=24, fill="#162033", outline="#1E293B")

        # Left Column inside Floating Elements
        c.create_text(
            26,
            15,
            text="Floating Elements · 角色高度微調與時間軸控制台",
            fill="#FFFFFF",
            font=(UI_FONT, 12, "bold"),
            anchor="nw",
        )

        left_w = max(420, int(w * 0.52))
        c.create_window(
            26,
            45,
            width=left_w,
            height=68,
            window=self.floating_sliders_frame,
            anchor="nw",
        )

        self._floating_btn_bounds: Dict[str, Tuple[float, float, float, float]] = {}
        play_btns = [
            ("play", "▶ 播放 (Play)", "#FFFFFF", "#0F172A", 26, 158),
            ("pause", "⏸ 暫停 (Pause)", "#334155", "#FFFFFF", 166, 286),
            ("stop", "⏹ 重置 0.0s", "#334155", "#FFFFFF", 294, 404),
        ]
        for key, label, bg_col, fg_col, bx1, bx2 in play_btns:
            by1, by2 = 124, 154
            draw_rounded_rect(c, bx1, by1, bx2, by2, radius=10, fill=bg_col, outline="")
            c.create_text((bx1 + bx2) * 0.5, (by1 + by2) * 0.5, text=label, fill=fg_col, font=(UI_FONT, 9, "bold"))
            self._floating_btn_bounds[key] = (bx1, by1, bx2, by2)

        # Right Column inside Floating Elements:
        # Frosted Glass Card (`gx1..gx2`) split into:
        #   - Left sub-zone: `CH90..CH93` progress bars + right-aligned angle/meter readouts
        #   - Right sub-zone: Dedicated `Menu Height` floating badge (ZERO overlap with CH92/CH93!)
        gx1 = left_w + 44
        gy1 = 16
        gx2 = w - 24
        gy2 = h - 18

        draw_rounded_rect(c, gx1, gy1, gx2, gy2, radius=16, fill="#1E293B", outline="#334155", width=1)

        # Traffic light dots
        c.create_oval(gx1 + 14, gy1 + 12, gx1 + 24, gy1 + 22, fill="#F87171", outline="")
        c.create_oval(gx1 + 30, gy1 + 12, gx1 + 40, gy1 + 22, fill="#FACC15", outline="")
        c.create_oval(gx1 + 46, gy1 + 12, gx1 + 56, gy1 + 22, fill="#4ADE80", outline="")

        c.create_text(
            gx1 + 66,
            gy1 + 9,
            text="LAYER 0 · 趴姿/臥姿傾角與高度即時進度條",
            fill="#CBD5E1",
            font=(UI_FONT, 9, "bold"),
            anchor="nw",
        )

        layout = compute_floating_glass_bar_layout(gx1, gy1, gx2, gy2)
        bx_start = float(layout["bar_x1"])
        bx_end = float(layout["bar_x2"])
        val_right_x = float(layout["value_right_x"])
        row_ys = layout["row_ys"]
        f_bx1, f_by1, f_bx2, f_by2 = layout["badge_bounds"]

        bx_mid = (bx_start + bx_end) * 0.5
        bx_half = (bx_end - bx_start) * 0.5

        v_pitch = self.engine.current_values.get(CHANNEL_ROOT_PITCH, 0.0)
        v_roll = self.engine.current_values.get(CHANNEL_ROOT_ROLL, 0.0)
        v_yaw = self.engine.current_values.get(CHANNEL_ROOT_YAW, 0.0)
        v_height = self.engine.current_values.get(CHANNEL_ROOT_HEIGHT, 0.0)

        bars = [
            ("CH90 俯仰", v_pitch, f"{v_pitch * 180.0:+.0f}°", "#60A5FA"),
            ("CH91 側傾", v_roll, f"{v_roll * 180.0:+.0f}°", "#818CF8"),
            ("CH92 朝向", v_yaw, f"{v_yaw * 180.0:+.0f}°", "#A78BFA"),
            ("CH93 高度", v_height, f"{v_height * MAX_HEIGHT_OFFSET_METERS:+.2f}m", "#34D399"),
        ]

        for idx, (b_label, val, unit_txt, bar_col) in enumerate(bars):
            by = float(row_ys[idx])
            c.create_text(gx1 + 14, by, text=b_label, fill="#E2E8F0", font=(UI_FONT, 9, "bold"), anchor="nw")
            draw_rounded_rect(c, bx_start, by + 4, bx_end, by + 12, radius=4, fill="#334155", outline="")
            c.create_line(bx_mid, by + 2, bx_mid, by + 14, fill="#64748B", width=1)

            clamped = max(-1.0, min(1.0, val))
            if abs(clamped) > 0.005:
                fx = bx_mid + clamped * bx_half
                c.create_rectangle(min(bx_mid, fx), by + 4, max(bx_mid, fx), by + 12, fill=bar_col, outline="")

            # Right-aligned at `val_right_x` (`f_bx1 - 14`), strictly to the left of the Menu Height badge!
            c.create_text(
                val_right_x,
                by,
                text=unit_txt,
                fill="#F8FAFC",
                font=(UI_FONT, 9, "bold"),
                anchor="ne",
            )

        # Dedicated Right-Hand Floating Badge (`Menu Height`) — never covers CH92 or CH93!
        draw_rounded_rect(c, f_bx1, f_by1, f_bx2, f_by2, radius=14, fill="#6366F1", outline="#818CF8", width=1)

        menu_offset_m = (self.height_radial_var.get() - 0.5) * 2.0 * MAX_HEIGHT_OFFSET_METERS
        c.create_text(
            (f_bx1 + f_bx2) * 0.5,
            f_by1 + 10,
            text=f"{menu_offset_m:+.2f}m",
            fill="#FFFFFF",
            font=(UI_FONT, 11, "bold"),
            anchor="n",
        )
        c.create_text(
            (f_bx1 + f_bx2) * 0.5,
            f_by1 + 32,
            text="Menu Height",
            fill="#E0E7FF",
            font=(UI_FONT, 8, "bold"),
            anchor="n",
        )

    def _on_floating_canvas_click(self, event) -> None:
        for key, (x1, y1, x2, y2) in getattr(self, "_floating_btn_bounds", {}).items():
            if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                if key == "play":
                    self._play()
                elif key == "pause":
                    self._pause()
                elif key == "stop":
                    self._stop()
                break

    # --------------------------------------------------------------------------
    # INTERACTION HANDLERS
    # --------------------------------------------------------------------------

    def _on_cat_canvas_motion(self, event) -> None:
        cx = self.cat_canvas.canvasx(event.x)
        cy = self.cat_canvas.canvasy(event.y)
        hovered = None
        for x1, y1, x2, y2, idx in getattr(self, "_cat_card_bounds", []):
            if x1 <= cx <= x2 and y1 <= cy <= y2:
                hovered = idx
                break
        if hovered != self.hovered_category_idx:
            self.hovered_category_idx = hovered
            self.cat_canvas.configure(cursor="hand2" if hovered is not None else "")
            self._redraw_category_cards()

    def _on_cat_canvas_leave(self, _event) -> None:
        if self.hovered_category_idx is not None:
            self.hovered_category_idx = None
            self.cat_canvas.configure(cursor="")
            self._redraw_category_cards()

    def _on_cat_canvas_click(self, event) -> None:
        cx = self.cat_canvas.canvasx(event.x)
        cy = self.cat_canvas.canvasy(event.y)
        for x1, y1, x2, y2, idx in getattr(self, "_cat_card_bounds", []):
            if x1 <= cx <= x2 and y1 <= cy <= y2:
                self._select_category_by_index(idx)
                break

    def _select_category_by_index(self, idx: int) -> None:
        if not self.category_infos:
            self.current_category_entries = []
            self._redraw_category_cards()
            self._filter_anim_list()
            return
        idx = max(0, min(len(self.category_infos) - 1, idx))
        self.selected_category_idx = idx
        self.selected_category_name = self.category_infos[idx].category_name
        self.current_category_entries = list(self.category_infos[idx].entries)
        self._redraw_category_cards()
        self._filter_anim_list()

    def _on_pose_canvas_motion(self, event) -> None:
        cx = self.pose_canvas.canvasx(event.x)
        cy = self.pose_canvas.canvasy(event.y)
        hovered = None
        for x1, y1, x2, y2, idx in getattr(self, "_pose_card_bounds", []):
            if x1 <= cx <= x2 and y1 <= cy <= y2:
                hovered = idx
                break
        if hovered != self.hovered_pose_idx:
            self.hovered_pose_idx = hovered
            self.pose_canvas.configure(cursor="hand2" if hovered is not None else "")
            self._redraw_pose_cards()

    def _on_pose_canvas_leave(self, _event) -> None:
        if self.hovered_pose_idx is not None:
            self.hovered_pose_idx = None
            self.pose_canvas.configure(cursor="")
            self._redraw_pose_cards()

    def _on_pose_canvas_click(self, event) -> None:
        cx = self.pose_canvas.canvasx(event.x)
        cy = self.pose_canvas.canvasy(event.y)
        for x1, y1, x2, y2, idx in getattr(self, "_pose_card_bounds", []):
            if x1 <= cx <= x2 and y1 <= cy <= y2:
                if 0 <= idx < len(self.filtered_entries):
                    entry = self.filtered_entries[idx]
                    self.selected_pose_filepath = entry.filepath
                    self._load_anim_from_path(entry.filepath, auto_trigger=self.auto_apply_var.get())
                    self._redraw_pose_cards()
                break

    def _set_selected_category_cover(self) -> None:
        if not self.category_infos:
            return
        cat_info = self.category_infos[self.selected_category_idx]
        target_dir = cat_info.folder_path
        os.makedirs(target_dir, exist_ok=True)

        src_img = filedialog.askopenfilename(
            title=f"為分類「{cat_info.category_name}」選擇封面圖片 (將自動儲存為 cover.jpg)",
            initialdir=target_dir,
            filetypes=[("Image Files", "*.jpg *.jpeg *.png *.webp *.bmp"), ("All Files", "*.*")],
        )
        if not src_img:
            return

        dst_cover = os.path.join(target_dir, "cover.jpg")
        try:
            if HAS_PIL:
                with Image.open(src_img) as im:
                    im.convert("RGB").save(dst_cover, format="JPEG", quality=92)
            else:
                shutil.copy2(src_img, dst_cover)
            self.cover_engine.clear_cache()
            self._rescan_avaterpose_folder(keep_selection=True)
        except Exception as exc:
            messagebox.showerror("設定封面失敗", f"無法儲存 cover.jpg:\n{exc}")

    # --------------------------------------------------------------------------
    # ENGINE & UI STATE SYNCHRONIZATION
    # --------------------------------------------------------------------------

    def _on_height_slider_change(self, val_str: str) -> None:
        r = float(val_str)
        offset_m = (r - 0.5) * 2.0 * MAX_HEIGHT_OFFSET_METERS
        self.height_label_var.set(f"{int(round(r * 100))}% ({offset_m:+.2f}m)")
        self.engine.set_menu_height_radial(r)
        self._redraw_floating_console()

    def _reset_height(self) -> None:
        self.height_radial_var.set(0.5)
        self.height_label_var.set("50% (+0.00m)")
        self.engine.set_menu_height_radial(0.5)
        self._redraw_floating_console()

    def _on_rest_fallback_toggle(self) -> None:
        self.engine.use_natural_rest_fallback = bool(self.rest_fallback_var.get())
        self.engine.evaluate_frame(self.engine.current_time)
        self.engine.force_resend_all()
        self._refresh_curve_list()

    def _rescan_avaterpose_folder(
        self,
        keep_selection: bool = False,
        custom_dir: Optional[str] = None,
        force_refresh_cache: bool = False,
    ) -> None:
        prev_cat_name = self.selected_category_name if keep_selection else None
        self.avaterpose_root = get_avaterpose_root_dir(custom_dir=custom_dir)
        self.all_category_infos = scan_avaterpose_categories_with_covers(
            self.avaterpose_root, use_cache=not force_refresh_cache
        )
        self.categories_map = {
            c.category_name: c.entries for c in self.all_category_infos if not c.is_all_bucket
        }
        all_entries = self.all_category_infos[0].entries if self.all_category_infos else []
        GLOBAL_CACHE_MANAGER.start_background_warmup(
            self.avaterpose_root,
            all_entries,
            on_complete=lambda: self.root.after(0, self._redraw_feature_col_2) if hasattr(self, "root") else None,
        )
        self._redraw_feature_col_1_if_ready()
        if hasattr(self, "col2_canvas"):
            self._redraw_feature_col_2()
        self._filter_category_list(preferred_cat_name=prev_cat_name)

    def _rebuild_cache_ui(self) -> None:
        """Clears and rebuilds all `.minito_cache` files (`.mcache`, `dir_index_v1.json`, and `thumbs/*.png`)."""
        t0 = time.perf_counter()
        cache_dir = GLOBAL_CACHE_MANAGER.clear_all_caches(self.avaterpose_root)
        self.cover_engine.clear_cache()
        self._rescan_avaterpose_folder(keep_selection=True, force_refresh_cache=True)
        all_entries = self.all_category_infos[0].entries if self.all_category_infos else []
        count = GLOBAL_CACHE_MANAGER.warm_all_synchronously(self.avaterpose_root, all_entries)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self._redraw_feature_col_2()
        messagebox.showinfo(
            "快取重建完成",
            f"已自動建立並更新所有快取檔案（耗時 {elapsed_ms:.1f} ms）：\n\n"
            f"📂 快取目錄：{cache_dir}\n"
            f"⚡ 預解析動作快取：{count} 個 .anim (.mcache)\n"
            f"🗂️ 分類索引快取：dir_index_v1.json\n"
            f"🖼️ 封面縮圖快取：thumbs/*.png",
        )

    def _redraw_feature_col_1_if_ready(self) -> None:
        if hasattr(self, "col1_canvas"):
            self._redraw_feature_col_1()

    def _filter_category_list(self, preferred_cat_name: Optional[str] = None) -> None:
        target_name = preferred_cat_name if preferred_cat_name is not None else self.selected_category_name
        query = self.cat_search_var.get() if hasattr(self, "cat_search_var") else ""
        self.category_infos = filter_categories_by_query(self.all_category_infos, query)
        self.hovered_category_idx = None

        if self.category_infos:
            chosen_idx = 0
            if target_name:
                for i, cat in enumerate(self.category_infos):
                    if cat.category_name == target_name:
                        chosen_idx = i
                        break
            self._select_category_by_index(chosen_idx)
        else:
            self.current_category_entries = []
            self._redraw_category_cards()
            self._filter_anim_list()

    def _choose_custom_avaterpose_folder(self) -> None:
        """
        Allows the user to freely select any directory on their computer as the `AvaterPose` root
        (or a parent folder containing `AvaterPose`), saves it to `minito_oscpose_config.json`,
        and immediately rescans!
        """
        initial_dir = self.avaterpose_root if os.path.isdir(self.avaterpose_root) else get_application_base_dir()
        picked = filedialog.askdirectory(
            title="選擇動作庫資料夾 (可選擇現有 AvaterPose 資料夾或任意自訂動作目錄)",
            initialdir=initial_dir,
        )
        if not picked:
            return

        picked_abs = os.path.abspath(picked)
        sub_avaterpose = os.path.join(picked_abs, "AvaterPose")
        if os.path.basename(picked_abs).lower() not in ("avaterpose", "avatarpose") and os.path.isdir(sub_avaterpose):
            picked_abs = sub_avaterpose

        resolved = set_custom_avaterpose_root_dir(picked_abs, create_if_missing=True, populate_if_empty=False)
        self.cover_engine.clear_cache()
        self._rescan_avaterpose_folder(keep_selection=False, custom_dir=resolved)

    def _create_local_avaterpose_folder_ui(self) -> None:
        """
        One-click creates `<exe或腳本所在本地目錄>/AvaterPose` (and populates sample categories if empty),
        switches the active pose library to that local directory, saves config, and rescans!
        """
        try:
            local_dir = create_local_avaterpose_dir(populate_samples=True)
            self.cover_engine.clear_cache()
            self._rescan_avaterpose_folder(keep_selection=False, custom_dir=local_dir)
            messagebox.showinfo(
                "本地 AvaterPose 資料夾已就緒",
                f"已在程式所在本地目錄建立並切換至 AvaterPose 資料夾：\n\n{local_dir}\n\n"
                "您可將子資料夾與 .anim 動作放入此目錄（並可在各分類資料夾放入 cover.jpg 作為封面）。",
            )
        except Exception as exc:
            messagebox.showerror("建立本地資料夾失敗", f"無法在本地目錄建立 AvaterPose：\n{exc}")

    def _filter_anim_list(self) -> None:
        keyword = self.search_var.get().strip().lower()
        self.filtered_entries = []

        for entry in self.current_category_entries:
            if not keyword or keyword in entry.display_name.lower() or keyword in entry.category.lower():
                self.filtered_entries.append(entry)

        self.hovered_pose_idx = None
        self._redraw_pose_cards()

    def _open_avaterpose_folder(self) -> None:
        os.makedirs(self.avaterpose_root, exist_ok=True)
        try:
            if sys.platform.startswith("win"):
                os.startfile(self.avaterpose_root)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", self.avaterpose_root])
            else:
                subprocess.Popen(["xdg-open", self.avaterpose_root])
        except Exception as exc:
            messagebox.showinfo("AvaterPose 目錄路徑", f"請手動開啟目錄:\n{self.avaterpose_root}\n({exc})")

    def _load_anim_from_path(self, path: str, auto_trigger: bool = False) -> None:
        try:
            parsed = parse_unity_anim_file(path)
            if not parsed.curves:
                messagebox.showwarning(
                    "未偵測到可用骨骼曲線",
                    f"檔案: {os.path.basename(path)}\n\n"
                    "未找到可映射的 Humanoid 肌肉、Baked MuscleClip 或骨骼旋轉曲線。\n"
                    "若此動作包為二進位或內嵌於 FBX，可在 Unity 使用 Tools -> Minito_OSCPOSE 匯出工具轉換至 AvaterPose。",
                )
                return

            self.engine.is_playing = False
            self.engine.load_animation(parsed, force_resync=True)
            self.timeline_scale.configure(to=max(0.0167, parsed.duration))
            self.timeline_var.set(0.0)
            self.file_label_var.set(
                f"{parsed.name} · {len(parsed.curves)}/93 通道 · {parsed.duration:.2f}s · {parsed.source_format}"
            )
            self._refresh_curve_list()

            if auto_trigger:
                if self.freeze_var.get():
                    self.freeze_var.set(False)
                    self.engine.set_pose_frozen(False)
                if not self.enable_var.get():
                    self.enable_var.set(True)
                    self.engine.set_pose_enabled(True)
                else:
                    self.engine.force_resend_all()
                if parsed.duration > 0.05:
                    self.engine.is_playing = True

            self._redraw_hero_section()
            self._redraw_floating_console()
        except Exception as exc:
            messagebox.showerror("讀取失敗", f"無法解析動作檔案:\n{exc}")

    def _apply_connection(self) -> None:
        self.osc_client.set_target(self.ip_var.get().strip(), int(self.port_var.get()))

    def _on_mode_change(self) -> None:
        self.engine.use_tdm_sync = bool(self.tdm_var.get())
        self.engine.tdm_buses = int(self.bus_var.get())

    def _on_toggle_enable(self) -> None:
        self.engine.set_pose_enabled(bool(self.enable_var.get()))
        self._redraw_hero_section()

    def _on_toggle_freeze(self) -> None:
        self.engine.set_pose_frozen(bool(self.freeze_var.get()))
        self._redraw_hero_section()

    def _play(self) -> None:
        if not self.enable_var.get():
            self.enable_var.set(True)
            self.engine.set_pose_enabled(True)
            self._redraw_hero_section()
        self.engine.is_playing = True

    def _pause(self) -> None:
        self.engine.is_playing = False

    def _stop(self) -> None:
        self.engine.is_playing = False
        self.engine.current_time = 0.0
        self.engine.evaluate_frame(0.0)
        self.engine.transmit_current_state()
        self._redraw_floating_console()

    def _on_scrub(self, val_str: str) -> None:
        t = float(val_str)
        self.engine.current_time = t
        self.engine.evaluate_frame(t)
        if not self.engine.is_playing:
            self.engine.transmit_current_state()
        self._redraw_floating_console()

    def _load_demo_anim(self) -> None:
        self.engine.is_playing = False
        demo = create_builtin_demo_animation()
        self.selected_pose_filepath = None
        self.engine.load_animation(demo, force_resync=True)
        self.timeline_scale.configure(to=demo.duration)
        self.file_label_var.set(f"{demo.name} · {len(demo.curves)}/93 通道 · {demo.source_format}")
        self._refresh_curve_list()
        self._redraw_pose_cards()
        self._redraw_hero_section()
        self._redraw_floating_console()

    def _browse_anim_file(self) -> None:
        path = filedialog.askopenfilename(
            title="選擇 Unity .anim 動作檔案",
            initialdir=self.avaterpose_root,
            filetypes=[("Unity Animation / JSON", "*.anim *.json"), ("All Files", "*.*")],
        )
        if path:
            self.selected_pose_filepath = path
            self._load_anim_from_path(path, auto_trigger=self.auto_apply_var.get())
            self._redraw_pose_cards()

    def _set_muscle_group_filter(self, group_key: str) -> None:
        self.selected_muscle_group = group_key
        p = self.palette
        for k, btn in self.group_buttons.items():
            is_sel = (k == group_key)
            btn.configure(
                bg="#10B981" if is_sel else p.card_hover_bg,
                fg="#FFFFFF" if is_sel else p.text_primary,
                activebackground="#059669" if is_sel else p.card_border,
            )
        self._populate_tree_rows()
        self._refresh_curve_list()

    def _muscle_matches_filter(self, m: MuscleDef) -> bool:
        if self.selected_muscle_group == "ALL":
            return True
        if self.selected_muscle_group == "Fingers":
            return m.group in ("Left Hand", "Right Hand")
        return m.group == self.selected_muscle_group

    def _populate_tree_rows(self) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)
        for m in MUSCLE_TABLE:
            if self._muscle_matches_filter(m):
                self.tree.insert(
                    "",
                    "end",
                    iid=str(m.channel_id),
                    values=(m.channel_id, m.group, m.human_name, "-", "0.000"),
                )

    def _refresh_curve_list(self) -> None:
        if not self.engine.anim:
            return
        active_set = set(self.engine.anim.curves.keys())
        existing_items = set(self.tree.get_children())
        for m in MUSCLE_TABLE:
            iid = str(m.channel_id)
            if iid not in existing_items:
                continue
            has_c = "● 曲線" if m.channel_id in active_set else "站姿基底"
            val = self.engine.current_values.get(m.channel_id, 0.0)
            self.tree.item(
                iid,
                values=(m.channel_id, m.group, m.human_name, has_c, f"{val:+.3f}"),
            )

    def _schedule_ui_refresh(self) -> None:
        self._poll_os_dark_mode_if_auto()

        if self.engine.anim:
            dur = self.engine.anim.duration
            cur = self.engine.current_time
            self.time_label_var.set(f"{cur:.2f}s / {dur:.2f}s")
            if self.engine.is_playing:
                self.timeline_var.set(cur)

            active_set = set(self.engine.anim.curves.keys())
            existing_items = set(self.tree.get_children())
            for ch_id in active_set:
                iid = str(ch_id)
                if iid in existing_items:
                    m = MUSCLE_TABLE[ch_id - 1]
                    val = self.engine.current_values.get(ch_id, 0.0)
                    self.tree.item(
                        iid,
                        values=(ch_id, m.group, m.human_name, "● 曲線", f"{val:+.3f}"),
                    )
            self._redraw_floating_console()
        self.root.after(60, self._schedule_ui_refresh)


def main() -> None:
    if not HAS_TK:
        print("Tkinter is not available in this environment. Running headless self-test...")
        root_dir = get_avaterpose_root_dir()
        cat_infos = scan_avaterpose_categories_with_covers(root_dir)
        is_dark = detect_system_dark_mode()
        print(f"Scanned AvaterPose directory: {root_dir} -> {len(cat_infos)} category cards ready. OS Dark Mode: {is_dark}")
        return

    root = tk.Tk()
    app = MinitoOSCPoseApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
