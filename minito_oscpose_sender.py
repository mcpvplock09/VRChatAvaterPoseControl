#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Minito_OSCPOSE - Standalone Unity .anim to VRChat OSC Pose Streamer (PyQt Flat Edition)
=======================================================================================
UI Key Highlights:
  1. Pure Flat Design:
     - Zero 3D bevels, zero sunken/raised frames, zero overlapping canvas text.
  2. Strict Non-Overlapping Layout:
     - Built on PyQt (`PyQt6` / `PyQt5` / `PySide6`) `QVBoxLayout`, `QHBoxLayout`, `QGridLayout`,
       and `QSplitter` with explicit padding, minimum heights, and elided labels so text NEVER overlaps.
  3. Dual-Tone Flat Color Palette:
     - Base Monochrome: Pure White (`#FFFFFF` / `#F4F6FA`) in Light Mode or Obsidian Black (`#0B0D13` / `#12151E`) in Dark Mode.
     - Dual Signature Accents: Mint Green (`#00E5A3` / `#00C48C`) & Rose Pink (`#FF4D8D` / `#F43F7A`).
  4. External Language Packs (`lang/zh_TW.json`, `lang/en_US.json`):
     - Zero hardcoded CJK characters in source code; supports live in-app language switching.
"""

import base64
import hashlib
import io
import json
import zlib
import math
import os
import re
import ctypes
import shutil
import socket
import sqlite3
import struct
import subprocess
import sys
import threading
import time

try:
    from tqdm import tqdm as _tqdm_cls
    HAS_TQDM = True
except ImportError:
    _tqdm_cls = None
    HAS_TQDM = False
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

# Universal PyQt Bridge (Supports PyQt6, PyQt5, and PySide6 seamlessly)
QT_BINDING: Optional[str] = None
HAS_QT: bool = False
try:
    from PyQt6 import QtCore, QtGui, QtWidgets
    QT_BINDING = "PyQt6"
    HAS_QT = True
except ImportError:
    try:
        from PyQt5 import QtCore, QtGui, QtWidgets
        QT_BINDING = "PyQt5"
        HAS_QT = True
    except ImportError:
        try:
            from PySide6 import QtCore, QtGui, QtWidgets
            QT_BINDING = "PySide6"
            HAS_QT = True
        except ImportError:
            QtCore = None  # type: ignore
            QtGui = None  # type: ignore
            QtWidgets = None  # type: ignore
            HAS_QT = False

HAS_TK = False  # Legacy Tkinter UI has been completely replaced by PyQt

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageOps
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

try:
    import minito_pose_thumbnailer as pose_thumb
    HAS_POSE_THUMBNAILER = True
except ImportError:
    pose_thumb = None  # type: ignore
    HAS_POSE_THUMBNAILER = False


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
        (-1, "Root Pitch (Forward/Backward Tilt)", ("RootPitch", "Minito.RootPitch"), "Root & Height", 0.0),
        (-2, "Root Roll (Side Tilt)", ("RootRoll", "Minito.RootRoll"), "Root & Height", 0.0),
        (-3, "Root Yaw (Horizontal Heading)", ("RootYaw", "Minito.RootYaw"), "Root & Height", 0.0),
        (-4, "Root Height Offset (Vertical Shift)", ("RootHeight", "Minito.RootHeight"), "Root & Height", 0.0),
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

    sin_p = max(-1.0, min(1.0, 2.0 * (w * x - y * z)))

    if abs(sin_p) < 0.9999:
        pitch_deg = math.degrees(math.asin(sin_p))
        yaw_deg = math.degrees(math.atan2(2.0 * (x * z + w * y), 1.0 - 2.0 * (x * x + y * y)))
        roll_deg = math.degrees(math.atan2(2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z)))
        # Canonicalize to the anatomical branch where |roll_deg| <= 90 deg and pitch_deg spans [-180, +180]
        # so prone/supine poses past +-90 deg never flip roll and yaw by +-180 deg!
        if abs(roll_deg) > 90.0 and (abs(yaw_deg) > 120.0 or abs(pitch_deg) > 35.0):
            pitch_deg = (180.0 - pitch_deg) if pitch_deg >= 0.0 else (-180.0 - pitch_deg)
            yaw_deg = ((yaw_deg + 360.0) % 360.0) - 180.0
            roll_deg = ((roll_deg + 360.0) % 360.0) - 180.0
    else:
        pitch_deg = math.copysign(90.0, sin_p)
        roll_deg = 0.0
        yaw_deg = math.degrees(math.atan2(2.0 * (w * y - x * z), 1.0 - 2.0 * (y * y + z * z)))

    return (pitch_deg, yaw_deg, roll_deg)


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

    if any(k in raw_root_curves and raw_root_curves[k] for k in ("RootQ.x", "RootQ.y", "RootQ.z", "RootQ.w")):
        zero_kf = [Keyframe(time=0.0, value=0.0)]
        one_kf = [Keyframe(time=0.0, value=1.0)]
        cx = AnimCurve(channel_id=0, attribute="RootQ.x", keyframes=raw_root_curves.get("RootQ.x") or zero_kf)
        cy = AnimCurve(channel_id=0, attribute="RootQ.y", keyframes=raw_root_curves.get("RootQ.y") or zero_kf)
        cz = AnimCurve(channel_id=0, attribute="RootQ.z", keyframes=raw_root_curves.get("RootQ.z") or zero_kf)
        has_explicit_w = bool(raw_root_curves.get("RootQ.w"))
        cw = AnimCurve(channel_id=0, attribute="RootQ.w", keyframes=raw_root_curves.get("RootQ.w") or one_kf)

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
            qw = cw.evaluate(t_val) if has_explicit_w else math.sqrt(max(0.0, 1.0 - (qx * qx + qy * qy + qz * qz)))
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
    (re.compile(r"^(j_bip_c_)?upper_?chest$"), {"x": (6, -20.0), "z": (7, -20.0), "y": (8, 20.0)}),
    (re.compile(r"^(j_bip_c_)?chest$|^spine2$|^spine_02$"), {"x": (3, -40.0), "z": (4, -40.0), "y": (5, 40.0)}),
    (re.compile(r"^(j_bip_c_)?spine$|^spine1$|^spine_01$"), {"x": (0, -40.0), "z": (1, -40.0), "y": (2, 40.0)}),
    (re.compile(r"^(j_bip_c_)?neck$"), {"x": (9, -35.0), "z": (10, -35.0), "y": (11, 35.0)}),
    (re.compile(r"^(j_bip_c_)?head$"), {"x": (12, -40.0), "z": (13, -40.0), "y": (14, 45.0)}),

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

        is_generic_euler = False
        if ch_id is None and not root_canonical and ("Euler" in raw_attr or "localEuler" in raw_attr) and raw_path:
            axis = raw_attr.split(".")[-1].lower()
            axis_map = _resolve_generic_bone_path(raw_path)
            if axis in axis_map:
                ch_id, scale_div = axis_map[axis]
                is_generic_euler = True

        if ch_id is None and not root_canonical:
            continue

        rest_offset = (
            MUSCLE_TABLE[ch_id - 1].rest_value
            if (is_generic_euler and ch_id is not None and 1 <= ch_id <= len(MUSCLE_TABLE))
            else 0.0
        )

        kfs: List[Keyframe] = []
        for km in kf_multiline_re.finditer(entry):
            t_val = _parse_float(km.group(1), 0.0)
            v_val = _parse_float(km.group(2), 0.0)
            if scale_div != 1.0:
                v_val = max(-1.0, min(1.0, rest_offset + (_wrap_deg(v_val) / scale_div)))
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
                    v_val = max(-1.0, min(1.0, rest_offset + (_wrap_deg(v_val) / scale_div)))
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

    # Detect whether this baked clip uses Unity's full 130-attribute HumanPose binding table
    # (0..6 = RootT/Q, 7..34 = 4 IK Goals LeftFoot/RightFoot/LeftHand/RightHand T+Q, 35..129 = 95 Muscles)
    # vs compact 102-attribute binding table (0..6 = RootT/Q, 7..101 = 95 Muscles).
    anim_attr_ids = [
        attr_id for (type_id, custom_type, attr_id, is_pptr) in raw_bindings
        if type_id == 95 and custom_type == 8 and is_pptr == 0 and attr_id >= 7
    ]
    min_muscle_attr = min(anim_attr_ids) if anim_attr_ids else 35
    max_muscle_attr = max(anim_attr_ids) if anim_attr_ids else 129
    has_ik_goal_block = set(range(7, 35)).issubset(set(anim_attr_ids))
    # In real Unity AnimationClips (typeID 95, customType 8), Humanoid muscles ALWAYS start at attribute 35 (35..129).
    # Only synthetic compact test clips (with <28 bindings starting at 7 and no full 7..34 IK block and max<=101) use base 7.
    is_legacy_compact_table = (
        min_muscle_attr < 35
        and max_muscle_attr <= 101
        and len(anim_attr_ids) < 28
        and not has_ik_goal_block
    )
    use_130_ik_table = not is_legacy_compact_table
    muscle_attr_base = 35 if use_130_ik_table else 7
    muscle_attr_max = 129 if use_130_ik_table else 101

    for type_id, custom_type, attr_id, is_pptr in raw_bindings:
        if is_pptr != 0:
            continue
        if type_id == 4:
            num_floats = 4 if attr_id == 2 else 3
            binding_targets.extend([None] * num_floats)
        elif type_id == 95 and custom_type == 8:
            if attr_id in root_attr_map:
                binding_targets.append(root_attr_map[attr_id])
            elif muscle_attr_base <= attr_id <= muscle_attr_max:
                u_idx = attr_id - muscle_attr_base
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
        if total_curves >= 130:
            binding_targets = root_slots + ([None] * 28) + [UNITY_IDX_TO_CHANNEL.get(i) for i in range(95)] + [None] * max(0, total_curves - 130)
        elif total_curves >= 102:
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
                is_preroll_sentinel = (frame_time < -1000.0)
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
                            kf_list = curves_out[target].keyframes
                            new_kf = Keyframe(time=t_clamped, value=val, in_slope=0.0, out_slope=0.0)
                            if not is_preroll_sentinel and t_clamped == 0.0 and len(kf_list) == 1 and kf_list[0].time == 0.0:
                                kf_list[0] = new_kf
                            else:
                                kf_list.append(new_kf)
                            if t_clamped > max_time:
                                max_time = t_clamped
                        elif isinstance(target, str) and not math.isnan(val) and abs(val) <= 10.0:
                            r_list = raw_root_curves.setdefault(target, [])
                            new_rkf = Keyframe(time=t_clamped, value=val, in_slope=0.0, out_slope=0.0)
                            if not is_preroll_sentinel and t_clamped == 0.0 and len(r_list) == 1 and r_list[0].time == 0.0:
                                r_list[0] = new_rkf
                            else:
                                r_list.append(new_rkf)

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
                    rest_offset = MUSCLE_TABLE[ch_id - 1].rest_value if (1 <= ch_id <= len(MUSCLE_TABLE)) else 0.0
                    scaled = [
                        Keyframe(time=k.time, value=max(-1.0, min(1.0, rest_offset + (k.value / deg_scale))))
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
                    rest_offset = MUSCLE_TABLE[ch_id - 1].rest_value if (1 <= ch_id <= len(MUSCLE_TABLE)) else 0.0
                    scaled = [
                        Keyframe(time=k.time, value=max(-1.0, min(1.0, rest_offset + (k.value / deg_scale))))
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
            _tr(
                "dialog.binary_anim_err",
                "This .anim file is in Unity Binary serialization format.\n"
                "Please set Asset Serialization to Force Text in Unity (Edit -> Project Settings -> Editor).",
            )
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
    # Strip any non-ASCII values from config keys other than paths if needed, and serialize with ensure_ascii=True
    cfg_path = get_config_file_path()
    try:
        os.makedirs(os.path.dirname(os.path.abspath(cfg_path)), exist_ok=True)
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=True, indent=2)
    except OSError:
        fallback_path = os.path.expanduser(f"~/.{CONFIG_FILENAME}")
        with open(fallback_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=True, indent=2)
        return fallback_path
    return cfg_path


_DEFAULT_ZH_TW_ZLIB_B64 = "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"
_DEFAULT_EN_US_ZLIB_B64 = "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"


_DEFAULT_ZH_TW_ZLIB_B64 = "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"
_DEFAULT_EN_US_ZLIB_B64 = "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"


_DEFAULT_ZH_TW_ZLIB_B64 = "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"
_DEFAULT_EN_US_ZLIB_B64 = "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"


class I18nManager:
    """
    External Language Pack Manager (`<base_dir>/lang/*.json`) following `desktop-app-ui-standards-v2`:
    - Stores and loads all translations from `lang/zh_TW.json` and `lang/en_US.json`.
    - Auto-generates `lang/` and default JSON files on startup if missing so the app never crashes.
    - Maintains 0 hardcoded Chinese characters in Python executable code.
    """

    def __init__(self) -> None:
        self.lang_code: str = "zh_TW"
        self.available_packs: Dict[str, Dict[str, str]] = {}
        self.strings: Dict[str, str] = {}
        self.ensure_default_lang_files()
        self.discover_and_load()

    def get_lang_dirs(self) -> List[str]:
        dirs = [os.path.join(get_application_base_dir(), "lang")]
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            mp_lang = os.path.join(meipass, "lang")
            if mp_lang not in dirs:
                dirs.append(mp_lang)
        return dirs

    def ensure_default_lang_files(self) -> None:
        primary_lang_dir = os.path.join(get_application_base_dir(), "lang")
        try:
            os.makedirs(primary_lang_dir, exist_ok=True)
            for code, b64_payload in (
                ("zh_TW", _DEFAULT_ZH_TW_ZLIB_B64),
                ("en_US", _DEFAULT_EN_US_ZLIB_B64),
            ):
                target_json = os.path.join(primary_lang_dir, f"{code}.json")
                if not os.path.isfile(target_json):
                    raw_bytes = zlib.decompress(base64.b64decode(b64_payload.encode("ascii")))
                    with open(target_json, "wb") as f:
                        f.write(raw_bytes)
        except Exception:
            pass

    def discover_and_load(self, preferred_code: Optional[str] = None) -> None:
        self.ensure_default_lang_files()
        self.available_packs.clear()
        for ldir in self.get_lang_dirs():
            if not os.path.isdir(ldir):
                continue
            try:
                for fn in sorted(os.listdir(ldir)):
                    if fn.lower().endswith(".json"):
                        code = os.path.splitext(fn)[0]
                        full = os.path.join(ldir, fn)
                        try:
                            with open(full, "r", encoding="utf-8") as f:
                                data = json.load(f)
                            if isinstance(data, dict) and code not in self.available_packs:
                                self.available_packs[code] = {str(k): str(v) for k, v in data.items()}
                        except Exception:
                            pass
            except OSError:
                pass

        if preferred_code is None:
            cfg = load_user_config()
            saved_lang = str(cfg.get("language", "")).strip()
            if saved_lang and saved_lang.isascii():
                preferred_code = saved_lang

        if preferred_code and preferred_code in self.available_packs:
            self.lang_code = preferred_code
        elif "zh_TW" in self.available_packs:
            self.lang_code = "zh_TW"
        elif "en_US" in self.available_packs:
            self.lang_code = "en_US"
        elif self.available_packs:
            self.lang_code = next(iter(self.available_packs.keys()))
        else:
            self.lang_code = "en_US"

        self.strings = self.available_packs.get(self.lang_code, {})
        if HAS_POSE_THUMBNAILER and pose_thumb is not None and hasattr(pose_thumb, "GLOBAL_THUMB_I18N"):
            pose_thumb.GLOBAL_THUMB_I18N.set_language(self.lang_code)

    def set_language(self, lang_code: str, persist: bool = True) -> None:
        code_clean = str(lang_code).strip()
        if not code_clean:
            return
        if not self.available_packs:
            self.discover_and_load(code_clean)
        self.lang_code = code_clean
        self.strings = self.available_packs.get(code_clean, {})
        if persist and code_clean.isascii():
            save_user_config({"language": code_clean})
        if HAS_POSE_THUMBNAILER and pose_thumb is not None and hasattr(pose_thumb, "GLOBAL_THUMB_I18N"):
            pose_thumb.GLOBAL_THUMB_I18N.set_language(code_clean)

    def toggle_next_language(self) -> str:
        langs = [code for code, _ in self.get_available_languages()]
        if not langs:
            return self.lang_code
        try:
            cur_idx = langs.index(self.lang_code)
            next_code = langs[(cur_idx + 1) % len(langs)]
        except ValueError:
            next_code = langs[0]
        self.set_language(next_code, persist=True)
        return self.lang_code

    def get_available_languages(self) -> List[Tuple[str, str]]:
        if not self.available_packs:
            self.discover_and_load()
        out: List[Tuple[str, str]] = []
        for code in ("zh_TW", "en_US"):
            if code in self.available_packs:
                disp = self.available_packs[code].get("meta.lang_name", code)
                out.append((code, disp))
        for code, pack in sorted(self.available_packs.items()):
            if code not in ("zh_TW", "en_US"):
                out.append((code, pack.get("meta.lang_name", code)))
        if not out:
            out.append(("en_US", "English (en_US)"))
        return out

    def tr(self, key: str, default_en: str, **kwargs: object) -> str:
        tmpl = self.strings.get(key, default_en)
        if kwargs:
            try:
                return tmpl.format(**kwargs)
            except Exception:
                try:
                    return default_en.format(**kwargs)
                except Exception:
                    return default_en
        return tmpl


GLOBAL_I18N = I18nManager()


def _tr(key: str, default_en: str, **kwargs: object) -> str:
    return GLOBAL_I18N.tr(key, default_en, **kwargs)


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


def resolve_application_icon_path() -> Optional[str]:
    """
    Finds the project icon placed in the same directory (or PyInstaller `_MEIPASS`)
    for window taskbar/titlebar display and packaging:
    Checks `minito_oscpose_icon.ico`, `minito_oscpose_icon.png`, `icon.ico`, `icon.png`, `app_icon.ico`, `app_icon.png`.
    """
    candidate_names = (
        "minito_oscpose_icon.ico",
        "minito_oscpose_icon.png",
        "icon.ico",
        "icon.png",
        "app_icon.ico",
        "app_icon.png",
    )
    search_dirs = [get_application_base_dir()]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass and os.path.isdir(meipass) and meipass not in search_dirs:
        search_dirs.append(meipass)
    for d in search_dirs:
        for fn in candidate_names:
            full = os.path.join(d, fn)
            if os.path.isfile(full):
                return full
    return None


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
    # Clean up legacy CJK-named sample folders if present so paths & config stay 100% ASCII-clean
    for item_d in (os.listdir(root_dir) if os.path.isdir(root_dir) else []):
        if not item_d.isascii() and item_d.startswith(("01_Standing_", "02_Sitting_", "03_Prone_And_Lying_")):
            shutil.rmtree(os.path.join(root_dir, item_d), ignore_errors=True)

    samples = {
        "01_Standing": {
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
                "Right Arm Down-Up": -0.15,
                "Right Arm Front-Back": 0.55,
                "Right Arm Twist In-Out": 0.65,
                "Right Forearm Stretch": -0.60,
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
        "02_Sitting": {
            "Relaxed_Sit_Pose.anim": {
                "RootT.y": 0.45,
                "RootQ.x": 0.0,
                "RootQ.y": 0.0,
                "RootQ.z": 0.0,
                "RootQ.w": 1.0,
                "Spine Front-Back": -0.10,
                "Chest Front-Back": 0.08,
                "Left Upper Leg Front-Back": -0.75,
                "Left Upper Leg In-Out": 0.10,
                "Left Lower Leg Stretch": -0.35,
                "Right Upper Leg Front-Back": -0.75,
                "Right Upper Leg In-Out": 0.10,
                "Right Lower Leg Stretch": -0.35,
                "Left Arm Down-Up": -0.45,
                "Left Forearm Stretch": 0.65,
                "Right Arm Down-Up": -0.45,
                "Right Forearm Stretch": 0.65,
            },
        },
        "03_Prone_And_Lying": {
            "Prone_Cute_Kick.anim": {
                "RootT.y": 0.18,
                "RootQ.x": 0.67559,
                "RootQ.y": 0.0,
                "RootQ.z": 0.0,
                "RootQ.w": 0.73728,
                "Spine Front-Back": 0.45,
                "Chest Front-Back": 0.40,
                "Neck Nod Down-Up": 0.35,
                "Head Nod Down-Up": 0.25,
                "Left Upper Leg Front-Back": 0.52,
                "Left Lower Leg Stretch": -0.20,
                "Right Upper Leg Front-Back": 0.55,
                "Right Lower Leg Stretch": 0.35,
                "Left Arm Down-Up": -0.25,
                "Left Arm Front-Back": 0.65,
                "Left Arm Twist In-Out": 0.55,
                "Left Forearm Stretch": -0.70,
                "Right Arm Down-Up": -0.25,
                "Right Arm Front-Back": 0.65,
                "Right Arm Twist In-Out": 0.55,
                "Right Forearm Stretch": -0.70,
            },
            "Supine_Sleep.anim": {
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
            need_write = not os.path.isfile(fpath)
            if not need_write and filename in ("Prone_Cute_Kick.anim", "Cute_Peace_Pose.anim"):
                try:
                    with open(fpath, "r", encoding="utf-8") as rf:
                        cur_txt = rf.read()
                        if "Arm Twist In-Out" not in cur_txt or "value: -0.45" in cur_txt:
                            need_write = True
                except OSError:
                    pass
            if need_write:
                with open(fpath, "w", encoding="utf-8") as f:
                    f.write("\n".join(lines) + "\n")


def scan_avaterpose_directory(
    root_dir: str,
    tqdm_cb: Optional[Callable[[object], None]] = None,
) -> Dict[str, List[PoseFileEntry]]:
    categories: Dict[str, List[PoseFileEntry]] = {}
    if not os.path.isdir(root_dir):
        return categories

    walk_rows = []
    for dirpath, dirnames, filenames in os.walk(root_dir):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        walk_rows.append((dirpath, filenames))

    bridge = None
    if HAS_POSE_THUMBNAILER and pose_thumb is not None and len(walk_rows) > 0:
        bridge = pose_thumb.TqdmProgressBridge(
            total=len(walk_rows), desc="Scanning Pose Folders", unit="dir", gui_callback=tqdm_cb
        )

    root_cat_label = _tr("col1.root_category", "[Root Directory]")
    try:
        for dirpath, filenames in walk_rows:
            rel_dir = os.path.relpath(dirpath, root_dir)
            category_name = root_cat_label if rel_dir == "." else rel_dir.replace("\\", " / ")
            if bridge is not None:
                bridge.update(1, item_name=category_name)

            anim_files = sorted(
                f for f in filenames if f.lower().endswith((".anim", ".json"))
            )
            if not anim_files:
                # Ignore empty folders with zero pose files!
                continue

            entries: List[PoseFileEntry] = []
            for fname in anim_files:
                full_path = os.path.join(dirpath, fname)
                disp = os.path.splitext(fname)[0]
                entries.append(PoseFileEntry(display_name=disp, filepath=full_path, category=category_name))

            if entries:
                categories[category_name] = entries
    finally:
        if bridge is not None:
            bridge.close()

    return categories


def scan_avaterpose_categories_with_covers(root_dir: str, use_cache: bool = True) -> List[CategoryInfo]:
    if use_cache and "GLOBAL_CACHE_MANAGER" in globals():
        cached_cats = GLOBAL_CACHE_MANAGER.load_cached_category_infos(root_dir)
        if cached_cats is not None:
            # Filter out any empty non-root categories and localize the all-poses bucket name
            non_empty: List[CategoryInfo] = []
            for c in cached_cats:
                if c.is_all_bucket:
                    c.category_name = _tr("col1.all_poses", "All Poses")
                    non_empty.append(c)
                elif len(c.entries) > 0:
                    non_empty.append(c)
            if non_empty:
                return non_empty

    raw_map = scan_avaterpose_directory(root_dir)
    all_entries: List[PoseFileEntry] = []
    category_infos: List[CategoryInfo] = []
    root_cat_label = _tr("col1.root_category", "[Root Directory]")

    for cat_name, entries in raw_map.items():
        if not entries:
            continue
        all_entries.extend(entries)
        if cat_name == root_cat_label:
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

    # Empty subfolders (`len(entries) == 0`) are intentionally omitted so the category list stays clean!
    root_cover = resolve_category_cover_path(root_dir)
    all_info = CategoryInfo(
        category_name=_tr("col1.all_poses", "All Poses"),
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
    Fast search filter for Category Folders:
      - Automatically ignores empty category folders (`len(cat.entries) == 0` when `not cat.is_all_bucket`).
      - Supports case-insensitive multi-keyword search (space-separated).
    """
    non_empty_cats = [c for c in categories if c.is_all_bucket or len(c.entries) > 0]
    q = query.strip().lower()
    if not q:
        return non_empty_cats

    tokens = [tok for tok in q.split() if tok]
    matched: List[CategoryInfo] = []
    for cat in non_empty_cats:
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
CACHE_SCHEMA_VERSION = 5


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
        self._warmup_gen_id: int = 0
        self._worker_exec_lock = threading.Lock()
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

        # 2. Check L2 SQLite WAL Database (`minito_pose_library.db`)
        if HAS_POSE_THUMBNAILER and pose_thumb is not None:
            db_blob = pose_thumb.GLOBAL_POSE_DB.get_anim_blob(norm_path, mtime_ns, fsize, pose_root=pose_root)
            if db_blob is not None:
                cached_anim = self._deserialize_parsed_anim(db_blob, mtime_ns, fsize)
                if cached_anim is not None:
                    with self._lock:
                        self._ram_anim_cache[norm_path] = (mtime_ns, fsize, cached_anim)
                        self.cache_hits += 1
                    return cached_anim

        # 3. Check L3 On-Disk `.mcache` File
        cache_file = self.get_anim_cache_filepath(filepath, pose_root=pose_root)
        if os.path.isfile(cache_file):
            try:
                with open(cache_file, "rb") as cf:
                    blob = cf.read()
                cached_anim = self._deserialize_parsed_anim(blob, mtime_ns, fsize)
                if cached_anim is not None:
                    if HAS_POSE_THUMBNAILER and pose_thumb is not None:
                        pose_thumb.GLOBAL_POSE_DB.put_anim_blob(
                            norm_path, filepath, os.path.basename(os.path.dirname(filepath)),
                            cached_anim.name, mtime_ns, fsize, cached_anim.duration,
                            cached_anim.sample_rate, cached_anim.source_format, len(cached_anim.curves),
                            blob, pose_root=pose_root
                        )
                    with self._lock:
                        self._ram_anim_cache[norm_path] = (mtime_ns, fsize, cached_anim)
                        self.cache_hits += 1
                    return cached_anim
            except OSError:
                pass

        # 4. Cache Miss -> Parse `.anim` from source and write to SQLite DB + `.mcache` atomically
        parsed = _parse_unity_anim_file_uncached(filepath)
        with self._lock:
            self._ram_anim_cache[norm_path] = (mtime_ns, fsize, parsed)
            self.cache_misses += 1

        try:
            blob = self._serialize_parsed_anim(parsed, mtime_ns, fsize)
            if HAS_POSE_THUMBNAILER and pose_thumb is not None:
                pose_thumb.GLOBAL_POSE_DB.put_anim_blob(
                    norm_path, filepath, os.path.basename(os.path.dirname(filepath)),
                    parsed.name, mtime_ns, fsize, parsed.duration,
                    parsed.sample_rate, parsed.source_format, len(parsed.curves),
                    blob, pose_root=pose_root
                )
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
        on_progress: Optional[Callable[[int, int], None]] = None,
        on_tqdm: Optional[Callable[[object], None]] = None,
        is_streaming_fn: Optional[Callable[[], bool]] = None,
        max_thumb_batch: int = 12,
        micro_batch_size: int = 3,
        active_dark_mode: Optional[bool] = None,
    ) -> None:
        """
        Low-Priority, Small-Batch Throttled Background Worker (`tqdm` + SQLite WAL DB):
        - Lowers OS thread priority (`THREAD_PRIORITY_LOWEST` / `os.nice(10)`) so main OSC streaming & UI never stutter.
        - Only renders a small batch (`max_thumb_batch = 12`, in micro-batches of `3`) of uncached thumbnails at a time,
          prioritizing the currently active category and theme (`active_dark_mode`) first!
        - Emits live `tqdm` progress bar + ETA snapshots (`on_tqdm`) to the GUI!
        """
        with self._lock:
            self._warmup_gen_id += 1
            my_gen_id = self._warmup_gen_id
        self._warmup_stop_flag.set()

        self._active_pose_root = os.path.abspath(pose_root)
        unique_paths = list(dict.fromkeys(e.filepath for e in entries if os.path.isfile(e.filepath)))
        # Limit automatic thumbnail generation to a small batch (`max_thumb_batch`) so huge libraries never lag!
        thumb_Queue = unique_paths[:max_thumb_batch] if max_thumb_batch > 0 else unique_paths
        self.warmup_total_count = len(thumb_Queue)
        self.warmup_done_count = 0
        self.is_warming_up = bool(thumb_Queue)

        def _worker():
            if HAS_POSE_THUMBNAILER and pose_thumb is not None:
                pose_thumb.lower_current_thread_priority()

            with self._worker_exec_lock:
                if self._warmup_gen_id != my_gen_id:
                    return
                self._warmup_stop_flag.clear()

                tqdm_bridge = None
                if HAS_POSE_THUMBNAILER and pose_thumb is not None and len(thumb_Queue) > 0:
                    tqdm_bridge = pose_thumb.TqdmProgressBridge(
                        total=len(thumb_Queue),
                        desc="Low-Priority Thumbnail Warmup",
                        unit="anim",
                        gui_callback=on_tqdm,
                    )
                try:
                    dark_modes = (active_dark_mode,) if active_dark_mode is not None else (False, True)
                    for idx, fp in enumerate(thumb_Queue, start=1):
                        if self._warmup_gen_id != my_gen_id or self._warmup_stop_flag.is_set():
                            return
                        if HAS_POSE_THUMBNAILER and pose_thumb is not None:
                            while (time.monotonic() - getattr(pose_thumb, "GLOBAL_STAGE_LAST_ACTIVE_TS", 0.0)) < 0.35:
                                if self._warmup_gen_id != my_gen_id or self._warmup_stop_flag.is_set():
                                    return
                                time.sleep(0.08)
                        fname = os.path.basename(fp)
                        try:
                            parsed_anim = self.load_or_parse_anim(fp, pose_root=pose_root)
                            if HAS_POSE_THUMBNAILER and pose_thumb is not None:
                                rest_map = {m.channel_id: m.rest_value for m in MUSCLE_TABLE}
                                ch_vals = pose_thumb.evaluate_anim_representative_channels(parsed_anim, rest_map)
                                for dark_flag in dark_modes:
                                    if self._warmup_gen_id != my_gen_id or self._warmup_stop_flag.is_set():
                                        return
                                    pose_thumb.GLOBAL_POSE_THUMB_SERVICE.get_or_create_pose_pil_image(
                                        fp, ch_vals, is_dark=bool(dark_flag), pose_root=pose_root
                                    )
                        except Exception:
                            pass

                        self.warmup_done_count = idx
                        if tqdm_bridge is not None:
                            tqdm_bridge.update(1, item_name=os.path.splitext(fname)[0])
                        if on_progress is not None:
                            try:
                                on_progress(idx, len(thumb_Queue))
                            except Exception:
                                pass

                        # Cooperative low-priority yield: give priority to 45Hz OSC streaming & UI!
                        streaming_now = bool(is_streaming_fn and is_streaming_fn())
                        time.sleep(0.18 if streaming_now else 0.06)
                        if idx % max(1, micro_batch_size) == 0:
                            time.sleep(0.24 if streaming_now else 0.12)
                finally:
                    if tqdm_bridge is not None:
                        tqdm_bridge.close()
                    if self._warmup_gen_id == my_gen_id:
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
                parsed_anim = self.load_or_parse_anim(fp, pose_root=pose_root)
                if HAS_POSE_THUMBNAILER and pose_thumb is not None:
                    rest_map = {m.channel_id: m.rest_value for m in MUSCLE_TABLE}
                    ch_vals = pose_thumb.evaluate_anim_representative_channels(parsed_anim, rest_map)
                    for dark_flag in (False, True):
                        pose_thumb.GLOBAL_POSE_THUMB_SERVICE.get_or_create_pose_pil_image(
                            fp, ch_vals, is_dark=dark_flag, pose_root=pose_root
                        )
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
        if HAS_POSE_THUMBNAILER and pose_thumb is not None:
            pose_thumb.GLOBAL_POSE_THUMB_SERVICE.clear_memory_cache()
            pose_thumb.GLOBAL_POSE_DB.clear_database(pose_root)
        if os.path.isdir(cache_dir):
            shutil.rmtree(cache_dir, ignore_errors=True)
        res_dir = self.get_cache_root_dir(pose_root)
        if HAS_POSE_THUMBNAILER and pose_thumb is not None:
            pose_thumb.GLOBAL_POSE_DB.get_db_path(pose_root)
        return res_dir

    def get_status_badge_text(self) -> str:
        db_tag = "SQLite DB"
        if HAS_POSE_THUMBNAILER and pose_thumb is not None:
            st = pose_thumb.GLOBAL_POSE_DB.get_stats(self._active_pose_root)
            db_tag = f"🗄️ DB:{st['animations']}/{st['pose_thumbnails']}"
        if self.is_warming_up:
            return f"🐢 Warmup {self.warmup_done_count}/{self.warmup_total_count} · {db_tag}"
        return f"⚡ Cache Ready · {db_tag}"


GLOBAL_CACHE_MANAGER = MinitoCacheManager()


# ==============================================================================
# 6. HYBRID DUAL-STREAM ENGINE (93 Channels + Non-Intrusive Menu Height Radial)
# ==============================================================================

# Channel ID constants for Head Direction, Wrist Angles, Arms, Torso & Root Fine-Tuning
CH_NECK_NOD = 10          # Neck Nod Down-Up
CH_NECK_TILT = 11         # Neck Tilt Left-Right
CH_NECK_TURN = 12         # Neck Turn Left-Right
CH_HEAD_NOD = 13          # Head Nod Down-Up (Pitch: -1.0 Down .. +1.0 Up)
CH_HEAD_TILT = 14         # Head Tilt Left-Right (Roll: -1.0 Right .. +1.0 Left)
CH_HEAD_TURN = 15         # Head Turn Left-Right (Yaw: -1.0 Left .. +1.0 Right)

CH_L_ARM_DOWN_UP = 34     # Left Arm Down-Up
CH_L_ARM_FRONT_BACK = 35  # Left Arm Front-Back
CH_L_ARM_TWIST = 36       # Left Arm Twist In-Out
CH_L_ELBOW_STRETCH = 37   # Left Forearm Stretch
CH_L_FOREARM_TWIST = 38   # Left Forearm Twist In-Out (Wrist Roll)
CH_L_WRIST_DOWN_UP = 39   # Left Hand Down-Up (Wrist Flex/Extend)
CH_L_WRIST_IN_OUT = 40    # Left Hand In-Out (Wrist Deviation)

CH_R_ARM_DOWN_UP = 43     # Right Arm Down-Up
CH_R_ARM_FRONT_BACK = 44  # Right Arm Front-Back
CH_R_ARM_TWIST = 45       # Right Arm Twist In-Out
CH_R_ELBOW_STRETCH = 46   # Right Forearm Stretch
CH_R_FOREARM_TWIST = 47   # Right Forearm Twist In-Out (Wrist Roll)
CH_R_WRIST_DOWN_UP = 48   # Right Hand Down-Up (Wrist Flex/Extend)
CH_R_WRIST_IN_OUT = 49    # Right Hand In-Out (Wrist Deviation)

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
        if self.coupled_head_neck and ch_id in (CH_NECK_NOD, CH_NECK_TILT, CH_NECK_TURN):
            head_ch = ch_id + 3  # 10->13 (Nod), 11->14 (Tilt), 12->15 (Turn)
            head_off = float(self.channel_offsets.get(head_ch, 0.0))
            off += head_off * self.head_neck_coupling_ratio
        return max(-2.0, min(2.0, off))

    def get_effective_channel_offset(self, ch_id: int) -> float:
        with self._lock:
            return self.get_effective_channel_offset_unlocked(ch_id)

    def get_channel_offset(self, ch_id: int) -> float:
        with self._lock:
            return float(self.channel_offsets.get(ch_id, 0.0))

    def get_active_offset_count(self) -> int:
        with self._lock:
            return sum(1 for v in self.channel_offsets.values() if abs(v) > 1e-4) + len(self.channel_overrides)

    def set_channel_offset(self, ch_id: int, offset: float, transmit_now: bool = True) -> float:
        clamped_off = max(-1.5, min(1.5, float(offset)))
        now = time.monotonic()
        with self._lock:
            if abs(clamped_off) < 1e-4:
                self.channel_offsets.pop(int(ch_id), None)
                clamped_off = 0.0
            else:
                self.channel_offsets[int(ch_id)] = clamped_off
            self._recently_tweaked_ts[int(ch_id)] = now
            self.last_sent_values[int(ch_id)] = -999.0
            self.last_direct_values[int(ch_id)] = -999.0
            if self.coupled_head_neck and int(ch_id) in (CH_HEAD_NOD, CH_HEAD_TILT, CH_HEAD_TURN):
                neck_ch = int(ch_id) - 3
                self._recently_tweaked_ts[neck_ch] = now
                self.last_sent_values[neck_ch] = -999.0
                self.last_direct_values[neck_ch] = -999.0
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
                "turn_lr": float(self.channel_offsets.get(CH_HEAD_TURN, 0.0)),
                "nod_du": float(self.channel_offsets.get(CH_HEAD_NOD, 0.0)),
                "tilt_lr": float(self.channel_offsets.get(CH_HEAD_TILT, 0.0)),
                "neck_turn": float(self.channel_offsets.get(CH_NECK_TURN, 0.0)),
                "neck_nod": float(self.channel_offsets.get(CH_NECK_NOD, 0.0)),
                "neck_tilt": float(self.channel_offsets.get(CH_NECK_TILT, 0.0)),
            }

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
                "down_up": float(self.channel_offsets.get(ch_du, 0.0)),
                "in_out": float(self.channel_offsets.get(ch_io, 0.0)),
                "forearm_twist": float(self.channel_offsets.get(ch_tw, 0.0)),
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
                affected = list(channel_ids)
                for cid in channel_ids:
                    self.channel_offsets.pop(int(cid), None)
                    self.channel_overrides.pop(int(cid), None)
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
        if not self.anim:
            return
        sampled = self.anim.sample_all(t)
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
            msgs.append((f"/avatar/parameters/Minito/OSC/Index{suffix}", 0))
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

# Optional Modern UI Library Bridges (`desktop-app-ui-standards-v2` Step 1)
try:
    import darkdetect as _darkdetect_mod  # type: ignore
    HAS_DARKDETECT = True
except ImportError:
    _darkdetect_mod = None
    HAS_DARKDETECT = False

try:
    import qtawesome as _qta_mod  # type: ignore
    HAS_QTAWESOME = True
except ImportError:
    _qta_mod = None
    HAS_QTAWESOME = False


def get_optional_qta_icon(icon_name: str, color_hex: str) -> Optional["QtGui.QIcon"]:
    """Returns a scalable vector icon from `qtawesome` if installed, or `None` for clean text/symbol fallback."""
    if not HAS_QT or not HAS_QTAWESOME or _qta_mod is None:
        return None
    try:
        return _qta_mod.icon(icon_name, color=color_hex)
    except Exception:
        return None


# Optional Modern UI Library Bridges (`desktop-app-ui-standards-v2` Step 1)
try:
    import darkdetect as _darkdetect_mod  # type: ignore
    HAS_DARKDETECT = True
except ImportError:
    _darkdetect_mod = None
    HAS_DARKDETECT = False

try:
    import qtawesome as _qta_mod  # type: ignore
    HAS_QTAWESOME = True
except ImportError:
    _qta_mod = None
    HAS_QTAWESOME = False


def get_optional_qta_icon(icon_name: str, color_hex: str) -> Optional["QtGui.QIcon"]:
    """Returns a scalable vector icon from `qtawesome` if installed, or `None` for clean text/symbol fallback."""
    if not HAS_QT or not HAS_QTAWESOME or _qta_mod is None:
        return None
    try:
        return _qta_mod.icon(icon_name, color=color_hex)
    except Exception:
        return None


# Optional Modern UI Library Bridges (`desktop-app-ui-standards-v2` Step 1)
try:
    import darkdetect as _darkdetect_mod  # type: ignore
    HAS_DARKDETECT = True
except ImportError:
    _darkdetect_mod = None
    HAS_DARKDETECT = False

try:
    import qtawesome as _qta_mod  # type: ignore
    HAS_QTAWESOME = True
except ImportError:
    _qta_mod = None
    HAS_QTAWESOME = False


def get_optional_qta_icon(icon_name: str, color_hex: str) -> Optional["QtGui.QIcon"]:
    """Returns a scalable vector icon from `qtawesome` if installed, or `None` for clean text/symbol fallback."""
    if not HAS_QT or not HAS_QTAWESOME or _qta_mod is None:
        return None
    try:
        return _qta_mod.icon(icon_name, color=color_hex)
    except Exception:
        return None


def detect_system_dark_mode() -> bool:
    """
    Detects whether the host operating system is currently using Dark Mode (`desktop-app-ui-standards-v2`):
      1. Environment variable override `MINITO_THEME=dark|light`.
      2. `darkdetect.isDark()` if the `darkdetect` library is installed.
      3. Qt 6.5+ `QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark`.
      4. OS native fallbacks (Windows Registry `AppsUseLightTheme`, macOS `AppleInterfaceStyle`, Linux `gsettings`/`kdeglobals`).
    """
    env_override = os.environ.get("MINITO_THEME", "").strip().lower()
    if env_override in ("dark", "1", "true"):
        return True
    if env_override in ("light", "0", "false"):
        return False

    if HAS_DARKDETECT and _darkdetect_mod is not None:
        try:
            res_dd = _darkdetect_mod.isDark()
            if isinstance(res_dd, bool):
                return res_dd
        except Exception:
            pass

    if HAS_QT and QtGui is not None and hasattr(QtGui, "QGuiApplication"):
        try:
            app_inst = QtGui.QGuiApplication.instance()
            if app_inst is not None and hasattr(app_inst, "styleHints"):
                hints = app_inst.styleHints()
                if hints is not None and hasattr(hints, "colorScheme"):
                    scheme = hints.colorScheme()
                    scheme_enum = getattr(QtCore.Qt, "ColorScheme", None)
                    if scheme_enum is not None:
                        if scheme == getattr(scheme_enum, "Dark", None):
                            return True
                        if scheme == getattr(scheme_enum, "Light", None):
                            return False
        except Exception:
            pass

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

    return True


# ==============================================================================
# 8. MODERN FLAT DESIGN & SURFACE ELEVATION PALETTES (60-30-10 RULE)
#    Follows `user:desktop-app-ui-standards-v2` Step 2:
#    - 90% Adaptive Neutral Base:
#      * Dark Mode: Window `#18181B`, Card/Panel `#27272A`, Border `#3F3F46`,
#                   Primary Text `#F4F4F5`, Secondary Text `#A1A1AA`
#      * Light Mode: Window `#F8FAFC`, Card/Panel `#FFFFFF`, Border `#E2E8F0`,
#                    Primary Text `#0F172A`, Secondary Text `#64748B`
#    - 7% Primary Accent (Green): `#10B981` (Hover `#059669`, Pressed `#047857`)
#    - 3% Secondary Accent (Pink): `#EC4899` (Hover `#DB2777`, Pressed `#BE185D`)
# ==============================================================================

@dataclass(frozen=True)
class FlatThemePalette:
    is_dark: bool
    name: str
    window_bg: str             # Main window background (#18181B dark / #F8FAFC light)
    panel_bg: str              # Elevated panel/card container surface (#27272A dark / #FFFFFF light)
    card_bg: str               # Interactive sub-card surface (#1F1F23 dark / #F8FAFC light)
    card_hover_bg: str         # Hovered card surface (#323238 dark / #F1F5F9 light)
    input_bg: str              # Input control surface (#18181B dark / #F8FAFC light)
    border: str                # Subtle 1px border (#3F3F46 dark / #E2E8F0 light)
    divider: str               # Subtle hairline divider
    text_primary: str          # Primary text (#F4F4F5 dark / #0F172A light)
    text_secondary: str        # Secondary text (#A1A1AA dark / #64748B light)
    text_muted: str            # Muted caption text
    accent_green: str          # Primary Accent Green (#10B981)
    accent_green_hover: str    # Primary Accent Green Hover (#059669)
    accent_green_pressed: str  # Primary Accent Green Pressed (#047857)
    accent_green_fg: str       # Foreground text on Green button (#FFFFFF)
    accent_green_soft: str     # Subtle Green tint surface
    accent_pink: str           # Secondary Accent Pink (#EC4899)
    accent_pink_hover: str     # Secondary Accent Pink Hover (#DB2777)
    accent_pink_pressed: str   # Secondary Accent Pink Pressed (#BE185D)
    accent_pink_fg: str        # Foreground text on Pink button (#FFFFFF)
    accent_pink_soft: str      # Subtle Pink tint surface
    status_error: str = "#EF4444"
    status_error_soft: str = "#311518"

    @property
    def page_bg(self) -> str:
        return self.window_bg


DARK_THEME_PALETTE = FlatThemePalette(
    is_dark=True,
    name="UI-Beta Dark (#18181B / #27272A + #10B981 / #EC4899)",
    window_bg="#18181B",
    panel_bg="#27272A",
    card_bg="#1F1F23",
    card_hover_bg="#323238",
    input_bg="#18181B",
    border="#3F3F46",
    divider="#323238",
    text_primary="#F4F4F5",
    text_secondary="#A1A1AA",
    text_muted="#71717A",
    accent_green="#10B981",
    accent_green_hover="#059669",
    accent_green_pressed="#047857",
    accent_green_fg="#FFFFFF",
    accent_green_soft="#112E25",
    accent_pink="#EC4899",
    accent_pink_hover="#DB2777",
    accent_pink_pressed="#BE185D",
    accent_pink_fg="#FFFFFF",
    accent_pink_soft="#331626",
    status_error="#EF4444",
    status_error_soft="#311518",
)

LIGHT_THEME_PALETTE = FlatThemePalette(
    is_dark=False,
    name="UI-Beta Light (#F8FAFC / #FFFFFF + #10B981 / #EC4899)",
    window_bg="#F8FAFC",
    panel_bg="#FFFFFF",
    card_bg="#F8FAFC",
    card_hover_bg="#F1F5F9",
    input_bg="#F8FAFC",
    border="#E2E8F0",
    divider="#F1F5F9",
    text_primary="#0F172A",
    text_secondary="#64748B",
    text_muted="#94A3B8",
    accent_green="#10B981",
    accent_green_hover="#059669",
    accent_green_pressed="#047857",
    accent_green_fg="#FFFFFF",
    accent_green_soft="#ECFDF5",
    accent_pink="#EC4899",
    accent_pink_hover="#DB2777",
    accent_pink_pressed="#BE185D",
    accent_pink_fg="#FFFFFF",
    accent_pink_soft="#FDF2F8",
    status_error="#EF4444",
    status_error_soft="#FEF2F2",
)

# Backwards-compatible aliases
DARK_PALETTE = DARK_THEME_PALETTE
LIGHT_PALETTE = LIGHT_THEME_PALETTE


def build_flat_stylesheet(p: FlatThemePalette) -> str:
    """
    Generates the `desktop-app-ui-standards-v2` QSS stylesheet:
      - Surface elevation (`window_bg` vs `panel_bg` vs `card_bg`) with 6px-8px rounded corners and 1px subtle borders.
      - Typography: 13px-14px (10pt-11pt) body controls, 15px-16px bold section headers.
      - 8pt Grid & Minimum Control Dimensions: `min-height: 34px`, horizontal padding `12px-14px` on primary interactive widgets.
      - Distinct `:hover`, `:pressed`, `:focus`, and `:disabled` visual states.
    """
    return f"""
        QMainWindow, QDialog {{
            background-color: {p.window_bg};
            color: {p.text_primary};
            font-family: "{UI_FONT}", "Microsoft JhengHei UI", "PingFang TC", "Noto Sans CJK TC", sans-serif;
            font-size: 13px;
        }}
        QWidget {{
            color: {p.text_primary};
            font-family: "{UI_FONT}", "Microsoft JhengHei UI", "PingFang TC", "Noto Sans CJK TC", sans-serif;
            font-size: 13px;
        }}
        QFrame#TopNavBar, QFrame#StreamControlBar, QFrame#BottomConsoleBar, QFrame#FlatPanel, QFrame#StatusFooterBar {{
            background-color: {p.panel_bg};
            border: 1px solid {p.border};
            border-radius: 8px;
        }}
        QFrame#FloatingToastCard {{
            background-color: {p.panel_bg};
            border: 1px solid {p.accent_green};
            border-radius: 8px;
        }}
        QFrame#SubtleBox {{
            background-color: {p.card_bg};
            border: 1px solid {p.border};
            border-radius: 6px;
        }}
        QFrame#StatusPillBox {{
            background-color: {p.card_bg};
            border: 1px solid {p.border};
            border-radius: 6px;
            padding: 2px 8px;
        }}
        QFrame#CategoryCard, QFrame#PoseCard {{
            background-color: {p.card_bg};
            border: 1px solid {p.border};
            border-radius: 8px;
        }}
        QFrame#CategoryCard:hover, QFrame#PoseCard:hover {{
            background-color: {p.card_hover_bg};
            border: 1px solid {p.accent_green};
        }}
        QFrame#CategoryCardSelected {{
            background-color: {p.accent_pink_soft};
            border: 2px solid {p.accent_pink};
            border-radius: 8px;
        }}
        QFrame#PoseCardSelected {{
            background-color: {p.accent_green_soft};
            border: 2px solid {p.accent_green};
            border-radius: 8px;
        }}
        QLabel {{
            background: transparent;
            color: {p.text_primary};
        }}
        QLabel#SectionHeader {{
            color: {p.text_primary};
            font-weight: bold;
            font-size: 15px;
        }}
        QLabel#SecondaryText {{
            color: {p.text_secondary};
            font-size: 12px;
        }}
        QLabel#MutedText {{
            color: {p.text_muted};
            font-size: 11px;
        }}
        QLabel#BrandBadge {{
            background-color: {p.accent_pink};
            color: {p.accent_pink_fg};
            border-radius: 6px;
            padding: 4px 10px;
            font-weight: bold;
            font-size: 12px;
        }}
        QLabel#MintTag {{
            background-color: {p.accent_green_soft};
            color: {p.accent_green};
            border: 1px solid {p.accent_green};
            border-radius: 6px;
            padding: 3px 8px;
            font-weight: bold;
            font-size: 11px;
        }}
        QLabel#PinkTag {{
            background-color: {p.accent_pink_soft};
            color: {p.accent_pink};
            border: 1px solid {p.accent_pink};
            border-radius: 6px;
            padding: 3px 8px;
            font-weight: bold;
            font-size: 11px;
        }}
        QLabel#ErrorTag {{
            background-color: {p.status_error_soft};
            color: {p.status_error};
            border: 1px solid {p.status_error};
            border-radius: 6px;
            padding: 3px 8px;
            font-weight: bold;
            font-size: 11px;
        }}
        QLineEdit, QSpinBox, QDoubleSpinBox {{
            background-color: {p.input_bg};
            color: {p.text_primary};
            border: 1px solid {p.border};
            border-radius: 6px;
            min-height: 24px;
            padding: 4px 10px;
            font-size: 13px;
            selection-background-color: {p.accent_pink};
            selection-color: #FFFFFF;
        }}
        QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover {{
            border: 1px solid {p.text_secondary};
        }}
        QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
            border: 1px solid {p.accent_green};
            background-color: {p.panel_bg};
        }}
        QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
            color: {p.text_muted};
            background-color: {p.card_bg};
        }}
        QSpinBox::up-button, QSpinBox::down-button,
        QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
            width: 0px;
            height: 0px;
            border: none;
            background: transparent;
        }}
        QSpinBox::up-arrow, QSpinBox::down-arrow,
        QDoubleSpinBox::up-arrow, QDoubleSpinBox::down-arrow {{
            width: 0px;
            height: 0px;
            image: none;
            border: none;
        }}
        QComboBox {{
            background-color: {p.input_bg};
            color: {p.text_primary};
            border: 1px solid {p.border};
            border-radius: 6px;
            min-height: 24px;
            padding: 4px 12px;
            font-weight: bold;
            font-size: 12px;
            selection-background-color: {p.accent_green_soft};
            selection-color: {p.accent_green};
        }}
        QComboBox:hover, QComboBox:focus, QComboBox:on {{
            background-color: {p.card_hover_bg};
            color: {p.text_primary};
            border: 1px solid {p.accent_green};
        }}
        QComboBox::drop-down {{
            subcontrol-origin: padding;
            subcontrol-position: top right;
            width: 22px;
            border-left: 1px solid {p.border};
            background-color: {p.card_bg};
            border-top-right-radius: 6px;
            border-bottom-right-radius: 6px;
        }}
        QComboBox QAbstractItemView {{
            background-color: {p.panel_bg};
            color: {p.text_primary};
            border: 1px solid {p.accent_green};
            border-radius: 6px;
            padding: 4px;
            outline: 0;
            selection-background-color: {p.accent_green_soft};
            selection-color: {p.accent_green};
        }}
        QComboBox QAbstractItemView::item {{
            background-color: {p.panel_bg};
            color: {p.text_primary};
            padding: 6px 12px;
            min-height: 24px;
            border-radius: 4px;
        }}
        QComboBox QAbstractItemView::item:selected,
        QComboBox QAbstractItemView::item:hover {{
            background-color: {p.accent_green_soft};
            color: {p.accent_green};
        }}
        QPushButton {{
            background-color: {p.card_bg};
            color: {p.text_primary};
            border: 1px solid {p.border};
            border-radius: 6px;
            min-height: 24px;
            padding: 5px 12px;
            font-weight: bold;
            font-size: 12px;
        }}
        QPushButton:hover {{
            background-color: {p.card_hover_bg};
            border: 1px solid {p.accent_green};
        }}
        QPushButton:pressed {{
            background-color: {p.border};
            border: 1px solid {p.accent_green_pressed};
        }}
        QPushButton:focus {{
            border: 1px solid {p.accent_green};
        }}
        QPushButton:disabled {{
            color: {p.text_muted};
            border-color: {p.divider};
            background-color: {p.window_bg};
        }}
        QPushButton#BtnCompact {{
            min-height: 20px;
            padding: 3px 8px;
            font-size: 11px;
        }}
        QPushButton#BtnMint {{
            background-color: {p.accent_green};
            color: {p.accent_green_fg};
            border: 1px solid {p.accent_green};
        }}
        QPushButton#BtnMint:hover {{
            background-color: {p.accent_green_hover};
            color: {p.accent_green_fg};
            border-color: {p.accent_green_hover};
        }}
        QPushButton#BtnMint:pressed {{
            background-color: {p.accent_green_pressed};
            border-color: {p.accent_green_pressed};
        }}
        QPushButton#BtnPink {{
            background-color: {p.accent_pink};
            color: {p.accent_pink_fg};
            border: 1px solid {p.accent_pink};
        }}
        QPushButton#BtnPink:hover {{
            background-color: {p.accent_pink_hover};
            color: {p.accent_pink_fg};
            border-color: {p.accent_pink_hover};
        }}
        QPushButton#BtnPink:pressed {{
            background-color: {p.accent_pink_pressed};
            border-color: {p.accent_pink_pressed};
        }}
        QPushButton#BtnMintSoft {{
            background-color: {p.accent_green_soft};
            color: {p.accent_green};
            border: 1px solid {p.accent_green};
        }}
        QPushButton#BtnMintSoft:hover {{
            background-color: {p.accent_green};
            color: {p.accent_green_fg};
        }}
        QPushButton#BtnPinkSoft {{
            background-color: {p.accent_pink_soft};
            color: {p.accent_pink};
            border: 1px solid {p.accent_pink};
        }}
        QPushButton#BtnPinkSoft:hover {{
            background-color: {p.accent_pink};
            color: {p.accent_pink_fg};
        }}
        QCheckBox {{
            color: {p.text_primary};
            spacing: 7px;
            font-size: 12px;
            font-weight: bold;
            min-height: 24px;
        }}
        QCheckBox::indicator {{
            width: 16px;
            height: 16px;
            border: 1px solid {p.border};
            border-radius: 4px;
            background-color: {p.input_bg};
        }}
        QCheckBox::indicator:hover {{
            border-color: {p.accent_green};
        }}
        QCheckBox::indicator:checked {{
            background-color: {p.accent_green};
            border-color: {p.accent_green};
        }}
        QSlider::groove:horizontal {{
            border: none;
            height: 6px;
            background-color: {p.border};
            border-radius: 3px;
        }}
        QSlider::sub-page:horizontal {{
            background-color: {p.accent_green};
            border-radius: 3px;
        }}
        QSlider::handle:horizontal {{
            background-color: {p.accent_pink};
            border: 2px solid {p.panel_bg};
            width: 14px;
            margin: -5px 0;
            border-radius: 7px;
        }}
        QSlider::handle:horizontal:hover {{
            background-color: {p.accent_pink_hover};
            border-color: #FFFFFF;
        }}
        QProgressBar {{
            background-color: {p.input_bg};
            border: 1px solid {p.border};
            border-radius: 6px;
            text-align: center;
            color: {p.text_primary};
            font-size: 11px;
            font-weight: bold;
        }}
        QProgressBar::chunk {{
            background-color: {p.accent_green};
            border-radius: 5px;
        }}
        QScrollArea, QWidget#ScrollContainer, QWidget#TabPage {{
            border: none;
            background-color: {p.panel_bg};
        }}
        QLabel#PoseThumbBox {{
            background-color: {p.window_bg};
            border: 1px solid {p.border};
            border-radius: 6px;
        }}
        QLabel#StageViewportBox {{
            background-color: {p.window_bg};
            border: 1px solid {p.border};
            border-radius: 8px;
        }}
        QScrollBar:vertical {{
            background: {p.panel_bg};
            width: 8px;
            margin: 0px;
            border-radius: 4px;
        }}
        QScrollBar::handle:vertical {{
            background: {p.border};
            min-height: 24px;
            border-radius: 4px;
        }}
        QScrollBar::handle:vertical:hover {{
            background: {p.accent_pink};
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0px;
        }}
        QTabWidget::pane {{
            border: 1px solid {p.border};
            border-radius: 6px;
            background-color: {p.panel_bg};
            top: -1px;
        }}
        QTabBar::tab {{
            background-color: {p.card_bg};
            color: {p.text_secondary};
            border: 1px solid {p.border};
            padding: 6px 14px;
            margin-right: 4px;
            border-top-left-radius: 6px;
            border-top-right-radius: 6px;
            font-weight: bold;
            font-size: 12px;
        }}
        QTabBar::tab:hover {{
            color: {p.text_primary};
            background-color: {p.card_hover_bg};
        }}
        QTabBar::tab:selected {{
            background-color: {p.panel_bg};
            color: {p.accent_green};
            border-bottom: 2px solid {p.accent_pink};
        }}
        QTableWidget {{
            background-color: {p.panel_bg};
            alternate-background-color: {p.card_bg};
            color: {p.text_primary};
            border: 1px solid {p.border};
            border-radius: 6px;
            gridline-color: {p.divider};
            selection-background-color: {p.accent_pink_soft};
            selection-color: {p.accent_pink};
            font-size: 12px;
        }}
        QHeaderView::section {{
            background-color: {p.card_bg};
            color: {p.text_secondary};
            border: none;
            border-bottom: 1px solid {p.border};
            padding: 6px 8px;
            font-weight: bold;
            font-size: 11px;
        }}
        QSplitter::handle:horizontal {{
            background-color: {p.window_bg};
            width: 8px;
        }}
        QSplitter::handle:vertical {{
            background-color: {p.border};
            height: 6px;
            border-radius: 3px;
        }}
        QSplitter::handle:vertical:hover {{
            background-color: {p.accent_pink};
        }}
    """


# ==============================================================================
# 9. FLAT SQUARE FOLDER COVER GENERATOR & PIL/QPIXMAP THUMBNAIL ENGINE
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


def _blend_rgb(c1: Tuple[int, int, int], c2: Tuple[int, int, int], t: float) -> Tuple[int, int, int]:
    t = max(0.0, min(1.0, float(t)))
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * t)),
        int(round(c1[1] + (c2[1] - c1[1]) * t)),
        int(round(c1[2] + (c2[2] - c1[2]) * t)),
    )


def build_folder_cover_ppm_bytes(
    width: int = 88,
    height: int = 88,
    is_all_bucket: bool = False,
    is_dark: bool = False,
    card_bg_rgb: Optional[Tuple[int, int, int]] = None,
) -> bytes:
    """
    Pure-Python generator for the Flat Folder Icon (1:1 square `88x88`) in binary PPM (`P6`) format.
    Uses Primary Green `(16, 185, 129)` (`#10B981`) and Secondary Pink `(236, 72, 153)` (`#EC4899`)
    on a flat `#27272A` or `#F8FAFC` surface.
    """
    out = bytearray(f"P6\n{width} {height}\n255\n".encode("ascii"))
    outer_rgb = card_bg_rgb if card_bg_rgb is not None else ((39, 39, 42) if is_dark else (255, 255, 255))
    bg_rgb = (24, 24, 27) if is_dark else (248, 250, 252)

    mint_col = (16, 185, 129)
    pink_col = (236, 72, 153)

    back_col = mint_col if is_all_bucket else pink_col
    front_col = pink_col if is_all_bucket else mint_col

    fx0, fy0, fx1, fy1 = width * 0.16, height * 0.26, width * 0.84, height * 0.82
    tab_x0, tab_y0, tab_x1, tab_y1 = width * 0.16, height * 0.17, width * 0.46, height * 0.30
    flap_y0 = height * 0.38

    for y in range(height):
        for x in range(width):
            if not _in_rounded_rect(x, y, 0, 0, width - 1, height - 1, 8.0):
                out.extend(outer_rgb)
                continue
            r, g, b = bg_rgb
            if _in_rounded_rect(x, y, fx0, fy0, fx1, fy1, 5.0) or _in_rounded_rect(x, y, tab_x0, tab_y0, tab_x1, tab_y1, 4.0):
                r, g, b = back_col
            if _in_rounded_rect(x, y, fx0, flap_y0, fx1, fy1, 5.0):
                r, g, b = front_col
            out.extend((r, g, b))
    return bytes(out)


def _build_rounded_rect_arc_points(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    radius: float,
    arc_steps: int = 8,
) -> List[float]:
    r = max(0.0, min(radius, (x2 - x1) * 0.5, (y2 - y1) * 0.5))
    if r < 0.5:
        return [x1, y1, x2, y1, x2, y2, x1, y2]
    pts: List[float] = []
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


def compute_floating_glass_bar_layout(
    gx1: float,
    gy1: float,
    gx2: float,
    gy2: float,
) -> Dict[str, object]:
    """Computes non-overlapping layout coordinates for CH90..CH93 telemetry bars vs Menu Height badge."""
    badge_w = 104.0
    badge_h = 56.0
    badge_x2 = gx2 - 12.0
    badge_x1 = badge_x2 - badge_w
    badge_y2 = gy2 - 12.0
    badge_y1 = badge_y2 - badge_h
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


class CoverThumbnailEngine:
    """
    Loads original 1:1 square `cover.jpg` thumbnails (or flat `#10B981` / `#EC4899` folder icons)
    and caches both `PIL.Image` and PyQt `QPixmap` objects.
    """

    def __init__(self, thumb_width: int = 72, thumb_height: int = 72):
        self.thumb_width = thumb_width
        self.thumb_height = thumb_height
        self._pil_cache: Dict[str, "Image.Image"] = {}
        self._pixmap_cache: Dict[str, object] = {}

    def clear_cache(self) -> None:
        self._pil_cache.clear()
        self._pixmap_cache.clear()

    def _make_rounded_alpha_mask(self, width: int, height: int, radius: int = 8, alpha: float = 1.0) -> "Image.Image":
        w2, h2 = max(2, width * 2), max(2, height * 2)
        r2 = min(radius * 2, w2 // 2, h2 // 2)
        fill_val = max(0, min(255, int(round(255 * alpha))))
        mask = Image.new("L", (w2, h2), 0)
        mdraw = ImageDraw.Draw(mask)
        mdraw.rounded_rectangle((0, 0, w2 - 1, h2 - 1), radius=r2, fill=fill_val)
        return mask.resize((max(1, width), max(1, height)), Image.Resampling.LANCZOS)

    def render_custom_cover_rgba_with_disk_cache(
        self, cover_path: str, is_dark: bool = False
    ) -> Tuple[Optional["Image.Image"], Optional[str]]:
        w, h = self.thumb_width, self.thumb_height
        thumb_cache_path = GLOBAL_CACHE_MANAGER.get_cover_thumb_cache_filepath(cover_path, w, h, is_dark)
        if not HAS_PIL:
            return None, thumb_cache_path

        db_key = os.path.basename(thumb_cache_path) if thumb_cache_path else ""
        if db_key and HAS_POSE_THUMBNAILER and pose_thumb is not None:
            db_blob = pose_thumb.GLOBAL_POSE_DB.get_cover_thumbnail_blob(db_key, hint_path=cover_path)
            if db_blob:
                try:
                    with Image.open(io.BytesIO(db_blob)) as cached_im:
                        return cached_im.convert("RGBA").copy(), thumb_cache_path
                except Exception:
                    pass

        if thumb_cache_path and os.path.isfile(thumb_cache_path):
            try:
                with open(thumb_cache_path, "rb") as cf:
                    raw_b = cf.read()
                with Image.open(io.BytesIO(raw_b)) as cached_im:
                    loaded = cached_im.convert("RGBA").copy()
                if db_key and HAS_POSE_THUMBNAILER and pose_thumb is not None:
                    pose_thumb.GLOBAL_POSE_DB.put_cover_thumbnail_blob(db_key, cover_path, 0, w, h, is_dark, raw_b)
                return loaded, thumb_cache_path
            except Exception:
                pass

        try:
            with Image.open(cover_path) as img:
                src_rgba = img.convert("RGBA")
                if w == h:
                    final_rgba = src_rgba.resize((w, h), Image.Resampling.LANCZOS)
                else:
                    final_rgba = ImageOps.fit(src_rgba, (w, h), method=Image.Resampling.LANCZOS)
                mask = self._make_rounded_alpha_mask(w, h, radius=8)
                final_rgba.putalpha(mask)

                bio = io.BytesIO()
                final_rgba.save(bio, format="PNG")
                png_bytes = bio.getvalue()
                if db_key and HAS_POSE_THUMBNAILER and pose_thumb is not None:
                    pose_thumb.GLOBAL_POSE_DB.put_cover_thumbnail_blob(db_key, cover_path, 0, w, h, is_dark, png_bytes)
                if thumb_cache_path:
                    try:
                        tmp_png = f"{thumb_cache_path}.tmp.{threading.get_ident()}"
                        with open(tmp_png, "wb") as tf:
                            tf.write(png_bytes)
                        os.replace(tmp_png, thumb_cache_path)
                    except OSError:
                        pass
                return final_rgba, thumb_cache_path
        except Exception:
            return None, thumb_cache_path

    def build_flat_folder_pil(self, is_all_bucket: bool = False, is_dark: bool = True) -> Optional["Image.Image"]:
        if not HAS_PIL:
            return None
        w, h = self.thumb_width, self.thumb_height
        sw, sh = w * 2, h * 2
        bg_col = (24, 24, 27, 255) if is_dark else (248, 250, 252, 255)
        border_col = (63, 63, 70, 255) if is_dark else (226, 232, 240, 255)
        mint_col = (16, 185, 129, 255)
        pink_col = (236, 72, 153, 255)

        img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle((1, 1, sw - 2, sh - 2), radius=16, fill=bg_col, outline=border_col, width=2)

        fx0, fy0, fx1, fy1 = int(sw * 0.18), int(sh * 0.28), int(sw * 0.82), int(sh * 0.80)
        back_c = mint_col if is_all_bucket else pink_col
        front_c = pink_col if is_all_bucket else mint_col

        draw.rounded_rectangle((fx0, int(sh * 0.18), int(sw * 0.48), int(sh * 0.34)), radius=6, fill=back_c)
        draw.rounded_rectangle((fx0, fy0, fx1, fy1), radius=8, fill=back_c)
        draw.rounded_rectangle((fx0, int(sh * 0.40), fx1, fy1), radius=8, fill=front_c)
        return img.resize((w, h), Image.Resampling.LANCZOS)

    def get_category_pil_image(
        self,
        cat_info: CategoryInfo,
        is_dark: bool = True,
        width: Optional[int] = None,
        height: Optional[int] = None,
    ) -> Optional["Image.Image"]:
        if not HAS_PIL:
            return None
        w = int(width or self.thumb_width)
        h = int(height or self.thumb_height)
        orig_w, orig_h = self.thumb_width, self.thumb_height
        try:
            self.thumb_width, self.thumb_height = w, h
            if cat_info.has_custom_cover and cat_info.cover_path:
                mtime = 0.0
                try:
                    mtime = os.path.getmtime(cat_info.cover_path)
                except OSError:
                    pass
                key = f"cov_pil::{cat_info.cover_path}::{mtime}::{is_dark}::{w}x{h}"
                if key in self._pil_cache:
                    return self._pil_cache[key]
                pil_im, _ = self.render_custom_cover_rgba_with_disk_cache(cat_info.cover_path, is_dark=is_dark)
                if pil_im is not None:
                    self._pil_cache[key] = pil_im
                    return pil_im

            fb_key = f"folder_pil::{'all' if cat_info.is_all_bucket else 'cat'}::{is_dark}::{w}x{h}"
            if fb_key not in self._pil_cache:
                fb_im = self.build_flat_folder_pil(is_all_bucket=cat_info.is_all_bucket, is_dark=is_dark)
                if fb_im is not None:
                    self._pil_cache[fb_key] = fb_im
            return self._pil_cache.get(fb_key)
        finally:
            self.thumb_width, self.thumb_height = orig_w, orig_h

    def get_category_qpixmap(
        self,
        cat_info: CategoryInfo,
        is_dark: bool = True,
        width: int = 72,
        height: int = 72,
    ) -> Optional["QtGui.QPixmap"]:
        if not HAS_QT or not HAS_POSE_THUMBNAILER or pose_thumb is None:
            return None
        pil_im = self.get_category_pil_image(cat_info, is_dark=is_dark, width=width, height=height)
        if pil_im is None:
            return None
        return pose_thumb.pil_to_qpixmap(pil_im)


# ==============================================================================
# 10. PYQT MICRO-ANIMATIONS, TOAST FEEDBACK & POSE FINE-TUNING STUDIO
#     Implements `desktop-app-ui-standards-v2` Steps 3, 4 & 5:
#       - `AnimatedToggleSwitch`: 180ms `OutCubic` sliding pill switch
#       - `FloatingToastNotification`: 200ms slide+fade non-blocking toast banner
#       - `StatusFeedbackBar`: Persistent status bar with `#10B981`/`#EC4899`/`#EF4444` dot
#       - `animate_widget_fade_in` & `animate_progress_bar`: 180ms micro-animations
# ==============================================================================

def get_localized_tweak_tab_specs() -> List[Tuple[str, List[Tuple[int, str, str, float]]]]:
    sec_hn = _tr("studio.sec_head_neck", "👤 Head & Neck Gaze Direction")
    sec_lw = _tr("studio.sec_l_wrist", "✋ Left Wrist 3-Axis Angles")
    sec_rw = _tr("studio.sec_r_wrist", "🤚 Right Wrist 3-Axis Angles")
    sec_la = _tr("studio.sec_l_arm", "💪 Left Arm & Elbow")
    sec_ra = _tr("studio.sec_r_arm", "💪 Right Arm & Elbow")
    sec_tr = _tr("studio.sec_torso", "🧍 Spine & Chest Torso")
    sec_lg = _tr("studio.sec_legs", "🦵 Left & Right Legs")
    sec_rt = _tr("studio.sec_root", "🧭 Root Orientation & Height")
    return [
        (
            _tr("studio.tab_head_wrist", "👤 Head & Wrist Core Tune"),
            [
                (CH_HEAD_TURN, _tr("tweak.head_turn", "Head Turn L/R"), sec_hn, 45.0),
                (CH_HEAD_NOD, _tr("tweak.head_nod", "Head Nod D/U"), sec_hn, 40.0),
                (CH_HEAD_TILT, _tr("tweak.head_tilt", "Head Tilt L/R"), sec_hn, 40.0),
                (CH_NECK_TURN, "Neck Turn L/R", sec_hn, 35.0),
                (CH_NECK_NOD, "Neck Nod Down/Up", sec_hn, 35.0),
                (CH_NECK_TILT, "Neck Tilt L/R", sec_hn, 35.0),
                (CH_L_WRIST_DOWN_UP, _tr("tweak.l_wrist_du", "L Wrist Down-Up"), sec_lw, 60.0),
                (CH_L_WRIST_IN_OUT, _tr("tweak.l_wrist_io", "L Wrist In-Out"), sec_lw, 40.0),
                (CH_L_FOREARM_TWIST, _tr("tweak.l_forearm_tw", "L Forearm Twist"), sec_lw, 90.0),
                (CH_R_WRIST_DOWN_UP, _tr("tweak.r_wrist_du", "R Wrist Down-Up"), sec_rw, 60.0),
                (CH_R_WRIST_IN_OUT, _tr("tweak.r_wrist_io", "R Wrist In-Out"), sec_rw, 40.0),
                (CH_R_FOREARM_TWIST, _tr("tweak.r_forearm_tw", "R Forearm Twist"), sec_rw, 90.0),
            ],
        ),
        (
            _tr("studio.tab_arms", "💪 Elbows / Shoulders / Arms"),
            [
                (CH_L_ELBOW_STRETCH, "Left Forearm Stretch (Elbow)", sec_la, 80.0),
                (CH_L_ARM_DOWN_UP, "Left Arm Down-Up", sec_la, 90.0),
                (CH_L_ARM_FRONT_BACK, "Left Arm Front-Back", sec_la, 90.0),
                (CH_L_ARM_TWIST, "Left Arm Twist In-Out", sec_la, 90.0),
                (32, "Left Shoulder Down-Up", sec_la, 30.0),
                (33, "Left Shoulder Front-Back", sec_la, 30.0),
                (CH_R_ELBOW_STRETCH, "Right Forearm Stretch (Elbow)", sec_ra, 80.0),
                (CH_R_ARM_DOWN_UP, "Right Arm Down-Up", sec_ra, 90.0),
                (CH_R_ARM_FRONT_BACK, "Right Arm Front-Back", sec_ra, 90.0),
                (CH_R_ARM_TWIST, "Right Arm Twist In-Out", sec_ra, 90.0),
                (41, "Right Shoulder Down-Up", sec_ra, 30.0),
                (42, "Right Shoulder Front-Back", sec_ra, 30.0),
            ],
        ),
        (
            _tr("studio.tab_torso_legs", "🧍 Torso / Legs / Root"),
            [
                (4, "Chest Front-Back", sec_tr, 35.0),
                (5, "Chest Left-Right", sec_tr, 35.0),
                (6, "Chest Twist L/R", sec_tr, 35.0),
                (1, "Spine Front-Back", sec_tr, 35.0),
                (2, "Spine Left-Right", sec_tr, 35.0),
                (3, "Spine Twist L/R", sec_tr, 35.0),
                (16, "Left UpperLeg Front-Back", sec_lg, 80.0),
                (19, "Left LowerLeg Stretch (Knee)", sec_lg, 80.0),
                (24, "Right UpperLeg Front-Back", sec_lg, 80.0),
                (27, "Right LowerLeg Stretch (Knee)", sec_lg, 80.0),
                (CHANNEL_ROOT_YAW, _tr("bottom.root_yaw", "CH92 Root Yaw"), sec_rt, 180.0),
                (CHANNEL_ROOT_PITCH, _tr("bottom.root_pitch", "CH90 Root Pitch"), sec_rt, 180.0),
                (CHANNEL_ROOT_ROLL, _tr("bottom.root_roll", "CH91 Root Roll"), sec_rt, 180.0),
                (CHANNEL_ROOT_HEIGHT, _tr("bottom.root_height", "CH93 Root Height"), sec_rt, 100.0),
            ],
        ),
    ]


TWEAK_TAB_SPECS = get_localized_tweak_tab_specs()


def _elide_label_text(text: str, max_chars: int = 24) -> str:
    if len(text) <= max_chars:
        return text
    return text[: max(1, max_chars - 1)] + "…"


def _repolish_widget(widget) -> None:
    """Fast per-widget QSS style refresh (<0.1ms) without re-parsing the root QMainWindow stylesheet."""
    if widget is None:
        return
    try:
        st = widget.style()
        if st is not None:
            st.unpolish(widget)
            st.polish(widget)
        widget.update()
    except Exception:
        pass


def _apply_pointing_hand_cursors(root_widget) -> None:
    """Assigns `Qt.CursorShape.PointingHandCursor` to all interactive child controls (`desktop-app-ui-standards-v2`)."""
    if not HAS_QT or root_widget is None:
        return
    try:
        cur_shape = (
            QtCore.Qt.CursorShape.PointingHandCursor
            if hasattr(QtCore.Qt, "CursorShape")
            else QtCore.Qt.PointingHandCursor
        )
        for cls in (QtWidgets.QPushButton, QtWidgets.QCheckBox, QtWidgets.QComboBox, QtWidgets.QTabBar):
            for child in root_widget.findChildren(cls):
                child.setCursor(cur_shape)
    except Exception:
        pass


def animate_widget_fade_in(widget, duration_ms: int = 180) -> None:
    """
    Subtle `180ms` `OutCubic` opacity transition when switching tabs or opening panels
    (`desktop-app-ui-standards-v2` Step 4: Tasteful Micro-Animations).
    """
    if not HAS_QT or widget is None or not hasattr(QtWidgets, "QGraphicsOpacityEffect"):
        return
    try:
        effect = QtWidgets.QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
        anim = QtCore.QPropertyAnimation(effect, b"opacity", widget)
        anim.setDuration(max(80, min(240, int(duration_ms))))
        anim.setStartValue(0.45)
        anim.setEndValue(1.0)
        if hasattr(QtCore, "QEasingCurve"):
            curve = (
                QtCore.QEasingCurve.Type.OutCubic
                if hasattr(QtCore.QEasingCurve, "Type")
                else QtCore.QEasingCurve.OutCubic
            )
            anim.setEasingCurve(curve)
        anim.finished.connect(lambda: widget.setGraphicsEffect(None))
        anim.start()
        widget._active_fade_anim = anim
    except Exception:
        pass


def animate_progress_bar(bar: "QtWidgets.QProgressBar", target_val: int, duration_ms: int = 170) -> None:
    """Smooth `170ms` `InOutQuad` interpolation for progress bars (`desktop-app-ui-standards-v2` Step 4)."""
    if not HAS_QT or bar is None:
        return
    target_val = max(bar.minimum(), min(bar.maximum(), int(target_val)))
    cur_val = bar.value()
    if abs(target_val - cur_val) <= 1 or not hasattr(QtCore, "QVariantAnimation"):
        bar.setValue(target_val)
        return
    try:
        prev_anim = getattr(bar, "_val_anim", None)
        if prev_anim is not None:
            prev_anim.stop()
        anim = QtCore.QVariantAnimation(bar)
        anim.setDuration(max(60, min(240, int(duration_ms))))
        anim.setStartValue(cur_val)
        anim.setEndValue(target_val)
        if hasattr(QtCore, "QEasingCurve"):
            curve = (
                QtCore.QEasingCurve.Type.InOutQuad
                if hasattr(QtCore.QEasingCurve, "Type")
                else QtCore.QEasingCurve.InOutQuad
            )
            anim.setEasingCurve(curve)
        anim.valueChanged.connect(lambda v: bar.setValue(int(v)))
        anim.start()
        bar._val_anim = anim
    except Exception:
        bar.setValue(target_val)


class _AsyncStageRenderWorker:
    """
    Non-blocking Background Real-Time 3D Stage Renderer Worker:
    Uses a 1-slot latest-request mailbox (`_pending_job`) so clicking a pose card, hovering,
    or dragging sliders/camera returns in <0.02ms on the PyQt GUI thread while the background
    thread renders the 100% watertight 64-bit Z-buffer VRM mesh and posts the latest frame.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._event = threading.Event()
        self._pending_job: Optional[Dict[str, Any]] = None
        self._completed_result: Optional[Dict[str, Any]] = None
        self._stopped = False
        self._thread = threading.Thread(
            target=self._run_loop,
            name="MinitoAsync3DStageWorker",
            daemon=True,
        )
        self._thread.start()

    def submit_job(self, job: Dict[str, Any]) -> None:
        with self._lock:
            self._pending_job = job
        self._event.set()

    def pop_completed_result(self) -> Optional[Dict[str, Any]]:
        with self._lock:
            res = self._completed_result
            self._completed_result = None
            return res

    def _run_loop(self) -> None:
        while not self._stopped:
            self._event.wait(timeout=0.25)
            self._event.clear()
            while not self._stopped:
                with self._lock:
                    job = self._pending_job
                    self._pending_job = None
                if job is None:
                    break
                try:
                    rt_eng = job["rt_eng"]
                    pil_im, elapsed_ms = rt_eng.render_realtime_frame(
                        job["channels"],
                        preset_key=job["preset_key"],
                        out_w=job["out_w"],
                        out_h=job["out_h"],
                        is_dark=job["is_dark"],
                        yaw_offset_deg=job["yaw_deg"],
                        pitch_offset_deg=job["pitch_deg"],
                        zoom=job["zoom"],
                        mirror_view=bool(job.get("mirror_view", False)),
                    )
                    with self._lock:
                        self._completed_result = {
                            "pil_im": pil_im,
                            "elapsed_ms": elapsed_ms,
                            "preset_key": job["preset_key"],
                            "pose_name": job["pose_name"],
                            "off_cnt": job["off_cnt"],
                            "yaw_deg": job["yaw_deg"],
                            "state_sig": job["state_sig"],
                        }
                except Exception:
                    pass


if HAS_QT:

    class AnimatedToggleSwitch(QtWidgets.QCheckBox):
        """
        Modern Flat Animated Pill Toggle Switch (`desktop-app-ui-standards-v2` Step 4):
          - Subclasses `QCheckBox` so `isChecked()`, `setChecked()`, `toggled`, and `setText()`
            remain 100% compatible with standard Qt checkboxes.
          - Animates the thumb position (`0.0 -> 1.0`) over `180ms` with `QEasingCurve.Type.OutCubic`
            and smoothly interpolates track colors between neutral surface and `#10B981` Green
            (or `#EC4899` Pink when `accent="pink"`).
        """

        def __init__(
            self,
            text: str = "",
            palette_fn: Optional[Callable[[], FlatThemePalette]] = None,
            accent: str = "green",
            parent=None,
        ):
            super().__init__(text, parent)
            self._palette_fn = palette_fn or (lambda: DARK_THEME_PALETTE)
            self._accent = accent
            self._thumb_pos: float = 1.0 if self.isChecked() else 0.0
            self._anim: Optional[QtCore.QVariantAnimation] = None
            self.setMinimumHeight(28)
            self.setCursor(
                QtCore.Qt.CursorShape.PointingHandCursor
                if hasattr(QtCore.Qt, "CursorShape")
                else QtCore.Qt.PointingHandCursor
            )
            if hasattr(QtCore, "QVariantAnimation"):
                self._anim = QtCore.QVariantAnimation(self)
                self._anim.setDuration(180)
                if hasattr(QtCore, "QEasingCurve"):
                    curve = (
                        QtCore.QEasingCurve.Type.OutCubic
                        if hasattr(QtCore.QEasingCurve, "Type")
                        else QtCore.QEasingCurve.OutCubic
                    )
                    self._anim.setEasingCurve(curve)
                self._anim.valueChanged.connect(self._on_anim_step)
            self.toggled.connect(self._start_toggle_anim)

        def _on_anim_step(self, val) -> None:
            self._thumb_pos = float(val)
            self.update()

        def _start_toggle_anim(self, checked: bool) -> None:
            target = 1.0 if checked else 0.0
            if self._anim is not None:
                self._anim.stop()
                self._anim.setStartValue(self._thumb_pos)
                self._anim.setEndValue(target)
                self._anim.start()
            else:
                self._thumb_pos = target
                self.update()

        def setChecked(self, checked: bool) -> None:
            super().setChecked(checked)
            self._thumb_pos = 1.0 if self.isChecked() else 0.0
            self.update()

        def sizeHint(self) -> "QtCore.QSize":
            fm = self.fontMetrics()
            txt_w = fm.horizontalAdvance(self.text()) if hasattr(fm, "horizontalAdvance") else fm.width(self.text())
            return QtCore.QSize(44 + txt_w + 12, max(28, fm.height() + 8))

        def hitButton(self, pos) -> bool:
            return self.rect().contains(pos)

        def paintEvent(self, _event) -> None:
            p = self._palette_fn()
            painter = QtGui.QPainter(self)
            hint = (
                QtGui.QPainter.RenderHint.Antialiasing
                if hasattr(QtGui.QPainter, "RenderHint")
                else QtGui.QPainter.Antialiasing
            )
            painter.setRenderHint(hint, True)

            track_w, track_h = 34, 18
            track_x = 2
            track_y = max(2, (self.height() - track_h) // 2)

            off_rgb = _hex_to_rgb(p.border)
            on_hex = p.accent_pink if self._accent == "pink" else p.accent_green
            on_rgb = _hex_to_rgb(on_hex)
            cur_rgb = _blend_rgb(off_rgb, on_rgb, self._thumb_pos)

            painter.setPen(QtCore.Qt.PenStyle.NoPen if hasattr(QtCore.Qt, "PenStyle") else QtCore.Qt.NoPen)
            painter.setBrush(QtGui.QBrush(QtGui.QColor(*cur_rgb)))
            painter.drawRoundedRect(track_x, track_y, track_w, track_h, 9, 9)

            thumb_d = 14
            thumb_x = track_x + 2 + int(round(self._thumb_pos * (track_w - thumb_d - 4)))
            thumb_y = track_y + (track_h - thumb_d) // 2
            painter.setBrush(QtGui.QBrush(QtGui.QColor("#FFFFFF")))
            painter.drawEllipse(thumb_x, thumb_y, thumb_d, thumb_d)

            painter.setPen(QtGui.QPen(QtGui.QColor(p.text_primary)))
            f = self.font()
            f.setBold(True)
            painter.setFont(f)
            align_vc = (
                QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft
                if hasattr(QtCore.Qt, "AlignmentFlag")
                else (QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft)
            )
            text_rect = QtCore.QRect(track_x + track_w + 8, 0, max(10, self.width() - track_w - 12), self.height())
            painter.drawText(text_rect, align_vc, self.text())
            painter.end()


    class StatusFeedbackBar(QtWidgets.QFrame):
        """
        Persistent Status Bar / Status Pill (`desktop-app-ui-standards-v2` Step 5 - Channel 1):
        Displays a colored status dot (`#10B981` Green for Ready/Active/OK, `#EC4899` Pink for
        Working/Tuning/Highlight, `#EF4444` Red for Error), a state badge, a timestamped localized
        action message, and the live OSC target summary pill.
        """

        def __init__(self, palette_fn: Callable[[], FlatThemePalette], parent=None):
            super().__init__(parent)
            self.palette_fn = palette_fn
            self.setObjectName("StatusFooterBar")
            self.setFixedHeight(36)

            row = QtWidgets.QHBoxLayout(self)
            row.setContentsMargins(14, 4, 14, 4)
            row.setSpacing(10)

            self.dot_lbl = QtWidgets.QLabel("●")
            self.dot_lbl.setStyleSheet("color: #10B981; font-size: 14px; font-weight: bold;")
            row.addWidget(self.dot_lbl, 0)

            self.state_badge = QtWidgets.QLabel(_tr("status.state_ready", "READY"))
            self.state_badge.setObjectName("MintTag")
            row.addWidget(self.state_badge, 0)

            self.msg_lbl = QtWidgets.QLabel(_tr("status.initial_ready", "UI-Beta Interface Ready"))
            self.msg_lbl.setObjectName("SecondaryText")
            row.addWidget(self.msg_lbl, 1)

            self.target_pill = QtWidgets.QLabel("OSC 127.0.0.1:9000 · TDM 2-Bus")
            self.target_pill.setObjectName("PinkTag")
            row.addWidget(self.target_pill, 0)

        def set_status(self, message: str, state: str = "ok") -> None:
            stamp = time.strftime("%H:%M:%S")
            state_norm = str(state).lower()
            if state_norm in ("error", "err", "fail"):
                dot_col = "#EF4444"
                badge_txt = _tr("status.state_error", "ERROR")
                badge_obj = "ErrorTag"
            elif state_norm in ("working", "tuning", "pink", "highlight"):
                dot_col = "#EC4899"
                badge_txt = _tr("status.state_working", "WORKING")
                badge_obj = "PinkTag"
            elif state_norm in ("active", "streaming"):
                dot_col = "#10B981"
                badge_txt = _tr("status.state_active", "STREAMING")
                badge_obj = "MintTag"
            else:
                dot_col = "#10B981"
                badge_txt = _tr("status.state_ready", "READY")
                badge_obj = "MintTag"

            self.dot_lbl.setStyleSheet(f"color: {dot_col}; font-size: 14px; font-weight: bold;")
            self.state_badge.setText(badge_txt)
            self.state_badge.setObjectName(badge_obj)
            _repolish_widget(self.state_badge)
            self.msg_lbl.setText(f"[{stamp}] {message}")

        def set_target_summary(self, ip: str, port: int, use_tdm: bool, buses: int) -> None:
            mode_str = f"TDM {buses}B" if use_tdm else "Direct 93ch"
            self.target_pill.setText(_tr("status.target_pill_fmt", "OSC {ip}:{port} · {mode}", ip=ip, port=port, mode=mode_str))


    class FloatingToastNotification(QtWidgets.QFrame):
        """
        Non-Blocking Floating Toast Banner (`desktop-app-ui-standards-v2` Step 4 & Step 5 - Channel 2):
          - Slides in and fades in (`200ms` `OutCubic`) at the top-right of the host window.
          - Displays a colored accent dot (`#10B981` Green, `#EC4899` Pink, `#EF4444` Red) + localized message.
          - Auto-dismisses after `2600ms` without blocking any user interaction.
        """

        def __init__(self, parent_win: "QtWidgets.QWidget", palette_fn: Callable[[], FlatThemePalette]):
            super().__init__(parent_win)
            self.parent_win = parent_win
            self.palette_fn = palette_fn
            self.setObjectName("FloatingToastCard")
            self.setFixedHeight(42)
            self.setMinimumWidth(280)
            self.setMaximumWidth(520)
            self.hide()

            row = QtWidgets.QHBoxLayout(self)
            row.setContentsMargins(14, 6, 14, 6)
            row.setSpacing(10)

            self.dot_lbl = QtWidgets.QLabel("●")
            self.dot_lbl.setStyleSheet("color: #10B981; font-size: 14px; font-weight: bold;")
            row.addWidget(self.dot_lbl, 0)

            self.text_lbl = QtWidgets.QLabel("")
            self.text_lbl.setStyleSheet("font-weight: bold; font-size: 12px;")
            row.addWidget(self.text_lbl, 1)

            self._dismiss_timer = QtCore.QTimer(self)
            self._dismiss_timer.setSingleShot(True)
            self._dismiss_timer.timeout.connect(self.hide)
            self._pos_anim: Optional[QtCore.QPropertyAnimation] = None

        def show_toast(self, message: str, state: str = "ok", duration_ms: int = 2600) -> None:
            p = self.palette_fn()
            state_norm = str(state).lower()
            if state_norm in ("error", "err", "fail"):
                accent_hex = p.status_error
            elif state_norm in ("working", "tuning", "pink", "highlight"):
                accent_hex = p.accent_pink
            else:
                accent_hex = p.accent_green

            self.dot_lbl.setStyleSheet(f"color: {accent_hex}; font-size: 14px; font-weight: bold;")
            self.setStyleSheet(f"""
                QFrame#FloatingToastCard {{
                    background-color: {p.panel_bg};
                    border: 1px solid {accent_hex};
                    border-left: 4px solid {accent_hex};
                    border-radius: 8px;
                }}
            """)
            self.text_lbl.setText(_elide_label_text(message, 58))
            self.adjustSize()
            w = max(290, min(520, self.sizeHint().width() + 24))
            self.setFixedWidth(w)

            pw = self.parent_win.width() if self.parent_win is not None else 1280
            ph = self.parent_win.height() if self.parent_win is not None else 880
            target_x = max(16, pw - w - 28)
            start_y = max(72, ph - 172)
            end_y = max(72, ph - 186)

            self.move(target_x, end_y)
            self.show()
            self.raise_()

            if hasattr(QtCore, "QPropertyAnimation"):
                try:
                    if self._pos_anim is not None:
                        self._pos_anim.stop()
                    self._pos_anim = QtCore.QPropertyAnimation(self, b"pos", self)
                    self._pos_anim.setDuration(190)
                    self._pos_anim.setStartValue(QtCore.QPoint(target_x, start_y))
                    self._pos_anim.setEndValue(QtCore.QPoint(target_x, end_y))
                    if hasattr(QtCore, "QEasingCurve"):
                        curve = (
                            QtCore.QEasingCurve.Type.OutCubic
                            if hasattr(QtCore.QEasingCurve, "Type")
                            else QtCore.QEasingCurve.OutCubic
                        )
                        self._pos_anim.setEasingCurve(curve)
                    self._pos_anim.start()
                except Exception:
                    pass

            self._dismiss_timer.start(max(1200, int(duration_ms)))


    class ResponsivePoseScrollArea(QtWidgets.QScrollArea):
        """
        Responsive Pose Gallery ScrollArea:
        Automatically notifies `on_width_changed` when the viewport width changes so the
        pose grid dynamically increases or decreases column count (`1..6+ cols`) to fill horizontal space!
        """

        def __init__(self, on_width_changed: Callable[[int], None], parent=None):
            super().__init__(parent)
            self.on_width_changed = on_width_changed
            self._last_reported_w: int = -1

        def resizeEvent(self, event) -> None:
            super().resizeEvent(event)
            vw = self.width()
            if hasattr(self, "viewport"):
                vp = self.viewport()
                if vp is not None and hasattr(vp, "width") and vp.width() > 60:
                    vw = vp.width()
            if vw > 60 and abs(vw - self._last_reported_w) >= 12:
                self._last_reported_w = vw
                self.on_width_changed(vw)


    class RealtimeStageLabelWidget(QtWidgets.QLabel):
        """
        Interactive Real-Time 3D Stage Viewport:
          - Expands dynamically with splitter drag & drawer collapse (`resizeEvent`)
          - Left-drag: 360° Orbit Camera (`yaw_offset_deg`, `pitch_offset_deg`)
          - Mouse wheel: Zoom (`0.50x .. 3.00x`)
          - Double-click: Reset camera to default front view
        """

        def __init__(
            self,
            on_camera_changed: Callable[[float, float, float], None],
            on_reset_camera: Callable[[], None],
            on_stage_resized: Optional[Callable[[int, int], None]] = None,
            parent=None,
        ):
            super().__init__(parent)
            self.on_camera_changed = on_camera_changed
            self.on_reset_camera = on_reset_camera
            self.on_stage_resized = on_stage_resized
            self.yaw_deg: float = 0.0
            self.pitch_deg: float = 0.0
            self.zoom: float = 1.0
            self._drag_last_pos = None
            self._last_size: Tuple[int, int] = (0, 0)
            self.setObjectName("StageViewportBox")
            if hasattr(QtWidgets, "QSizePolicy") and hasattr(QtWidgets.QSizePolicy, "Policy"):
                sp_exp = QtWidgets.QSizePolicy.Policy.Expanding
                self.setSizePolicy(sp_exp, sp_exp)
            self.setCursor(
                QtCore.Qt.CursorShape.OpenHandCursor
                if hasattr(QtCore.Qt, "CursorShape")
                else QtCore.Qt.OpenHandCursor
            )

        def resizeEvent(self, event) -> None:
            super().resizeEvent(event)
            w, h = self.width(), self.height()
            if w > 120 and h > 100:
                lw, lh = self._last_size
                if abs(w - lw) >= 10 or abs(h - lh) >= 10:
                    self._last_size = (w, h)
                    if self.on_stage_resized is not None:
                        self.on_stage_resized(w, h)

        def mousePressEvent(self, event) -> None:
            self._drag_last_pos = event.pos()
            self.setCursor(
                QtCore.Qt.CursorShape.ClosedHandCursor
                if hasattr(QtCore.Qt, "CursorShape")
                else QtCore.Qt.ClosedHandCursor
            )

        def mouseMoveEvent(self, event) -> None:
            if self._drag_last_pos is None:
                return
            dx = float(event.pos().x() - self._drag_last_pos.x())
            dy = float(event.pos().y() - self._drag_last_pos.y())
            self._drag_last_pos = event.pos()
            self.yaw_deg = ((self.yaw_deg + dx * 0.85 + 180.0) % 360.0) - 180.0
            self.pitch_deg = max(-60.0, min(60.0, self.pitch_deg + dy * 0.65))
            self.on_camera_changed(self.yaw_deg, self.pitch_deg, self.zoom)

        def mouseReleaseEvent(self, _event) -> None:
            self._drag_last_pos = None
            self.setCursor(
                QtCore.Qt.CursorShape.OpenHandCursor
                if hasattr(QtCore.Qt, "CursorShape")
                else QtCore.Qt.OpenHandCursor
            )

        def wheelEvent(self, event) -> None:
            delta = event.angleDelta().y() if hasattr(event, "angleDelta") else 0
            step = 0.10 if delta > 0 else -0.10
            self.zoom = max(0.50, min(2.50, round(self.zoom + step, 2)))
            self.on_camera_changed(self.yaw_deg, self.pitch_deg, self.zoom)

        def mouseDoubleClickEvent(self, _event) -> None:
            self.yaw_deg = 0.0
            self.pitch_deg = 0.0
            self.zoom = 1.0
            self.on_reset_camera()


    class PullUpDrawerHandleBar(QtWidgets.QFrame):
        """
        Interactive Pull-Up / Push-Down Drawer Handle Bar:
        Supports both clicking the tab/toggle buttons AND dragging vertically.
        """

        def __init__(
            self,
            on_pull_up: Callable[[], None],
            on_push_down: Callable[[], None],
            on_toggle: Callable[[], None],
            parent=None,
        ):
            super().__init__(parent)
            self.on_pull_up = on_pull_up
            self.on_push_down = on_push_down
            self.on_toggle = on_toggle
            self._press_y: Optional[int] = None
            self._drag_triggered: bool = False
            self.setObjectName("SubtleBox")
            self.setCursor(
                QtCore.Qt.CursorShape.PointingHandCursor
                if hasattr(QtCore.Qt, "CursorShape")
                else QtCore.Qt.PointingHandCursor
            )

        def mousePressEvent(self, event) -> None:
            self._press_y = event.pos().y()
            self._drag_triggered = False
            super().mousePressEvent(event)

        def mouseMoveEvent(self, event) -> None:
            if self._press_y is not None and not self._drag_triggered:
                dy = event.pos().y() - self._press_y
                if dy < -10:
                    self._drag_triggered = True
                    self.on_pull_up()
                elif dy > 10:
                    self._drag_triggered = True
                    self.on_push_down()
            super().mouseMoveEvent(event)

        def mouseReleaseEvent(self, event) -> None:
            if self._press_y is not None and not self._drag_triggered:
                dy = abs(event.pos().y() - self._press_y)
                if dy <= 6:
                    self.on_toggle()
            self._press_y = None
            self._drag_triggered = False
            super().mouseReleaseEvent(event)


    class HeadGimbalPadWidget(QtWidgets.QWidget):
        """
        Flat 2D XY Gimbal Pad with `#10B981` Green & `#EC4899` Pink crosshair.
        Drag anywhere to adjust Head Turn Left-Right (`CH15`) and Head Nod Down-Up (`CH13`).
        """

        def __init__(
            self,
            engine: TDMStreamEngine,
            on_changed: Callable[[], None],
            palette_fn: Callable[[], FlatThemePalette],
            size_px: int = 160,
            parent=None,
        ):
            super().__init__(parent)
            self.engine = engine
            self.on_changed = on_changed
            self.palette_fn = palette_fn
            self.setFixedSize(size_px, size_px)
            self.setCursor(
                QtCore.Qt.CursorShape.CrossCursor
                if hasattr(QtCore.Qt, "CursorShape")
                else QtCore.Qt.CrossCursor
            )

        def mousePressEvent(self, event) -> None:
            self._handle_pos(event.pos())

        def mouseMoveEvent(self, event) -> None:
            self._handle_pos(event.pos())

        def mouseDoubleClickEvent(self, _event) -> None:
            self.engine.reset_channel_offsets(list(HEAD_TWEAK_CHANNEL_IDS), transmit_now=True)
            self.update()
            self.on_changed()

        def _handle_pos(self, pos) -> None:
            w = float(self.width())
            h = float(self.height())
            pad = 14.0
            usable_w = max(10.0, w - 2.0 * pad)
            usable_h = max(10.0, h - 2.0 * pad)
            nx = max(-1.0, min(1.0, ((float(pos.x()) - pad) / usable_w) * 2.0 - 1.0))
            ny = max(-1.0, min(1.0, 1.0 - ((float(pos.y()) - pad) / usable_h) * 2.0))
            self.engine.set_head_direction_offsets(turn_lr=nx, nod_du=ny, transmit_now=True)
            self.update()
            self.on_changed()

        def paintEvent(self, _event) -> None:
            p = self.palette_fn()
            painter = QtGui.QPainter(self)
            hint = (
                QtGui.QPainter.RenderHint.Antialiasing
                if hasattr(QtGui.QPainter, "RenderHint")
                else QtGui.QPainter.Antialiasing
            )
            painter.setRenderHint(hint, True)

            w = self.width()
            h = self.height()
            mid_x = w * 0.5
            mid_y = h * 0.5
            pad = 14.0
            half_u = (w - 2.0 * pad) * 0.5

            painter.setPen(QtGui.QPen(QtGui.QColor(p.border), 1))
            painter.setBrush(QtGui.QBrush(QtGui.QColor(p.input_bg)))
            painter.drawRoundedRect(1, 1, w - 2, h - 2, 6, 6)

            grid_pen = QtGui.QPen(QtGui.QColor(p.border), 1)
            painter.setPen(grid_pen)
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush if hasattr(QtCore.Qt, "BrushStyle") else QtCore.Qt.NoBrush)
            painter.drawEllipse(int(pad), int(pad), int(w - 2 * pad), int(h - 2 * pad))
            painter.drawLine(int(pad), int(mid_y), int(w - pad), int(mid_y))
            painter.drawLine(int(mid_x), int(pad), int(mid_x), int(h - pad))

            yaw = max(-1.0, min(1.0, self.engine.get_channel_offset(CH_HEAD_TURN)))
            pitch = max(-1.0, min(1.0, self.engine.get_channel_offset(CH_HEAD_NOD)))
            px = mid_x + yaw * half_u
            py = mid_y - pitch * half_u

            painter.setPen(QtGui.QPen(QtGui.QColor(p.accent_green), 2))
            painter.drawLine(int(mid_x), int(mid_y), int(px), int(py))

            painter.setPen(QtGui.QPen(QtGui.QColor("#FFFFFF"), 2))
            painter.setBrush(QtGui.QBrush(QtGui.QColor(p.accent_pink)))
            painter.drawEllipse(int(px - 6), int(py - 6), 12, 12)
            painter.end()


    class CategoryCardWidget(QtWidgets.QFrame):
        """
        Flat Category Row Card (8pt Grid):
        Uses a horizontal layout (`QHBoxLayout`) with the original 1:1 square `cover.jpg` (`68x68`)
        on the left and non-overlapping vertical text & flat `#10B981`/`#EC4899` tags on the right.
        """

        def __init__(
            self,
            idx: int,
            cat_info: CategoryInfo,
            is_selected: bool,
            pixmap: Optional["QtGui.QPixmap"],
            on_click: Callable[[int], None],
            parent=None,
        ):
            super().__init__(parent)
            self.idx = idx
            self.on_click = on_click
            self.setObjectName("CategoryCardSelected" if is_selected else "CategoryCard")
            self.setFixedHeight(88)
            self.setCursor(
                QtCore.Qt.CursorShape.PointingHandCursor
                if hasattr(QtCore.Qt, "CursorShape")
                else QtCore.Qt.PointingHandCursor
            )

            row = QtWidgets.QHBoxLayout(self)
            row.setContentsMargins(8, 8, 12, 8)
            row.setSpacing(12)

            img_lbl = QtWidgets.QLabel()
            img_lbl.setFixedSize(68, 68)
            if pixmap is not None:
                smooth_mode = (
                    QtCore.Qt.TransformationMode.SmoothTransformation
                    if hasattr(QtCore.Qt, "TransformationMode")
                    else QtCore.Qt.SmoothTransformation
                )
                aspect_mode = (
                    QtCore.Qt.AspectRatioMode.KeepAspectRatio
                    if hasattr(QtCore.Qt, "AspectRatioMode")
                    else QtCore.Qt.KeepAspectRatio
                )
                img_lbl.setPixmap(pixmap.scaled(68, 68, aspect_mode, smooth_mode))
            row.addWidget(img_lbl, 0)

            col = QtWidgets.QVBoxLayout()
            col.setContentsMargins(0, 2, 0, 2)
            col.setSpacing(6)

            title_lbl = QtWidgets.QLabel(_elide_label_text(cat_info.category_name, 22))
            title_lbl.setStyleSheet("font-weight: bold; font-size: 13px;")
            col.addWidget(title_lbl)

            badge_row = QtWidgets.QHBoxLayout()
            badge_row.setContentsMargins(0, 0, 0, 0)
            badge_row.setSpacing(6)

            cnt_tag = QtWidgets.QLabel(_tr("col1.card_count_fmt", "{count} poses", count=len(cat_info.entries)))
            cnt_tag.setObjectName("MintTag")
            badge_row.addWidget(cnt_tag, 0)

            src_tag = QtWidgets.QLabel(_tr("col1.card_cover_custom", "cover.jpg") if cat_info.has_custom_cover else _tr("col1.card_cover_square", "1:1 Square"))
            src_tag.setObjectName("PinkTag" if cat_info.has_custom_cover else "SecondaryText")
            badge_row.addWidget(src_tag, 0)
            badge_row.addStretch(1)

            col.addLayout(badge_row)
            col.addStretch(1)
            row.addLayout(col, 1)

        def mousePressEvent(self, _event) -> None:
            self.on_click(self.idx)


    class PoseCardWidget(QtWidgets.QFrame):
        """
        Flat 3D Pose Gallery Card (8pt Grid):
        Uses a vertical layout (`QVBoxLayout`) with the 3D VRM pose image at top and clean
        non-overlapping title/category rows below.
        """

        def __init__(
            self,
            idx: int,
            entry: PoseFileEntry,
            is_selected: bool,
            pixmap: Optional["QtGui.QPixmap"],
            thumb_w: int,
            thumb_h: int,
            on_click: Callable[[int], None],
            on_hover: Callable[[int], None],
            parent=None,
        ):
            super().__init__(parent)
            self.idx = idx
            self.entry = entry
            self.is_selected = is_selected
            self.has_pixmap = (pixmap is not None)
            self.on_click = on_click
            self.on_hover = on_hover
            self.setObjectName("PoseCardSelected" if is_selected else "PoseCard")
            self.setFixedSize(thumb_w + 16, thumb_h + 68)
            self.setCursor(
                QtCore.Qt.CursorShape.PointingHandCursor
                if hasattr(QtCore.Qt, "CursorShape")
                else QtCore.Qt.PointingHandCursor
            )

            col = QtWidgets.QVBoxLayout(self)
            col.setContentsMargins(8, 8, 8, 8)
            col.setSpacing(6)

            self.img_lbl = QtWidgets.QLabel()
            self.img_lbl.setObjectName("PoseThumbBox")
            self.img_lbl.setFixedSize(thumb_w, thumb_h)
            align_c = (
                QtCore.Qt.AlignmentFlag.AlignCenter
                if hasattr(QtCore.Qt, "AlignmentFlag")
                else QtCore.Qt.AlignCenter
            )
            self.img_lbl.setAlignment(align_c)
            if pixmap is not None:
                self.img_lbl.setPixmap(pixmap)
            else:
                self.img_lbl.setText(_tr("col2.card_queued", "⏳ 3D Preview Queued…"))
                self.img_lbl.setObjectName("MutedText")
            col.addWidget(self.img_lbl, 0)

            title_row = QtWidgets.QHBoxLayout()
            title_row.setContentsMargins(0, 0, 0, 0)
            title_row.setSpacing(6)

            self.idx_lbl = QtWidgets.QLabel(f"#{idx + 1:02d}")
            self.idx_lbl.setObjectName("PinkTag" if is_selected else "MintTag")
            title_row.addWidget(self.idx_lbl, 0)

            max_c = 15 if thumb_w <= 190 else 28
            self.name_lbl = QtWidgets.QLabel(_elide_label_text(entry.display_name, max_c))
            self.name_lbl.setStyleSheet("font-weight: bold; font-size: 12px;")
            title_row.addWidget(self.name_lbl, 1)
            col.addLayout(title_row)

            cat_lbl = QtWidgets.QLabel(f"📁 {_elide_label_text(entry.category, max_c + 4)}")
            cat_lbl.setObjectName("MutedText")
            col.addWidget(cat_lbl)

        def set_selected_state(self, is_selected: bool) -> None:
            if self.is_selected == is_selected:
                return
            self.is_selected = is_selected
            self.setObjectName("PoseCardSelected" if is_selected else "PoseCard")
            self.idx_lbl.setObjectName("PinkTag" if is_selected else "MintTag")
            _repolish_widget(self)
            _repolish_widget(self.idx_lbl)

        def set_thumbnail_pixmap(self, pixmap: "QtGui.QPixmap") -> None:
            if pixmap is not None:
                self.img_lbl.setPixmap(pixmap)
                self.img_lbl.setText("")
                self.has_pixmap = True

        def mousePressEvent(self, _event) -> None:
            self.on_click(self.idx)

        def enterEvent(self, _event) -> None:
            self.on_hover(self.idx)

        def leaveEvent(self, _event) -> None:
            self.on_hover(-1)


    class MinitoPoseTweakWindow(QtWidgets.QDialog):
        """
        Flat PyQt Pose Fine-Tuning Studio Dialog (`desktop-app-ui-standards-v2`):
        Provides a 2D XY Head Direction Gimbal Pad, 3-Tab sliders for Head/Wrists/Elbows/Torso/Root,
        Live 3D VRM Preview, Wrist Mirroring, `.anim` Export, AnimatedToggleSwitches, and Status Feedback!
        """

        def __init__(self, app: "MinitoOSCPoseApp"):
            super().__init__(app.win)
            self.app = app
            self.engine = app.engine
            self.setWindowTitle(_tr("studio.window_title", "Minito_OSCPOSE [UI-Beta] // Live Pose Fine-Tuning Studio"))
            self.resize(1060, 740)
            self.setMinimumSize(920, 640)

            self._suppress_cb = False
            self._slider_map: Dict[int, Tuple[QtWidgets.QSlider, QtWidgets.QLabel, float]] = {}
            self._last_preview_sig: Optional[int] = None

            self._build_ui()
            self.apply_palette(self.app.palette)
            self.sync_sliders_from_engine()
            self.show()

        def is_alive(self) -> bool:
            return not self.isHidden()

        def apply_palette(self, p: FlatThemePalette) -> None:
            self.setStyleSheet(build_flat_stylesheet(p))
            _apply_pointing_hand_cursors(self)

        def _build_ui(self) -> None:
            root = QtWidgets.QVBoxLayout(self)
            root.setContentsMargins(16, 16, 16, 16)
            root.setSpacing(12)

            hdr = QtWidgets.QFrame()
            hdr.setObjectName("FlatPanel")
            hdr_row = QtWidgets.QHBoxLayout(hdr)
            hdr_row.setContentsMargins(16, 12, 16, 12)
            hdr_row.setSpacing(12)

            badge = QtWidgets.QLabel(_tr("studio.badge", "MINITO // FINE-TUNE"))
            badge.setObjectName("BrandBadge")
            hdr_row.addWidget(badge, 0)

            title = QtWidgets.QLabel(_tr("studio.header_title", "Live Pose Fine-Tuning Studio — Adjust Head Gaze, Wrist Angles & Full-Body Joints"))
            title.setObjectName("SectionHeader")
            hdr_row.addWidget(title, 1)

            self.status_tag = QtWidgets.QLabel(_tr("studio.status_tag_fmt", "✦ Tweaked {count} axes (Live OSC Sync)", count=0))
            self.status_tag.setObjectName("MintTag")
            hdr_row.addWidget(self.status_tag, 0)

            root.addWidget(hdr)

            body = QtWidgets.QHBoxLayout()
            body.setSpacing(12)

            left_card = QtWidgets.QFrame()
            left_card.setObjectName("FlatPanel")
            left_card.setFixedWidth(324)
            left_col = QtWidgets.QVBoxLayout(left_card)
            left_col.setContentsMargins(16, 12, 16, 12)
            left_col.setSpacing(8)

            prv_lbl = QtWidgets.QLabel(_tr("studio.preview_title", "01 // 3D VRM Live Tweak Preview"))
            prv_lbl.setObjectName("SectionHeader")
            left_col.addWidget(prv_lbl)

            self.preview_img_lbl = QtWidgets.QLabel()
            self.preview_img_lbl.setFixedSize(288, 212)
            align_c = (
                QtCore.Qt.AlignmentFlag.AlignCenter
                if hasattr(QtCore.Qt, "AlignmentFlag")
                else QtCore.Qt.AlignCenter
            )
            self.preview_img_lbl.setAlignment(align_c)
            left_col.addWidget(self.preview_img_lbl)

            pad_hdr = QtWidgets.QHBoxLayout()
            pad_title = QtWidgets.QLabel(_tr("studio.gimbal_title", "02 // Head Direction 2D XY Gimbal Pad"))
            pad_title.setStyleSheet("font-weight: bold; font-size: 13px;")
            pad_hdr.addWidget(pad_title, 1)

            self.btn_head_zero = QtWidgets.QPushButton(_tr("studio.btn_center", "Center"))
            self.btn_head_zero.clicked.connect(self._reset_head_only)
            pad_hdr.addWidget(self.btn_head_zero, 0)
            left_col.addLayout(pad_hdr)

            pad_wrap = QtWidgets.QHBoxLayout()
            pad_wrap.addStretch(1)
            self.gimbal_pad = HeadGimbalPadWidget(
                engine=self.engine,
                on_changed=self._on_gimbal_changed,
                palette_fn=lambda: self.app.palette,
                size_px=172,
            )
            pad_wrap.addWidget(self.gimbal_pad)
            pad_wrap.addStretch(1)
            left_col.addLayout(pad_wrap)

            self.chk_coupled_neck = AnimatedToggleSwitch(
                _tr("tweak.chk_neck_coupled", "🔗 Coupled Neck Follow (45% Auto Follow)"),
                palette_fn=lambda: self.app.palette,
                accent="green",
            )
            self.chk_coupled_neck.setChecked(self.engine.coupled_head_neck)
            self.chk_coupled_neck.toggled.connect(self._on_coupled_neck_toggled)
            left_col.addWidget(self.chk_coupled_neck)

            self.chk_keep_switch = AnimatedToggleSwitch(
                _tr("studio.chk_keep_switch", "📌 Keep Tweak Offsets When Switching Poses"),
                palette_fn=lambda: self.app.palette,
                accent="pink",
            )
            self.chk_keep_switch.setChecked(self.engine.keep_offsets_on_pose_switch)
            self.chk_keep_switch.toggled.connect(self._on_keep_switch_toggled)
            left_col.addWidget(self.chk_keep_switch)

            left_col.addStretch(1)
            body.addWidget(left_card, 0)

            right_card = QtWidgets.QFrame()
            right_card.setObjectName("FlatPanel")
            right_col = QtWidgets.QVBoxLayout(right_card)
            right_col.setContentsMargins(16, 12, 16, 12)
            right_col.setSpacing(12)

            act_row = QtWidgets.QHBoxLayout()
            act_row.setSpacing(8)

            self.btn_rst_head = QtWidgets.QPushButton(_tr("tweak.btn_head_reset", "Reset Head"))
            self.btn_rst_head.clicked.connect(self._reset_head_only)
            act_row.addWidget(self.btn_rst_head)

            self.btn_rst_wrist = QtWidgets.QPushButton(_tr("tweak.btn_wrist_reset", "Reset Wrists"))
            self.btn_rst_wrist.clicked.connect(self._reset_wrists_only)
            act_row.addWidget(self.btn_rst_wrist)

            self.btn_mir_l2r = QtWidgets.QPushButton(_tr("tweak.btn_wrist_mirror_l2r", "🪞 Copy L -> R"))
            self.btn_mir_l2r.setObjectName("BtnMintSoft")
            self.btn_mir_l2r.clicked.connect(lambda: self._mirror_wrists("left"))
            act_row.addWidget(self.btn_mir_l2r)

            self.btn_mir_r2l = QtWidgets.QPushButton(_tr("tweak.btn_wrist_mirror_r2l", "🪞 Copy R -> L"))
            self.btn_mir_r2l.setObjectName("BtnMintSoft")
            self.btn_mir_r2l.clicked.connect(lambda: self._mirror_wrists("right"))
            act_row.addWidget(self.btn_mir_r2l)

            act_row.addStretch(1)

            self.btn_save_anim = QtWidgets.QPushButton(_tr("tweak.btn_save_anim", "💾 Export Tweaked .anim"))
            self.btn_save_anim.setObjectName("BtnMint")
            self.btn_save_anim.clicked.connect(self._save_tweaked_pose_as_anim)
            act_row.addWidget(self.btn_save_anim)

            self.btn_rst_all = QtWidgets.QPushButton(_tr("tweak.btn_reset_all", "🔄 Reset All Tweaks"))
            self.btn_rst_all.setObjectName("BtnPink")
            self.btn_rst_all.clicked.connect(self._reset_all_offsets)
            act_row.addWidget(self.btn_rst_all)

            right_col.addLayout(act_row)

            self.tabs = QtWidgets.QTabWidget()
            horiz_ori = (
                QtCore.Qt.Orientation.Horizontal
                if hasattr(QtCore.Qt, "Orientation")
                else QtCore.Qt.Horizontal
            )

            for tab_title, rows_spec in get_localized_tweak_tab_specs():
                scroll = QtWidgets.QScrollArea()
                scroll.setWidgetResizable(True)
                container = QtWidgets.QWidget()
                container.setObjectName("ScrollContainer")
                vbox = QtWidgets.QVBoxLayout(container)
                vbox.setContentsMargins(12, 12, 12, 12)
                vbox.setSpacing(8)

                last_sec = None
                for ch_id, ch_label, sec_name, deg_scale in rows_spec:
                    if sec_name != last_sec:
                        last_sec = sec_name
                        sec_lbl = QtWidgets.QLabel(sec_name)
                        sec_lbl.setObjectName("PinkTag")
                        vbox.addWidget(sec_lbl)

                    row_box = QtWidgets.QFrame()
                    row_box.setObjectName("SubtleBox")
                    row_box.setMinimumHeight(40)
                    r_lay = QtWidgets.QHBoxLayout(row_box)
                    r_lay.setContentsMargins(12, 6, 12, 6)
                    r_lay.setSpacing(8)

                    lbl = QtWidgets.QLabel(f"CH{ch_id:02d} · {ch_label}")
                    lbl.setFixedWidth(250)
                    r_lay.addWidget(lbl, 0)

                    slider = QtWidgets.QSlider(horiz_ori)
                    slider.setRange(-100, 100)
                    slider.setValue(0)
                    r_lay.addWidget(slider, 1)

                    val_lbl = QtWidgets.QLabel("+0.00 (0°)")
                    val_lbl.setObjectName("MintTag")
                    val_lbl.setFixedWidth(98)
                    r_lay.addWidget(val_lbl, 0)

                    btn_zero = QtWidgets.QPushButton("0")
                    btn_zero.setObjectName("BtnCompact")
                    btn_zero.setFixedWidth(36)
                    btn_zero.clicked.connect(lambda _checked=False, cid=ch_id: self._reset_single_channel(cid))
                    r_lay.addWidget(btn_zero, 0)

                    slider.valueChanged.connect(
                        lambda v, cid=ch_id, dsc=deg_scale: self._on_slider_changed(cid, v / 100.0, dsc)
                    )
                    self._slider_map[ch_id] = (slider, val_lbl, deg_scale)
                    vbox.addWidget(row_box)

                vbox.addStretch(1)
                scroll.setWidget(container)
                self.tabs.addTab(scroll, tab_title)

            self.tabs.currentChanged.connect(lambda idx: animate_widget_fade_in(self.tabs.widget(idx), 170))
            right_col.addWidget(self.tabs, 1)
            body.addWidget(right_card, 1)
            root.addLayout(body, 1)

            self.toast = FloatingToastNotification(self, lambda: self.app.palette)

        def _fmt_offset(self, ch_id: int, off: float, deg_scale: float) -> str:
            if ch_id == CHANNEL_ROOT_HEIGHT:
                return f"{off:+.2f} ({off * MAX_HEIGHT_OFFSET_METERS:+.2f}m)"
            return f"{off:+.2f} ({off * deg_scale:+.0f}°)"

        def sync_sliders_from_engine(self) -> None:
            self._suppress_cb = True
            try:
                for ch_id, (slider, val_lbl, deg_scale) in self._slider_map.items():
                    off = self.engine.get_channel_offset(ch_id)
                    slider.setValue(int(round(off * 100.0)))
                    val_lbl.setText(self._fmt_offset(ch_id, off, deg_scale))
                self.chk_coupled_neck.setChecked(self.engine.coupled_head_neck)
                self.chk_keep_switch.setChecked(self.engine.keep_offsets_on_pose_switch)
                cnt = self.engine.get_active_offset_count()
                self.status_tag.setText(_tr("studio.status_tag_fmt", "✦ Tweaked {count} axes (Live OSC Sync)", count=cnt))
                self.gimbal_pad.update()
                self._refresh_3d_preview()
            finally:
                self._suppress_cb = False

        def _on_slider_changed(self, ch_id: int, off_val: float, deg_scale: float) -> None:
            if self._suppress_cb:
                return
            clamped = self.engine.set_channel_offset(ch_id, off_val, transmit_now=True)
            if ch_id in self._slider_map:
                self._slider_map[ch_id][1].setText(self._fmt_offset(ch_id, clamped, deg_scale))
            cnt = self.engine.get_active_offset_count()
            self.status_tag.setText(_tr("studio.status_tag_fmt", "✦ Tweaked {count} axes (Live OSC Sync)", count=cnt))
            if ch_id in (CH_HEAD_TURN, CH_HEAD_NOD, CH_HEAD_TILT):
                self.gimbal_pad.update()
            self._refresh_3d_preview()
            self.app._on_external_tweak_updated()

        def _on_gimbal_changed(self) -> None:
            self.sync_sliders_from_engine()
            self.app._on_external_tweak_updated()

        def _refresh_3d_preview(self) -> None:
            if not HAS_POSE_THUMBNAILER or pose_thumb is None:
                return
            state_sig = hash((self.app.is_dark_mode, tuple((k, round(v, 3)) for k, v in sorted(self.engine.current_values.items()))))
            if self._last_preview_sig == state_sig:
                return
            self._last_preview_sig = state_sig
            try:
                pil_im = pose_thumb.GLOBAL_POSE_THUMB_SERVICE.renderer.render_pose_pil_image(
                    dict(self.engine.current_values),
                    width=288,
                    height=212,
                    is_dark=self.app.is_dark_mode,
                    corner_radius=8,
                    supersample_override=1,
                    yield_sleep=False,
                )
                pix = pose_thumb.pil_to_qpixmap(pil_im)
                if pix is not None:
                    self.preview_img_lbl.setPixmap(pix)
            except Exception:
                pass

        def _on_coupled_neck_toggled(self, checked: bool) -> None:
            if self._suppress_cb:
                return
            self.engine.coupled_head_neck = bool(checked)
            self.engine.evaluate_frame(self.engine.current_time)
            self.engine.transmit_current_state()
            self.sync_sliders_from_engine()
            self.app._on_external_tweak_updated()
            msg = _tr("status.neck_coupled_on", "Enabled 45% coupled Neck follow") if checked else _tr("status.neck_coupled_off", "Disabled coupled Neck follow")
            self.toast.show_toast(msg, state="ok")
            self.app.notify_user_action(msg, state="ok", toast=False)

        def _on_keep_switch_toggled(self, checked: bool) -> None:
            if self._suppress_cb:
                return
            self.engine.keep_offsets_on_pose_switch = bool(checked)
            msg = _tr("status.keep_offsets_on", "Enabled keeping fine-tune offsets") if checked else _tr("status.keep_offsets_off", "Offsets will auto-reset on pose switch")
            self.toast.show_toast(msg, state="working")
            self.app.notify_user_action(msg, state="working", toast=False)

        def _reset_single_channel(self, ch_id: int) -> None:
            self.engine.set_channel_offset(ch_id, 0.0, transmit_now=True)
            self.sync_sliders_from_engine()
            self.app._on_external_tweak_updated()
            msg = _tr("status.channel_reset_fmt", "Reset fine-tuning offset for channel CH{ch:02d}", ch=ch_id)
            self.toast.show_toast(msg, state="ok")
            self.app.notify_user_action(msg, state="ok", toast=False)

        def _reset_head_only(self) -> None:
            self.engine.reset_channel_offsets(list(HEAD_TWEAK_CHANNEL_IDS), transmit_now=True)
            self.sync_sliders_from_engine()
            self.app._on_external_tweak_updated()
            msg = _tr("status.head_reset", "Reset Head & Neck fine-tuning offsets to zero")
            self.toast.show_toast(msg, state="ok")
            self.app.notify_user_action(msg, state="ok", toast=False, btn=self.btn_rst_head, flash_text=_tr("flash.reset", "✓ Reset!"))

        def _reset_wrists_only(self) -> None:
            self.engine.reset_channel_offsets(list(WRIST_TWEAK_CHANNEL_IDS), transmit_now=True)
            self.sync_sliders_from_engine()
            self.app._on_external_tweak_updated()
            msg = _tr("status.wrist_reset", "Reset Left & Right Wrist fine-tuning offsets to zero")
            self.toast.show_toast(msg, state="ok")
            self.app.notify_user_action(msg, state="ok", toast=False, btn=self.btn_rst_wrist, flash_text=_tr("flash.reset", "✓ Reset!"))

        def _mirror_wrists(self, source_side: str) -> None:
            self.engine.mirror_wrist_offsets(source_side=source_side, transmit_now=True)
            self.sync_sliders_from_engine()
            self.app._on_external_tweak_updated()
            if source_side == "left":
                msg = _tr("status.wrist_mirrored_l2r", "Copied Left Wrist angles to Right Wrist")
                btn = self.btn_mir_l2r
            else:
                msg = _tr("status.wrist_mirrored_r2l", "Copied Right Wrist angles to Left Wrist")
                btn = self.btn_mir_r2l
            self.toast.show_toast(msg, state="working")
            self.app.notify_user_action(msg, state="working", toast=False, btn=btn, flash_text=_tr("flash.copied", "✓ Copied!"))

        def _reset_all_offsets(self) -> None:
            self.engine.reset_channel_offsets(None, transmit_now=True)
            self.sync_sliders_from_engine()
            self.app._on_external_tweak_updated()
            msg = _tr("status.all_tweaks_reset", "Reset all 93 channel fine-tuning offsets to zero")
            self.toast.show_toast(msg, state="ok")
            self.app.notify_user_action(msg, state="ok", toast=False, btn=self.btn_rst_all, flash_text=_tr("flash.reset", "✓ Reset!"))

        def _save_tweaked_pose_as_anim(self) -> None:
            self.app._save_tweaked_pose_dialog(parent_win=self)


# ==============================================================================
# 11. PYQT MAIN WINDOW (`MinitoOSCPoseApp`) — UI-BETA (`desktop-app-ui-standards-v2`)
#     - 60-30-10 Surface Elevation Palette (`#18181B`/`#27272A` Dark, `#F8FAFC`/`#FFFFFF` Light)
#     - Primary Green (`#10B981`) & Secondary Pink (`#EC4899`) Accents
#     - 8pt Grid Spacing (`16px` outer margins, `12px-16px` card padding, `34px-36px` control height)
#     - Tasteful Micro-Animations (`AnimatedToggleSwitch`, fade-in tab switch, smooth drawer/progress)
#     - Dual-Channel Action Feedback (`StatusFeedbackBar` + `FloatingToastNotification` + button flash)
# ==============================================================================

class MinitoOSCPoseApp:
    def __init__(self, qt_app: Optional["QtWidgets.QApplication"] = None):
        self.qt_app = qt_app
        self.osc_client = MinitoOSCClient("127.0.0.1", 9000)
        self.engine = TDMStreamEngine(self.osc_client)
        self.cover_engine = CoverThumbnailEngine(thumb_width=68, thumb_height=68)
        self.pose_gallery_mode: str = "grid"  # "grid" (multi-col 180x136) or "mega" (256x184)

        cfg = load_user_config()
        saved_theme = str(cfg.get("theme", "auto")).strip().lower()
        if saved_theme == "light":
            self.is_dark_mode = False
        elif saved_theme == "dark":
            self.is_dark_mode = True
        else:
            self.is_dark_mode = detect_system_dark_mode()
        self.theme_mode: str = "dark" if self.is_dark_mode else "light"
        self.palette: FlatThemePalette = DARK_THEME_PALETTE if self.is_dark_mode else LIGHT_THEME_PALETTE

        self.avaterpose_root = get_avaterpose_root_dir()
        self.categories_map: Dict[str, List[PoseFileEntry]] = {}
        self.all_category_infos: List[CategoryInfo] = []
        self.category_infos: List[CategoryInfo] = []
        self.selected_category_idx: int = 0
        self.selected_category_name: Optional[str] = None

        self.current_category_entries: List[PoseFileEntry] = []
        self.filtered_entries: List[PoseFileEntry] = []
        self.selected_pose_filepath: Optional[str] = None
        self.hovered_pose_idx: Optional[int] = None
        self.selected_muscle_group: str = "ALL"
        self.selected_tweak_ch_id: int = CH_HEAD_TURN
        self._suppress_ui_cb: bool = False
        self._live_stage_sig: Optional[int] = None
        self._pose_card_by_path: Dict[str, "PoseCardWidget"] = {}
        self._pose_card_list: List["PoseCardWidget"] = []
        self._current_pose_grid_cols: int = 2
        self._repr_channels_cache: Dict[str, Dict[int, float]] = {}

        # Real-Time 3D Stage State (100% Watertight 64-Bit Z-Buffer + Async Worker)
        self.rt_stage_enabled: bool = True
        self.rt_resolution_preset: str = "native"  # "ultra_crisp", "native", "balanced", "fast"
        self.rt_auto_downgrade: bool = False
        self.rt_mirror_view: bool = False          # False = 3rd-Person Front View, True = VRChat Mirror View
        self.rt_hover_preview: bool = False        # False = Always match active VRChat pose 1:1
        self.col3_drawer_expanded: bool = False    # Collapsed by default so 3D Stage is large and unobstructed!
        self.rt_cam_yaw_deg: float = 0.0
        self.rt_cam_pitch_deg: float = 0.0
        self.rt_cam_zoom: float = 1.0
        self.rt_last_frame_ms: float = 0.0
        self.rt_ema_fps: float = 60.0
        self._rt_slow_frame_streak: int = 0
        self._rt_preview_override_ch: Optional[Dict[int, float]] = None
        self._async_stage_worker: Optional[_AsyncStageRenderWorker] = _AsyncStageRenderWorker()
        self._tweak_window_ref: Optional["MinitoPoseTweakWindow"] = None
        self._inline_tweak_sliders: Dict[int, Tuple["QtWidgets.QSlider", "QtWidgets.QLabel", float]] = {}
        self._drawer_anim: Optional["QtCore.QVariantAnimation"] = None

        if not HAS_QT:
            self.win = None
            return

        self.win = QtWidgets.QMainWindow()
        self.win.setWindowTitle(_tr("app.window_title", "Minito_OSCPOSE [UI-Beta] · VRChat 93-Channel Pose Streaming & Fine-Tuning System"))
        self.win.resize(1380, 910)
        icon_path = resolve_application_icon_path()
        if icon_path and hasattr(QtGui, "QIcon") and hasattr(self.win, "setWindowIcon"):
            try:
                qicon = QtGui.QIcon(icon_path)
                self.win.setWindowIcon(qicon)
                if self.qt_app is not None and hasattr(self.qt_app, "setWindowIcon"):
                    self.qt_app.setWindowIcon(qicon)
            except Exception:
                pass
        self.win.setMinimumSize(1140, 780)

        self._build_qt_main_ui()
        self._apply_theme_palette()
        self._rescan_avaterpose_folder()
        self.engine.evaluate_frame(0.0)
        self._refresh_channel_table()
        self.engine.start_background_loop()

        self.notify_user_action(
            _tr("status.initial_ready", "UI-Beta Interface Ready · 60-30-10 Flat Elevation & Live Action Feedback Active"),
            state="ok",
            toast=False,
        )

        self._ui_timer = QtCore.QTimer(self.win)
        self._ui_timer.timeout.connect(self._on_ui_timer_tick)
        self._ui_timer.start(16)

    def _flash_button_feedback(
        self,
        btn: Optional["QtWidgets.QPushButton"],
        flash_text: str,
        duration_ms: int = 1400,
    ) -> None:
        """
        Inline Button Micro-Feedback (`desktop-app-ui-standards-v2` Step 5):
        Briefly updates the button label to `✓ <flash_text>` with `#10B981` highlight for `1.4s`,
        then smoothly restores its localized text.
        """
        if not HAS_QT or btn is None:
            return
        try:
            if not getattr(btn, "_flashing_active", False):
                btn._orig_text = btn.text()
                btn._orig_obj = btn.objectName()
            btn._flashing_active = True
            btn.setText(flash_text)
            btn.setObjectName("BtnMint")
            _repolish_widget(btn)

            def _restore() -> None:
                try:
                    btn._flashing_active = False
                    self.retranslate_ui()
                except Exception:
                    pass

            QtCore.QTimer.singleShot(max(600, int(duration_ms)), _restore)
        except Exception:
            pass

    def notify_user_action(
        self,
        message: str,
        state: str = "ok",
        toast: bool = True,
        btn: Optional["QtWidgets.QPushButton"] = None,
        flash_text: Optional[str] = None,
    ) -> None:
        """
        Unified Dual-Channel User Action Status Feedback (`desktop-app-ui-standards-v2` Step 5):
          1. Updates the persistent `StatusFeedbackBar` (colored dot + state badge + timestamped message).
          2. Updates the header status dot/pill.
          3. Emits a non-blocking `FloatingToastNotification` (when `toast=True`).
          4. Optionally flashes inline button micro-feedback (when `btn` and `flash_text` are provided).
        """
        if not HAS_QT or self.win is None:
            return
        if hasattr(self, "status_bar") and self.status_bar is not None:
            self.status_bar.set_status(message, state=state)
            self.status_bar.set_target_summary(
                getattr(self.osc_client, "host", "127.0.0.1"),
                self.osc_client.port,
                self.engine.use_tdm_sync,
                self.engine.tdm_buses,
            )
        if hasattr(self, "nav_status_dot"):
            col_hex = (
                "#EF4444"
                if state in ("error", "err", "fail")
                else ("#EC4899" if state in ("working", "tuning", "pink", "highlight") else "#10B981")
            )
            self.nav_status_dot.setStyleSheet(f"color: {col_hex}; font-size: 13px; font-weight: bold;")
        if btn is not None and flash_text:
            self._flash_button_feedback(btn, flash_text)
        if toast and hasattr(self, "toast_banner") and self.toast_banner is not None:
            self.toast_banner.show_toast(message, state=state)

    def toggle_theme(self) -> None:
        self.is_dark_mode = not self.is_dark_mode
        self.theme_mode = "dark" if self.is_dark_mode else "light"
        self.palette = DARK_THEME_PALETTE if self.is_dark_mode else LIGHT_THEME_PALETTE
        save_user_config({"theme": self.theme_mode})
        self.cover_engine.clear_cache()
        self._live_stage_sig = None
        self._apply_theme_palette()
        msg = (
            _tr("status.theme_switched_dark", "Switched to Dark Theme (#18181B / #27272A)")
            if self.is_dark_mode
            else _tr("status.theme_switched_light", "Switched to Light Theme (#F8FAFC / #FFFFFF)")
        )
        self.notify_user_action(msg, state="ok", toast=True)

    def toggle_language_quick(self) -> None:
        new_code = GLOBAL_I18N.toggle_next_language()
        if HAS_QT and self.win is not None:
            self._suppress_ui_cb = True
            try:
                for i in range(self.lang_combo.count()):
                    if self.lang_combo.itemData(i) == new_code:
                        self.lang_combo.setCurrentIndex(i)
                        break
            finally:
                self._suppress_ui_cb = False
            self.retranslate_ui()
            lang_disp = GLOBAL_I18N.strings.get("meta.lang_name", new_code)
            self.notify_user_action(
                _tr("status.lang_switched", "Switched UI language: {lang}", lang=lang_disp),
                state="working",
                toast=True,
            )

    def set_language(self, lang_code: str) -> None:
        GLOBAL_I18N.set_language(lang_code, persist=True)
        if HAS_QT and self.win is not None:
            self.retranslate_ui()
            lang_disp = GLOBAL_I18N.strings.get("meta.lang_name", lang_code)
            self.notify_user_action(
                _tr("status.lang_switched", "Switched UI language: {lang}", lang=lang_disp),
                state="working",
                toast=True,
            )

    def _on_lang_combo_changed(self, idx: int) -> None:
        if not HAS_QT or not hasattr(self, "lang_combo") or self._suppress_ui_cb:
            return
        code = self.lang_combo.itemData(idx)
        if code and str(code) != GLOBAL_I18N.lang_code:
            self.set_language(str(code))

    def _style_combobox_for_theme(self, combo: "QtWidgets.QComboBox", p: FlatThemePalette) -> None:
        if not HAS_QT or combo is None:
            return
        popup_qss = f"""
            QAbstractItemView, QListView {{
                background-color: {p.panel_bg};
                color: {p.text_primary};
                border: 1px solid {p.accent_green};
                selection-background-color: {p.accent_green_soft};
                selection-color: {p.accent_green};
                outline: 0;
            }}
            QAbstractItemView::item, QListView::item {{
                background-color: {p.panel_bg};
                color: {p.text_primary};
                padding: 6px 12px;
                min-height: 24px;
            }}
            QAbstractItemView::item:selected, QAbstractItemView::item:hover,
            QListView::item:selected, QListView::item:hover {{
                background-color: {p.accent_green_soft};
                color: {p.accent_green};
            }}
        """
        try:
            view = combo.view() if hasattr(combo, "view") else None
            if view is not None:
                if hasattr(view, "setStyleSheet"):
                    view.setStyleSheet(popup_qss)
                if hasattr(view, "window") and view.window() is not None and hasattr(view.window(), "setStyleSheet"):
                    view.window().setStyleSheet(popup_qss)
                if hasattr(QtGui, "QPalette") and hasattr(QtGui, "QColor") and hasattr(view, "setPalette"):
                    pal = view.palette() if hasattr(view, "palette") else QtGui.QPalette()
                    role_cls = getattr(QtGui.QPalette, "ColorRole", QtGui.QPalette)
                    for r_name, col_hex in (
                        ("Base", p.panel_bg),
                        ("Window", p.panel_bg),
                        ("Button", p.input_bg),
                        ("Text", p.text_primary),
                        ("WindowText", p.text_primary),
                        ("ButtonText", p.text_primary),
                        ("Highlight", p.accent_green_soft),
                        ("HighlightedText", p.accent_green),
                    ):
                        r_val = getattr(role_cls, r_name, None)
                        if r_val is not None:
                            pal.setColor(r_val, QtGui.QColor(col_hex))
                    view.setPalette(pal)
                    if hasattr(combo, "setPalette"):
                        combo.setPalette(pal)
        except Exception:
            pass
        _repolish_widget(combo)

    def _apply_theme_palette(self) -> None:
        if not HAS_QT or self.win is None:
            return
        p = self.palette
        self.win.setStyleSheet(build_flat_stylesheet(p))
        for combo_attr in ("lang_combo", "rt_res_combo"):
            combo_w = getattr(self, combo_attr, None)
            if combo_w is not None:
                self._style_combobox_for_theme(combo_w, p)
        theme_txt = _tr("nav.theme_dark", "🌙 Theme: Dark") if p.is_dark else _tr("nav.theme_light", "☀️ Theme: Light")
        self.btn_theme.setText(theme_txt)
        if hasattr(self, "inline_gimbal"):
            self.inline_gimbal.update()
        for sw_attr in (
            "chk_tdm",
            "chk_auto_apply",
            "chk_rest_pose",
            "chk_rt_enable",
            "chk_rt_gpu",
            "chk_rt_mirror",
            "chk_inline_neck",
            "chk_loop",
        ):
            sw = getattr(self, sw_attr, None)
            if sw is not None:
                sw.update()
        if self._tweak_window_ref is not None and self._tweak_window_ref.is_alive():
            self._tweak_window_ref.apply_palette(p)
        _apply_pointing_hand_cursors(self.win)
        self._rebuild_category_cards_ui()
        self._rebuild_pose_cards_ui()
        self._refresh_live_pose_stage(force=True)
        self._schedule_low_priority_category_warmup(self.current_category_entries)

    def _build_qt_main_ui(self) -> None:
        central = QtWidgets.QWidget()
        self.win.setCentralWidget(central)
        # 8pt Grid Rule: 16px outer layout margins & 12px inter-panel spacing
        main_vbox = QtWidgets.QVBoxLayout(central)
        main_vbox.setContentsMargins(16, 16, 16, 16)
        main_vbox.setSpacing(12)

        # 1. TOP FLAT NAVIGATION BAR (`TopNavBar`)
        nav_bar = QtWidgets.QFrame()
        nav_bar.setObjectName("TopNavBar")
        nav_bar.setFixedHeight(56)
        nav_row = QtWidgets.QHBoxLayout(nav_bar)
        nav_row.setContentsMargins(16, 8, 16, 8)
        nav_row.setSpacing(8)

        self.nav_status_dot = QtWidgets.QLabel("●")
        self.nav_status_dot.setStyleSheet("color: #10B981; font-size: 13px; font-weight: bold;")
        nav_row.addWidget(self.nav_status_dot, 0)

        self.brand_badge_lbl = QtWidgets.QLabel(_tr("app.brand_badge", "MINITO // UI-BETA"))
        self.brand_badge_lbl.setObjectName("BrandBadge")
        nav_row.addWidget(self.brand_badge_lbl, 0)

        self.brand_sub_lbl = QtWidgets.QLabel(_tr("app.brand_subtitle", "93-Channel Pose Streaming & Real-Time Joint Fine-Tuning"))
        self.brand_sub_lbl.setStyleSheet("font-weight: bold; font-size: 14px;")
        nav_row.addWidget(self.brand_sub_lbl, 0)

        nav_row.addStretch(1)

        self.lbl_ip = QtWidgets.QLabel(_tr("nav.osc_ip", "OSC IP:"))
        self.lbl_ip.setObjectName("SecondaryText")
        nav_row.addWidget(self.lbl_ip, 0)

        self.ip_edit = QtWidgets.QLineEdit("127.0.0.1")
        self.ip_edit.setFixedWidth(104)
        nav_row.addWidget(self.ip_edit, 0)

        self.lbl_port = QtWidgets.QLabel(_tr("nav.port", "Port:"))
        self.lbl_port.setObjectName("SecondaryText")
        nav_row.addWidget(self.lbl_port, 0)

        no_spin_btns = (
            QtWidgets.QAbstractSpinBox.ButtonSymbols.NoButtons
            if hasattr(QtWidgets, "QAbstractSpinBox") and hasattr(QtWidgets.QAbstractSpinBox, "ButtonSymbols")
            else getattr(getattr(QtWidgets, "QAbstractSpinBox", object), "NoButtons", 2)
        )

        self.port_spin = QtWidgets.QSpinBox()
        if hasattr(self.port_spin, "setButtonSymbols"):
            self.port_spin.setButtonSymbols(no_spin_btns)
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(9000)
        self.port_spin.setFixedWidth(68)
        nav_row.addWidget(self.port_spin, 0)

        self.btn_apply_osc = QtWidgets.QPushButton(_tr("nav.apply_conn", "Apply Target"))
        self.btn_apply_osc.setObjectName("BtnMintSoft")
        self.btn_apply_osc.clicked.connect(self._apply_connection)
        nav_row.addWidget(self.btn_apply_osc, 0)

        self.chk_tdm = AnimatedToggleSwitch(
            _tr("nav.tdm_mode", "TDM Multiplex"),
            palette_fn=lambda: self.palette,
            accent="green",
        )
        self.chk_tdm.setChecked(True)
        self.chk_tdm.toggled.connect(self._on_mode_change)
        nav_row.addWidget(self.chk_tdm, 0)

        self.lbl_bus = QtWidgets.QLabel(_tr("nav.buses", "Buses:"))
        self.lbl_bus.setObjectName("SecondaryText")
        nav_row.addWidget(self.lbl_bus, 0)

        self.bus_spin = QtWidgets.QSpinBox()
        if hasattr(self.bus_spin, "setButtonSymbols"):
            self.bus_spin.setButtonSymbols(no_spin_btns)
        self.bus_spin.setRange(1, 4)
        self.bus_spin.setValue(2)
        self.bus_spin.setFixedWidth(44)
        self.bus_spin.valueChanged.connect(self._on_mode_change)
        nav_row.addWidget(self.bus_spin, 0)

        self.btn_lang_quick = QtWidgets.QPushButton(_tr("nav.btn_lang_toggle", "🌐 EN / ZH"))
        self.btn_lang_quick.setObjectName("BtnPinkSoft")
        self.btn_lang_quick.clicked.connect(self.toggle_language_quick)
        nav_row.addWidget(self.btn_lang_quick, 0)

        self.lang_combo = QtWidgets.QComboBox()
        self.lang_combo.setMinimumWidth(128)
        for l_code, l_disp in GLOBAL_I18N.get_available_languages():
            self.lang_combo.addItem(l_disp, l_code)
        for c_i in range(self.lang_combo.count()):
            if self.lang_combo.itemData(c_i) == GLOBAL_I18N.lang_code:
                self.lang_combo.setCurrentIndex(c_i)
                break
        self.lang_combo.currentIndexChanged.connect(self._on_lang_combo_changed)
        nav_row.addWidget(self.lang_combo, 0)

        self.btn_theme = QtWidgets.QPushButton(_tr("nav.theme_dark", "🌙 Theme: Dark"))
        self.btn_theme.clicked.connect(self.toggle_theme)
        nav_row.addWidget(self.btn_theme, 0)

        main_vbox.addWidget(nav_bar, 0)

        # 2. STREAM STATUS & PRIMARY ACTION BAR (`StreamControlBar`)
        stream_bar = QtWidgets.QFrame()
        stream_bar.setObjectName("StreamControlBar")
        stream_bar.setFixedHeight(56)
        s_row = QtWidgets.QHBoxLayout(stream_bar)
        s_row.setContentsMargins(16, 8, 16, 8)
        s_row.setSpacing(8)

        self.active_tag_lbl = QtWidgets.QLabel(_tr("stream.active_pose_tag", "ACTIVE POSE"))
        self.active_tag_lbl.setObjectName("MintTag")
        s_row.addWidget(self.active_tag_lbl, 0)

        self.active_pose_lbl = QtWidgets.QLabel("BuiltIn_Wave_And_Fingers_Demo · 50/93 ch")
        self.active_pose_lbl.setStyleSheet("font-weight: bold; font-size: 13px;")
        s_row.addWidget(self.active_pose_lbl, 1)

        self.tweak_summary_tag = QtWidgets.QLabel(_tr("stream.tweak_tag_fmt", "✦ Tweaked: {count} axes", count=0))
        self.tweak_summary_tag.setObjectName("PinkTag")
        s_row.addWidget(self.tweak_summary_tag, 0)

        self.btn_enable_stream = QtWidgets.QPushButton(_tr("stream.btn_enable_off", "▶ Enable OSC Stream (OFF)"))
        self.btn_enable_stream.setObjectName("BtnMint")
        self.btn_enable_stream.clicked.connect(self._toggle_stream_enable)
        s_row.addWidget(self.btn_enable_stream, 0)

        self.btn_freeze_pose = QtWidgets.QPushButton(_tr("stream.btn_freeze_off", "❄ Freeze Pose (APS Lock)"))
        self.btn_freeze_pose.clicked.connect(self._toggle_pose_freeze)
        s_row.addWidget(self.btn_freeze_pose, 0)

        self.btn_mirror_pose = QtWidgets.QPushButton(_tr("stream.btn_mirror_off", "🪞 Mirror Pose: OFF"))
        self.btn_mirror_pose.clicked.connect(self._toggle_pose_mirror)
        s_row.addWidget(self.btn_mirror_pose, 0)

        self.btn_resend = QtWidgets.QPushButton(_tr("stream.btn_resend", "⚡ Resend All"))
        self.btn_resend.clicked.connect(self._on_resend_all_clicked)
        s_row.addWidget(self.btn_resend, 0)

        self.btn_open_studio = QtWidgets.QPushButton(_tr("stream.btn_open_studio", "🎛️ Fine-Tune Studio"))
        self.btn_open_studio.setObjectName("BtnPink")
        self.btn_open_studio.clicked.connect(self._open_pose_tweak_window)
        s_row.addWidget(self.btn_open_studio, 0)

        main_vbox.addWidget(stream_bar, 0)

        # 3. CENTRAL 3-COLUMN SPLITTER WORKSPACE (8pt Grid & Surface Elevation)
        horiz_ori = (
            QtCore.Qt.Orientation.Horizontal
            if hasattr(QtCore.Qt, "Orientation")
            else QtCore.Qt.Horizontal
        )
        splitter = QtWidgets.QSplitter(horiz_ori)
        splitter.setChildrenCollapsible(False)

        # COLUMN 1: CATEGORY FOLDERS WITH 1:1 SQUARE COVERS (EMPTY FOLDERS HIDDEN!)
        col1_panel = QtWidgets.QFrame()
        col1_panel.setObjectName("FlatPanel")
        col1_panel.setMinimumWidth(292)
        c1_vbox = QtWidgets.QVBoxLayout(col1_panel)
        c1_vbox.setContentsMargins(12, 12, 12, 12)
        c1_vbox.setSpacing(8)

        c1_hdr = QtWidgets.QHBoxLayout()
        c1_hdr.setSpacing(8)
        self.c1_tag_lbl = QtWidgets.QLabel(_tr("col1.tag", "01 // CATEGORIES"))
        self.c1_tag_lbl.setObjectName("PinkTag")
        c1_hdr.addWidget(self.c1_tag_lbl, 0)

        self.c1_title_lbl = QtWidgets.QLabel(_tr("col1.title", "Category Folders (Non-Empty)"))
        self.c1_title_lbl.setObjectName("SectionHeader")
        c1_hdr.addWidget(self.c1_title_lbl, 1)

        self.btn_set_cover = QtWidgets.QPushButton(_tr("col1.btn_set_cover", "🖼️ Cover"))
        self.btn_set_cover.clicked.connect(self._set_selected_category_cover)
        c1_hdr.addWidget(self.btn_set_cover, 0)

        self.btn_rescan = QtWidgets.QPushButton("🔄")
        self.btn_rescan.setFixedWidth(38)
        self.btn_rescan.clicked.connect(self._on_rescan_button_clicked)
        c1_hdr.addWidget(self.btn_rescan, 0)
        c1_vbox.addLayout(c1_hdr)

        self.dir_path_lbl = QtWidgets.QLabel(f"📂 {_elide_label_text(self.avaterpose_root, 36)}")
        self.dir_path_lbl.setObjectName("MutedText")
        c1_vbox.addWidget(self.dir_path_lbl)

        c1_search_row = QtWidgets.QHBoxLayout()
        c1_search_row.setSpacing(8)
        self.cat_search_edit = QtWidgets.QLineEdit()
        self.cat_search_edit.setPlaceholderText(_tr("col1.search_placeholder", "🔍 Search categories or poses..."))
        if hasattr(self.cat_search_edit, "setClearButtonEnabled"):
            self.cat_search_edit.setClearButtonEnabled(True)
        self.cat_search_edit.textChanged.connect(lambda _txt: self._filter_category_list())
        c1_search_row.addWidget(self.cat_search_edit, 1)

        self.btn_choose_dir = QtWidgets.QPushButton(_tr("col1.btn_choose_dir", "📁 Folder"))
        self.btn_choose_dir.clicked.connect(self._choose_custom_avaterpose_folder)
        c1_search_row.addWidget(self.btn_choose_dir, 0)

        self.btn_local_dir = QtWidgets.QPushButton(_tr("col1.btn_local_dir", "➕ Local"))
        self.btn_local_dir.clicked.connect(self._create_local_avaterpose_folder_ui)
        c1_search_row.addWidget(self.btn_local_dir, 0)
        c1_vbox.addLayout(c1_search_row)

        self.cat_scroll = QtWidgets.QScrollArea()
        self.cat_scroll.setWidgetResizable(True)
        self.cat_list_container = QtWidgets.QWidget()
        self.cat_list_container.setObjectName("ScrollContainer")
        self.cat_list_vbox = QtWidgets.QVBoxLayout(self.cat_list_container)
        self.cat_list_vbox.setContentsMargins(4, 4, 4, 4)
        self.cat_list_vbox.setSpacing(8)
        self.cat_scroll.setWidget(self.cat_list_container)
        c1_vbox.addWidget(self.cat_scroll, 1)

        splitter.addWidget(col1_panel)

        # COLUMN 2: 3D POSE VISUAL GALLERY (RESPONSIVE MULTI-COLUMN GRID)
        col2_panel = QtWidgets.QFrame()
        col2_panel.setObjectName("FlatPanel")
        col2_panel.setMinimumWidth(428)
        c2_vbox = QtWidgets.QVBoxLayout(col2_panel)
        c2_vbox.setContentsMargins(12, 12, 12, 12)
        c2_vbox.setSpacing(8)

        c2_hdr = QtWidgets.QHBoxLayout()
        c2_hdr.setSpacing(8)
        self.c2_tag_lbl = QtWidgets.QLabel(_tr("col2.tag", "02 // POSE GALLERY"))
        self.c2_tag_lbl.setObjectName("MintTag")
        c2_hdr.addWidget(self.c2_tag_lbl, 0)

        self.c2_title_lbl = QtWidgets.QLabel(_tr("col2.title", "3D VRM Pose Visual Gallery"))
        self.c2_title_lbl.setObjectName("SectionHeader")
        c2_hdr.addWidget(self.c2_title_lbl, 1)

        self.btn_vrm_mgr = QtWidgets.QPushButton(_tr("col2.btn_vrm_mgr", "🎨 Thumbnailer & GPU"))
        self.btn_vrm_mgr.clicked.connect(self._open_vrm_thumbnailer_window)
        c2_hdr.addWidget(self.btn_vrm_mgr, 0)
        c2_vbox.addLayout(c2_hdr)

        c2_search_row = QtWidgets.QHBoxLayout()
        c2_search_row.setSpacing(8)
        self.pose_search_edit = QtWidgets.QLineEdit()
        self.pose_search_edit.setPlaceholderText(_tr("col2.search_placeholder", "🔍 Search poses in current category..."))
        if hasattr(self.pose_search_edit, "setClearButtonEnabled"):
            self.pose_search_edit.setClearButtonEnabled(True)
        self.pose_search_edit.textChanged.connect(lambda _txt: self._filter_anim_list())
        c2_search_row.addWidget(self.pose_search_edit, 1)

        self.chk_auto_apply = AnimatedToggleSwitch(
            _tr("col2.chk_auto_apply", "Auto Apply"),
            palette_fn=lambda: self.palette,
            accent="green",
        )
        self.chk_auto_apply.setChecked(True)
        c2_search_row.addWidget(self.chk_auto_apply, 0)

        self.chk_rest_pose = AnimatedToggleSwitch(
            _tr("col2.chk_rest_pose", "Natural Rest"),
            palette_fn=lambda: self.palette,
            accent="pink",
        )
        self.chk_rest_pose.setChecked(True)
        self.chk_rest_pose.toggled.connect(self._on_rest_fallback_toggle)
        c2_search_row.addWidget(self.chk_rest_pose, 0)

        self.btn_gallery_mode = QtWidgets.QPushButton(_tr("col2.btn_gallery_mega", "🌟 Mega View"))
        self.btn_gallery_mode.setObjectName("BtnMintSoft")
        self.btn_gallery_mode.clicked.connect(self._toggle_pose_gallery_mode)
        c2_search_row.addWidget(self.btn_gallery_mode, 0)
        c2_vbox.addLayout(c2_search_row)

        prog_box = QtWidgets.QFrame()
        prog_box.setObjectName("SubtleBox")
        prog_row = QtWidgets.QHBoxLayout(prog_box)
        prog_row.setContentsMargins(10, 6, 10, 6)
        prog_row.setSpacing(8)

        self.tqdm_progress_bar = QtWidgets.QProgressBar()
        self.tqdm_progress_bar.setRange(0, 100)
        self.tqdm_progress_bar.setValue(100)
        self.tqdm_progress_bar.setFixedWidth(104)
        self.tqdm_progress_bar.setFixedHeight(16)
        prog_row.addWidget(self.tqdm_progress_bar, 0)

        self.tqdm_status_lbl = QtWidgets.QLabel(_tr("col2.db_ready_initial", "🗄️ SQLite DB Ready · 🚀 GPU-accelerated preview active"))
        self.tqdm_status_lbl.setObjectName("SecondaryText")
        prog_row.addWidget(self.tqdm_status_lbl, 1)
        c2_vbox.addWidget(prog_box, 0)

        self.pose_scroll = ResponsivePoseScrollArea(on_width_changed=self._on_pose_gallery_width_changed)
        self.pose_scroll.setWidgetResizable(True)
        self.pose_grid_container = QtWidgets.QWidget()
        self.pose_grid_container.setObjectName("ScrollContainer")
        self.pose_grid_layout = QtWidgets.QGridLayout(self.pose_grid_container)
        self.pose_grid_layout.setContentsMargins(4, 4, 8, 4)
        self.pose_grid_layout.setSpacing(8)
        self.pose_scroll.setWidget(self.pose_grid_container)
        c2_vbox.addWidget(self.pose_scroll, 1)

        splitter.addWidget(col2_panel)

        # COLUMN 3: LIVE 3D STAGE + PULL-UP COLLAPSIBLE BOTTOM DRAWER
        col3_panel = QtWidgets.QFrame()
        col3_panel.setObjectName("FlatPanel")
        col3_panel.setMinimumWidth(388)
        c3_vbox = QtWidgets.QVBoxLayout(col3_panel)
        c3_vbox.setContentsMargins(12, 12, 12, 12)
        c3_vbox.setSpacing(8)

        c3_hdr = QtWidgets.QHBoxLayout()
        c3_hdr.setSpacing(8)
        self.c3_tag_lbl = QtWidgets.QLabel(_tr("col3.tag", "03 // STAGE & TUNE"))
        self.c3_tag_lbl.setObjectName("PinkTag")
        c3_hdr.addWidget(self.c3_tag_lbl, 0)

        self.c3_title_lbl = QtWidgets.QLabel(_tr("col3.title", "Real-Time 3D Stage & Fine-Tune"))
        self.c3_title_lbl.setObjectName("SectionHeader")
        c3_hdr.addWidget(self.c3_title_lbl, 1)

        self.btn_pop_tweak = QtWidgets.QPushButton(_tr("col3.btn_pop_tweak", "🎛️ Studio Window"))
        self.btn_pop_tweak.setObjectName("BtnPinkSoft")
        self.btn_pop_tweak.clicked.connect(self._open_pose_tweak_window)
        c3_hdr.addWidget(self.btn_pop_tweak, 0)
        c3_vbox.addLayout(c3_hdr)

        self.c3_vbox = c3_vbox
        self.stage_box = QtWidgets.QFrame()
        self.stage_box.setObjectName("SubtleBox")
        stage_vbox = QtWidgets.QVBoxLayout(self.stage_box)
        stage_vbox.setContentsMargins(8, 8, 8, 8)
        stage_vbox.setSpacing(6)

        # Row 1 of Stage Header: Title + FPS Badge
        stage_top = QtWidgets.QHBoxLayout()
        stage_top.setSpacing(8)
        self.stage_title_lbl = QtWidgets.QLabel(_tr("stage.title_default", "💃 Real-Time 3D Stage (Drag Orbit / Wheel Zoom)"))
        self.stage_title_lbl.setMinimumWidth(140)
        self.stage_title_lbl.setStyleSheet("font-weight: bold; font-size: 13px;")
        stage_top.addWidget(self.stage_title_lbl, 1)

        self.rt_fps_badge = QtWidgets.QLabel("⚡ 356×440 · -- FPS")
        self.rt_fps_badge.setObjectName("MintTag")
        stage_top.addWidget(self.rt_fps_badge, 0)
        stage_vbox.addLayout(stage_top)

        # Row 2 of Stage Header: Animated toggles + Resolution + Reset View
        rt_ctrl_row = QtWidgets.QHBoxLayout()
        rt_ctrl_row.setSpacing(6)

        self.chk_rt_enable = AnimatedToggleSwitch(
            _tr("stage.chk_rt_enable", "⚡ Live 3D"),
            palette_fn=lambda: self.palette,
            accent="green",
        )
        self.chk_rt_enable.setChecked(True)
        self.chk_rt_enable.toggled.connect(self._on_rt_enable_toggled)
        rt_ctrl_row.addWidget(self.chk_rt_enable, 0)

        self.chk_rt_gpu = AnimatedToggleSwitch(
            _tr("stage.chk_gpu_accel", "🚀 GPU Accel"),
            palette_fn=lambda: self.palette,
            accent="green",
        )
        gpu_init_on = bool(pose_thumb.GLOBAL_GPU_ACCEL.enabled) if (HAS_POSE_THUMBNAILER and pose_thumb is not None and hasattr(pose_thumb, "GLOBAL_GPU_ACCEL")) else True
        self.chk_rt_gpu.setChecked(gpu_init_on)
        self.chk_rt_gpu.toggled.connect(self._on_rt_gpu_toggled)
        rt_ctrl_row.addWidget(self.chk_rt_gpu, 0)

        self.chk_rt_mirror = AnimatedToggleSwitch(
            _tr("stage.chk_rt_mirror_cam", "🪞 Mirror Cam"),
            palette_fn=lambda: self.palette,
            accent="pink",
        )
        self.chk_rt_mirror.setChecked(False)
        self.chk_rt_mirror.toggled.connect(self._on_rt_mirror_toggled)
        rt_ctrl_row.addWidget(self.chk_rt_mirror, 0)

        self.rt_res_combo = QtWidgets.QComboBox()
        self.rt_res_combo.setMinimumWidth(116)
        self.rt_res_combo.addItem(_tr("stage.res_native", "🌟 1:1 Native Crisp"), "native")
        self.rt_res_combo.addItem(_tr("stage.res_ultra", "💎 1.25x Ultra SSAA"), "ultra_crisp")
        self.rt_res_combo.addItem(_tr("stage.res_balanced", "🟢 0.85x Balanced"), "balanced")
        self.rt_res_combo.addItem(_tr("stage.res_fast", "⚡ 0.70x Fast"), "fast")
        self.rt_res_combo.currentIndexChanged.connect(self._on_rt_res_combo_changed)
        rt_ctrl_row.addWidget(self.rt_res_combo, 1)

        self.btn_reset_cam = QtWidgets.QPushButton(_tr("stage.btn_reset_cam", "Reset View"))
        self.btn_reset_cam.setObjectName("BtnCompact")
        self.btn_reset_cam.setMinimumWidth(68)
        self.btn_reset_cam.clicked.connect(self._reset_rt_camera)
        rt_ctrl_row.addWidget(self.btn_reset_cam, 0)

        self.btn_stage_vrm = QtWidgets.QPushButton(_tr("stage.btn_change_vrm", "🎨 VRM Model"))
        self.btn_stage_vrm.setObjectName("BtnCompact")
        self.btn_stage_vrm.setMinimumWidth(72)
        self.btn_stage_vrm.clicked.connect(self._open_vrm_thumbnailer_window)
        rt_ctrl_row.addWidget(self.btn_stage_vrm, 0)
        stage_vbox.addLayout(rt_ctrl_row)

        self.live_stage_lbl = RealtimeStageLabelWidget(
            on_camera_changed=self._on_rt_camera_dragged,
            on_reset_camera=self._reset_rt_camera,
            on_stage_resized=self._on_live_stage_resized,
        )
        self.live_stage_lbl.setText(_tr("stage.loading_text", "⏳ Rendering 3D VRM Stage…"))
        align_c = (
            QtCore.Qt.AlignmentFlag.AlignCenter
            if hasattr(QtCore.Qt, "AlignmentFlag")
            else QtCore.Qt.AlignCenter
        )
        self.live_stage_lbl.setAlignment(align_c)
        self.live_stage_lbl.setMinimumSize(260, 180)
        stage_vbox.addWidget(self.live_stage_lbl, 1)

        vert_ori = (
            QtCore.Qt.Orientation.Vertical
            if hasattr(QtCore.Qt, "Orientation")
            else QtCore.Qt.Vertical
        )
        self.col3_vsplitter = QtWidgets.QSplitter(vert_ori)
        self.col3_vsplitter.setChildrenCollapsible(False)
        self.col3_vsplitter.addWidget(self.stage_box)

        self.drawer_panel = QtWidgets.QWidget()
        self.drawer_panel.setObjectName("TabPage")
        drawer_vbox = QtWidgets.QVBoxLayout(self.drawer_panel)
        drawer_vbox.setContentsMargins(0, 0, 0, 0)
        drawer_vbox.setSpacing(6)

        # PULL-UP COLLAPSIBLE BOTTOM DRAWER HANDLE BAR
        self.drawer_handle_bar = PullUpDrawerHandleBar(
            on_pull_up=lambda: self._set_col3_drawer_state(expanded=True),
            on_push_down=lambda: self._set_col3_drawer_state(expanded=False),
            on_toggle=lambda: self._set_col3_drawer_state(expanded=not self.col3_drawer_expanded),
        )
        drawer_hdr_row = QtWidgets.QHBoxLayout(self.drawer_handle_bar)
        drawer_hdr_row.setContentsMargins(8, 6, 8, 6)
        drawer_hdr_row.setSpacing(6)

        self.btn_drawer_tweak = QtWidgets.QPushButton(_tr("drawer.expand_tweak", "▲ Expand: 🎛️ Head & Wrist Tune"))
        self.btn_drawer_tweak.setObjectName("BtnPinkSoft")
        self.btn_drawer_tweak.clicked.connect(lambda: self._on_drawer_tab_button_clicked(0))
        drawer_hdr_row.addWidget(self.btn_drawer_tweak, 1)

        self.btn_drawer_channels = QtWidgets.QPushButton(_tr("drawer.expand_channels", "▲ Expand: 📊 93 Channels"))
        self.btn_drawer_channels.setObjectName("BtnMintSoft")
        self.btn_drawer_channels.clicked.connect(lambda: self._on_drawer_tab_button_clicked(1))
        drawer_hdr_row.addWidget(self.btn_drawer_channels, 1)

        self.btn_drawer_toggle = QtWidgets.QPushButton(_tr("drawer.btn_pull_up", "▲ Pull Up Details"))
        self.btn_drawer_toggle.clicked.connect(lambda: self._set_col3_drawer_state(expanded=not self.col3_drawer_expanded))
        drawer_hdr_row.addWidget(self.btn_drawer_toggle, 0)

        drawer_vbox.addWidget(self.drawer_handle_bar, 0)

        self.col3_tabs = QtWidgets.QTabWidget()

        # TAB 1: INLINE HEAD DIRECTION & WRIST ANGLE FINE-TUNING
        tweak_tab = QtWidgets.QWidget()
        tweak_tab.setObjectName("TabPage")
        tweak_tab_outer = QtWidgets.QVBoxLayout(tweak_tab)
        tweak_tab_outer.setContentsMargins(0, 0, 0, 0)
        tweak_tab_outer.setSpacing(0)

        self.tweak_scroll = QtWidgets.QScrollArea()
        self.tweak_scroll.setWidgetResizable(True)
        self.tweak_scroll_container = QtWidgets.QWidget()
        self.tweak_scroll_container.setObjectName("ScrollContainer")
        tw_vbox = QtWidgets.QVBoxLayout(self.tweak_scroll_container)
        tw_vbox.setContentsMargins(8, 8, 8, 8)
        tw_vbox.setSpacing(8)

        head_box = QtWidgets.QFrame()
        head_box.setObjectName("SubtleBox")
        head_box.setMinimumHeight(186)
        head_row = QtWidgets.QHBoxLayout(head_box)
        head_row.setContentsMargins(8, 8, 8, 8)
        head_row.setSpacing(10)

        self.inline_gimbal = HeadGimbalPadWidget(
            engine=self.engine,
            on_changed=self._on_inline_tweak_changed,
            palette_fn=lambda: self.palette,
            size_px=118,
        )
        head_row.addWidget(self.inline_gimbal, 0)

        head_sliders_col = QtWidgets.QVBoxLayout()
        head_sliders_col.setSpacing(4)
        h_hdr = QtWidgets.QHBoxLayout()
        self.h_tweak_lbl = QtWidgets.QLabel(_tr("tweak.head_title", "👤 Head Direction (Drag Crosshair or Sliders)"))
        self.h_tweak_lbl.setMinimumHeight(24)
        self.h_tweak_lbl.setStyleSheet("font-weight: bold; font-size: 12px;")
        h_hdr.addWidget(self.h_tweak_lbl, 1)
        self.btn_h_rst = QtWidgets.QPushButton(_tr("tweak.btn_head_reset", "Reset Head"))
        self.btn_h_rst.setObjectName("BtnCompact")
        self.btn_h_rst.clicked.connect(self._reset_head_inline)
        h_hdr.addWidget(self.btn_h_rst, 0)
        head_sliders_col.addLayout(h_hdr)

        self._inline_tweak_row_labels: Dict[int, QtWidgets.QLabel] = {}
        for cid, tr_key, fallback_en, dsc in (
            (CH_HEAD_TURN, "tweak.head_turn", "Head Turn L/R", 45.0),
            (CH_HEAD_NOD, "tweak.head_nod", "Head Nod D/U", 40.0),
            (CH_HEAD_TILT, "tweak.head_tilt", "Head Tilt L/R", 40.0),
        ):
            head_sliders_col.addWidget(self._create_inline_tweak_slider_row(cid, _tr(tr_key, fallback_en), dsc))

        self.chk_inline_neck = AnimatedToggleSwitch(
            _tr("tweak.chk_neck_coupled", "🔗 Coupled Neck Follow (45% Auto Follow)"),
            palette_fn=lambda: self.palette,
            accent="green",
        )
        self.chk_inline_neck.setChecked(True)
        self.chk_inline_neck.toggled.connect(self._on_inline_neck_coupled)
        head_sliders_col.addWidget(self.chk_inline_neck)

        head_row.addLayout(head_sliders_col, 1)
        tw_vbox.addWidget(head_box, 0)

        wrist_box = QtWidgets.QFrame()
        wrist_box.setObjectName("SubtleBox")
        wrist_box.setMinimumHeight(256)
        w_vbox = QtWidgets.QVBoxLayout(wrist_box)
        w_vbox.setContentsMargins(8, 8, 8, 8)
        w_vbox.setSpacing(4)

        w_hdr = QtWidgets.QHBoxLayout()
        w_hdr.setSpacing(6)
        self.w_tweak_title_lbl = QtWidgets.QLabel(_tr("tweak.wrist_title", "✋ Left & Right Wrist Angles (Flex / Deviate / Twist)"))
        self.w_tweak_title_lbl.setMinimumHeight(24)
        self.w_tweak_title_lbl.setStyleSheet("font-weight: bold; font-size: 12px;")
        w_hdr.addWidget(self.w_tweak_title_lbl, 1)

        self.btn_w_mir = QtWidgets.QPushButton(_tr("tweak.btn_wrist_mirror_l2r", "🪞 Copy L -> R"))
        self.btn_w_mir.setObjectName("BtnCompact")
        self.btn_w_mir.clicked.connect(lambda: self._mirror_wrists_inline("left"))
        w_hdr.addWidget(self.btn_w_mir, 0)

        self.btn_w_rst = QtWidgets.QPushButton(_tr("tweak.btn_wrist_reset", "Reset Wrists"))
        self.btn_w_rst.setObjectName("BtnCompact")
        self.btn_w_rst.clicked.connect(self._reset_wrists_inline)
        w_hdr.addWidget(self.btn_w_rst, 0)
        w_vbox.addLayout(w_hdr)

        for cid, tr_key, fallback_en, dsc in (
            (CH_L_WRIST_DOWN_UP, "tweak.l_wrist_du", "L Wrist Down-Up", 60.0),
            (CH_L_WRIST_IN_OUT, "tweak.l_wrist_io", "L Wrist In-Out", 40.0),
            (CH_L_FOREARM_TWIST, "tweak.l_forearm_tw", "L Forearm Twist", 90.0),
            (CH_R_WRIST_DOWN_UP, "tweak.r_wrist_du", "R Wrist Down-Up", 60.0),
            (CH_R_WRIST_IN_OUT, "tweak.r_wrist_io", "R Wrist In-Out", 40.0),
            (CH_R_FOREARM_TWIST, "tweak.r_forearm_tw", "R Forearm Twist", 90.0),
        ):
            w_vbox.addWidget(self._create_inline_tweak_slider_row(cid, _tr(tr_key, fallback_en), dsc))

        tw_vbox.addWidget(wrist_box, 0)

        tw_bot = QtWidgets.QHBoxLayout()
        tw_bot.setSpacing(8)
        self.btn_save_inline = QtWidgets.QPushButton(_tr("tweak.btn_save_anim", "💾 Export Tweaked .anim"))
        self.btn_save_inline.setObjectName("BtnMint")
        self.btn_save_inline.clicked.connect(lambda: self._save_tweaked_pose_dialog(parent_win=self.win))
        tw_bot.addWidget(self.btn_save_inline, 1)

        self.btn_rst_all_inline = QtWidgets.QPushButton(_tr("tweak.btn_reset_all", "🔄 Reset All Tweaks"))
        self.btn_rst_all_inline.setObjectName("BtnPink")
        self.btn_rst_all_inline.clicked.connect(self._reset_all_inline)
        tw_bot.addWidget(self.btn_rst_all_inline, 1)
        tw_vbox.addLayout(tw_bot)
        tw_vbox.addStretch(1)

        self.tweak_scroll.setWidget(self.tweak_scroll_container)
        tweak_tab_outer.addWidget(self.tweak_scroll, 1)
        self.col3_tabs.addTab(tweak_tab, _tr("drawer.tab_tweak", "🎛️ Head & Wrist Tune"))

        # TAB 2: 93-CHANNEL MONITOR & SINGLE-CHANNEL SLIDER
        ch_tab = QtWidgets.QWidget()
        ch_tab.setObjectName("TabPage")
        ch_vbox = QtWidgets.QVBoxLayout(ch_tab)
        ch_vbox.setContentsMargins(8, 8, 8, 8)
        ch_vbox.setSpacing(6)

        sel_box = QtWidgets.QFrame()
        sel_box.setObjectName("SubtleBox")
        sel_row = QtWidgets.QHBoxLayout(sel_box)
        sel_row.setContentsMargins(8, 4, 8, 4)
        sel_row.setSpacing(6)

        self.quick_ch_lbl = QtWidgets.QLabel("🎯 CH15 Head Turn L/R")
        self.quick_ch_lbl.setFixedWidth(128)
        self.quick_ch_lbl.setStyleSheet("font-weight: bold; font-size: 11px;")
        sel_row.addWidget(self.quick_ch_lbl, 0)

        self.quick_ch_slider = QtWidgets.QSlider(horiz_ori)
        self.quick_ch_slider.setRange(-100, 100)
        self.quick_ch_slider.setValue(0)
        self.quick_ch_slider.valueChanged.connect(self._on_quick_table_slider_changed)
        sel_row.addWidget(self.quick_ch_slider, 1)

        self.quick_ch_val_lbl = QtWidgets.QLabel("+0.00")
        self.quick_ch_val_lbl.setObjectName("MintTag")
        self.quick_ch_val_lbl.setFixedWidth(52)
        sel_row.addWidget(self.quick_ch_val_lbl, 0)

        self.btn_q_zero = QtWidgets.QPushButton("0")
        self.btn_q_zero.setObjectName("BtnCompact")
        self.btn_q_zero.setFixedWidth(32)
        self.btn_q_zero.clicked.connect(self._reset_selected_table_channel)
        sel_row.addWidget(self.btn_q_zero, 0)
        ch_vbox.addWidget(sel_box, 0)

        flt_row = QtWidgets.QHBoxLayout()
        flt_row.setSpacing(4)
        self.group_buttons: Dict[str, QtWidgets.QPushButton] = {}
        for g_key, tr_k, fallback_lbl in (
            ("ALL", "channels.filter_all", "All(93)"),
            ("Root & Height", "channels.filter_root", "Root(4)"),
            ("Torso & Head", "channels.filter_torso", "Torso(15)"),
            ("Legs", "channels.filter_legs", "Legs(16)"),
            ("Arms", "channels.filter_arms", "Arms(18)"),
            ("Fingers", "channels.filter_fingers", "Fingers(40)"),
        ):
            b = QtWidgets.QPushButton(_tr(tr_k, fallback_lbl))
            b.setObjectName("BtnCompact")
            b.clicked.connect(lambda _c=False, k=g_key: self._set_muscle_group_filter(k))
            flt_row.addWidget(b)
            self.group_buttons[g_key] = b
        ch_vbox.addLayout(flt_row)

        self.ch_table = QtWidgets.QTableWidget(0, 5)
        self.ch_table.setHorizontalHeaderLabels([
            _tr("channels.col_ch", "CH"),
            _tr("channels.col_group", "Group"),
            _tr("channels.col_name", "Humanoid Channel Name"),
            _tr("channels.col_status", "State"),
            _tr("channels.col_value", "Value"),
        ])
        self.ch_table.verticalHeader().setVisible(False)
        self.ch_table.setAlternatingRowColors(True)
        sel_behavior = (
            QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows
            if hasattr(QtWidgets.QAbstractItemView, "SelectionBehavior")
            else QtWidgets.QAbstractItemView.SelectRows
        )
        edit_trig = (
            QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers
            if hasattr(QtWidgets.QAbstractItemView, "EditTrigger")
            else QtWidgets.QAbstractItemView.NoEditTriggers
        )
        self.ch_table.setSelectionBehavior(sel_behavior)
        self.ch_table.setEditTriggers(edit_trig)
        self.ch_table.setColumnWidth(0, 38)
        self.ch_table.setColumnWidth(1, 68)
        self.ch_table.setColumnWidth(2, 138)
        self.ch_table.setColumnWidth(3, 72)
        self.ch_table.setColumnWidth(4, 56)
        self.ch_table.itemSelectionChanged.connect(self._on_table_row_selected)
        ch_vbox.addWidget(self.ch_table, 1)

        self.col3_tabs.addTab(ch_tab, _tr("drawer.tab_channels", "📊 93 Channels"))
        self.col3_tabs.currentChanged.connect(self._on_col3_tab_changed)
        drawer_vbox.addWidget(self.col3_tabs, 1)
        self.col3_vsplitter.addWidget(self.drawer_panel)
        self.col3_vsplitter.setStretchFactor(0, 1)
        self.col3_vsplitter.setStretchFactor(1, 0)
        c3_vbox.addWidget(self.col3_vsplitter, 1)
        self._set_col3_drawer_state(expanded=False, refresh_stage=False, notify=False)

        splitter.addWidget(col3_panel)
        splitter.setStretchFactor(0, 24)
        splitter.setStretchFactor(1, 44)
        splitter.setStretchFactor(2, 32)
        main_vbox.addWidget(splitter, 1)

        # 4. BOTTOM FLAT CONSOLE BAR (`BottomConsoleBar`)
        bot_bar = QtWidgets.QFrame()
        bot_bar.setObjectName("BottomConsoleBar")
        bot_bar.setFixedHeight(88)
        bot_row = QtWidgets.QHBoxLayout(bot_bar)
        bot_row.setContentsMargins(16, 8, 16, 8)
        bot_row.setSpacing(16)

        bot_left = QtWidgets.QVBoxLayout()
        bot_left.setSpacing(6)

        t_row = QtWidgets.QHBoxLayout()
        t_row.setSpacing(8)
        self.btn_play = QtWidgets.QPushButton(_tr("bottom.btn_play", "▶ Play"))
        self.btn_play.setObjectName("BtnMint")
        self.btn_play.clicked.connect(self._play)
        t_row.addWidget(self.btn_play, 0)

        self.btn_pause = QtWidgets.QPushButton(_tr("bottom.btn_pause", "⏸ Pause"))
        self.btn_pause.clicked.connect(self._pause)
        t_row.addWidget(self.btn_pause, 0)

        self.btn_stop = QtWidgets.QPushButton(_tr("bottom.btn_stop", "⏹ Stop"))
        self.btn_stop.clicked.connect(self._stop)
        t_row.addWidget(self.btn_stop, 0)

        self.lbl_tl = QtWidgets.QLabel(_tr("bottom.lbl_timeline", "⏱️ Timeline:"))
        self.lbl_tl.setObjectName("SecondaryText")
        t_row.addWidget(self.lbl_tl, 0)

        self.timeline_slider = QtWidgets.QSlider(horiz_ori)
        self.timeline_slider.setRange(0, 300)
        self.timeline_slider.setValue(0)
        self.timeline_slider.valueChanged.connect(self._on_timeline_slider_changed)
        t_row.addWidget(self.timeline_slider, 1)

        self.time_readout_lbl = QtWidgets.QLabel("0.00s / 3.00s")
        self.time_readout_lbl.setObjectName("MintTag")
        self.time_readout_lbl.setFixedWidth(98)
        t_row.addWidget(self.time_readout_lbl, 0)

        self.chk_loop = AnimatedToggleSwitch(
            _tr("bottom.chk_loop", "Loop"),
            palette_fn=lambda: self.palette,
            accent="green",
        )
        self.chk_loop.setChecked(True)
        self.chk_loop.toggled.connect(self._on_loop_toggled)
        t_row.addWidget(self.chk_loop, 0)
        bot_left.addLayout(t_row)

        h_row = QtWidgets.QHBoxLayout()
        h_row.setSpacing(8)
        self.lbl_ht = QtWidgets.QLabel(_tr("bottom.lbl_height", "📏 Avatar Menu Height:"))
        self.lbl_ht.setObjectName("SecondaryText")
        h_row.addWidget(self.lbl_ht, 0)

        self.height_slider = QtWidgets.QSlider(horiz_ori)
        self.height_slider.setRange(0, 100)
        self.height_slider.setValue(50)
        self.height_slider.valueChanged.connect(self._on_height_slider_changed)
        h_row.addWidget(self.height_slider, 1)

        self.height_readout_lbl = QtWidgets.QLabel("50% (+0.00m)")
        self.height_readout_lbl.setObjectName("PinkTag")
        self.height_readout_lbl.setFixedWidth(98)
        h_row.addWidget(self.height_readout_lbl, 0)

        self.btn_rst_h = QtWidgets.QPushButton(_tr("bottom.btn_reset_height", "Reset 50%"))
        self.btn_rst_h.clicked.connect(self._reset_height)
        h_row.addWidget(self.btn_rst_h, 0)
        bot_left.addLayout(h_row)

        bot_row.addLayout(bot_left, 3)

        root_box = QtWidgets.QFrame()
        root_box.setObjectName("SubtleBox")
        root_grid = QtWidgets.QGridLayout(root_box)
        root_grid.setContentsMargins(10, 6, 10, 6)
        root_grid.setHorizontalSpacing(14)
        root_grid.setVerticalSpacing(4)

        self.root_val_labels: Dict[int, QtWidgets.QLabel] = {}
        self.root_key_labels: Dict[int, QtWidgets.QLabel] = {}
        root_specs = [
            (0, 0, CHANNEL_ROOT_PITCH, "bottom.root_pitch", "CH90 Root Pitch"),
            (0, 1, CHANNEL_ROOT_ROLL, "bottom.root_roll", "CH91 Root Roll"),
            (1, 0, CHANNEL_ROOT_YAW, "bottom.root_yaw", "CH92 Root Yaw"),
            (1, 1, CHANNEL_ROOT_HEIGHT, "bottom.root_height", "CH93 Root Height"),
        ]
        for r_idx, c_idx, cid, tr_k, fb_title in root_specs:
            cell = QtWidgets.QHBoxLayout()
            cell.setSpacing(6)
            k_lbl = QtWidgets.QLabel(_tr(tr_k, fb_title))
            k_lbl.setObjectName("SecondaryText")
            v_lbl = QtWidgets.QLabel("+0°" if cid != CHANNEL_ROOT_HEIGHT else "+0.00m")
            v_lbl.setObjectName("MintTag" if cid == CHANNEL_ROOT_HEIGHT else "PinkTag")
            v_lbl.setFixedWidth(58)
            cell.addWidget(k_lbl, 1)
            cell.addWidget(v_lbl, 0)
            root_grid.addLayout(cell, r_idx, c_idx)
            self.root_key_labels[cid] = k_lbl
            self.root_val_labels[cid] = v_lbl

        bot_row.addWidget(root_box, 2)
        main_vbox.addWidget(bot_bar, 0)

        # 5. PERSISTENT STATUS FEEDBACK BAR (`StatusFeedbackBar` - Dual-Channel Pattern Channel 1)
        self.status_bar = StatusFeedbackBar(palette_fn=lambda: self.palette)
        main_vbox.addWidget(self.status_bar, 0)

        # 6. FLOATING NON-BLOCKING TOAST NOTIFICATION (`FloatingToastNotification` - Channel 2)
        self.toast_banner = FloatingToastNotification(self.win, palette_fn=lambda: self.palette)

        self._populate_channel_table_rows()
        _apply_pointing_hand_cursors(self.win)

    def _create_inline_tweak_slider_row(
        self, ch_id: int, label_text: str, deg_scale: float
    ) -> "QtWidgets.QWidget":
        horiz_ori = (
            QtCore.Qt.Orientation.Horizontal
            if hasattr(QtCore.Qt, "Orientation")
            else QtCore.Qt.Horizontal
        )
        row_w = QtWidgets.QWidget()
        row_w.setMinimumHeight(28)
        row = QtWidgets.QHBoxLayout(row_w)
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(6)

        lbl = QtWidgets.QLabel(label_text)
        lbl.setFixedWidth(122)
        lbl.setMinimumHeight(22)
        lbl.setStyleSheet("font-size: 12px;")
        row.addWidget(lbl, 0)

        slider = QtWidgets.QSlider(horiz_ori)
        slider.setMinimumHeight(22)
        slider.setRange(-100, 100)
        slider.setValue(0)
        row.addWidget(slider, 1)

        val_lbl = QtWidgets.QLabel("+0°")
        val_lbl.setObjectName("MintTag")
        val_lbl.setFixedWidth(48)
        val_lbl.setMinimumHeight(22)
        row.addWidget(val_lbl, 0)

        slider.valueChanged.connect(
            lambda v, cid=ch_id, dsc=deg_scale: self._on_inline_slider_moved(cid, v / 100.0, dsc)
        )
        if hasattr(self, "_inline_tweak_row_labels"):
            self._inline_tweak_row_labels[ch_id] = lbl
        self._inline_tweak_sliders[ch_id] = (slider, val_lbl, deg_scale)
        return row_w

    def _on_inline_slider_moved(self, ch_id: int, off_val: float, deg_scale: float) -> None:
        if self._suppress_ui_cb:
            return
        clamped = self.engine.set_channel_offset(ch_id, off_val, transmit_now=True)
        if ch_id in self._inline_tweak_sliders:
            self._inline_tweak_sliders[ch_id][1].setText(f"{clamped * deg_scale:+.0f}°")
        if ch_id in (CH_HEAD_TURN, CH_HEAD_NOD, CH_HEAD_TILT):
            self.inline_gimbal.update()
        self._on_external_tweak_updated(sync_inline=False)
        if self._tweak_window_ref is not None and self._tweak_window_ref.is_alive():
            self._tweak_window_ref.sync_sliders_from_engine()

    def _on_inline_tweak_changed(self) -> None:
        self._sync_inline_tweak_sliders()
        self._on_external_tweak_updated(sync_inline=False)
        if self._tweak_window_ref is not None and self._tweak_window_ref.is_alive():
            self._tweak_window_ref.sync_sliders_from_engine()

    def _sync_inline_tweak_sliders(self) -> None:
        if not HAS_QT:
            return
        self._suppress_ui_cb = True
        try:
            for cid, (slider, val_lbl, dsc) in self._inline_tweak_sliders.items():
                off = self.engine.get_channel_offset(cid)
                slider.setValue(int(round(off * 100.0)))
                val_lbl.setText(f"{off * dsc:+.0f}°")
            if hasattr(self, "chk_inline_neck"):
                self.chk_inline_neck.setChecked(self.engine.coupled_head_neck)
            if hasattr(self, "inline_gimbal"):
                self.inline_gimbal.update()
        finally:
            self._suppress_ui_cb = False

    def _on_inline_neck_coupled(self, checked: bool) -> None:
        if self._suppress_ui_cb:
            return
        self.engine.coupled_head_neck = bool(checked)
        self.engine.evaluate_frame(self.engine.current_time)
        self.engine.transmit_current_state()
        self._on_external_tweak_updated()
        msg = _tr("status.neck_coupled_on", "Enabled 45% coupled Neck follow") if checked else _tr("status.neck_coupled_off", "Disabled coupled Neck follow")
        self.notify_user_action(msg, state="ok", toast=True)

    def _reset_head_inline(self) -> None:
        self.engine.reset_channel_offsets(list(HEAD_TWEAK_CHANNEL_IDS), transmit_now=True)
        self._on_external_tweak_updated()
        self.notify_user_action(
            _tr("status.head_reset", "Reset Head & Neck fine-tuning offsets to zero"),
            state="ok",
            toast=True,
            btn=self.btn_h_rst,
            flash_text=_tr("flash.reset", "✓ Reset!"),
        )

    def _reset_wrists_inline(self) -> None:
        self.engine.reset_channel_offsets(list(WRIST_TWEAK_CHANNEL_IDS), transmit_now=True)
        self._on_external_tweak_updated()
        self.notify_user_action(
            _tr("status.wrist_reset", "Reset Left & Right Wrist fine-tuning offsets to zero"),
            state="ok",
            toast=True,
            btn=self.btn_w_rst,
            flash_text=_tr("flash.reset", "✓ Reset!"),
        )

    def _mirror_wrists_inline(self, source_side: str) -> None:
        self.engine.mirror_wrist_offsets(source_side=source_side, transmit_now=True)
        self._on_external_tweak_updated()
        self.notify_user_action(
            _tr("status.wrist_mirrored_l2r", "Copied Left Wrist angles to Right Wrist"),
            state="working",
            toast=True,
            btn=self.btn_w_mir,
            flash_text=_tr("flash.copied", "✓ Copied!"),
        )

    def _reset_all_inline(self) -> None:
        self.engine.reset_channel_offsets(None, transmit_now=True)
        self._on_external_tweak_updated()
        self.notify_user_action(
            _tr("status.all_tweaks_reset", "Reset all 93 channel fine-tuning offsets to zero"),
            state="ok",
            toast=True,
            btn=self.btn_rst_all_inline,
            flash_text=_tr("flash.reset", "✓ Reset!"),
        )

    def _on_external_tweak_updated(self, sync_inline: bool = True) -> None:
        if not HAS_QT or self.win is None:
            return
        if sync_inline:
            self._sync_inline_tweak_sliders()
        cnt = self.engine.get_active_offset_count()
        self.tweak_summary_tag.setText(_tr("stream.tweak_tag_fmt", "✦ Tweaked: {count} axes", count=cnt))
        self._select_quick_tweak_channel(self.selected_tweak_ch_id)
        self._refresh_channel_table()
        self._refresh_live_pose_stage()
        self._refresh_root_telemetry()

    def _open_pose_tweak_window(self) -> None:
        if not HAS_QT or self.win is None:
            return
        self.notify_user_action(_tr("status.studio_opened", "Opened standalone Fine-Tune Studio window"), state="working", toast=True)
        if self._tweak_window_ref is not None and self._tweak_window_ref.is_alive():
            self._tweak_window_ref.show()
            self._tweak_window_ref.raise_()
            self._tweak_window_ref.sync_sliders_from_engine()
            return
        self._tweak_window_ref = MinitoPoseTweakWindow(app=self)

    def _save_tweaked_pose_dialog(self, parent_win=None) -> None:
        if not HAS_QT:
            return
        base_name = self.engine.anim.name if self.engine.anim else "Pose"
        default_fname = f"{base_name}_Tweaked.anim"
        initial_dir = self.avaterpose_root
        if self.category_infos and 0 <= self.selected_category_idx < len(self.category_infos):
            cat_folder = self.category_infos[self.selected_category_idx].folder_path
            if os.path.isdir(cat_folder):
                initial_dir = cat_folder

        dst_path, _ = QtWidgets.QFileDialog.getSaveFileName(
            parent_win or self.win,
            _tr("dialog.save_anim_title", "Save Tweaked Pose as Unity .anim File"),
            os.path.join(initial_dir, default_fname),
            "Unity Animation (*.anim);;All Files (*.*)",
        )
        if not dst_path:
            return
        try:
            clip_title = os.path.splitext(os.path.basename(dst_path))[0]
            saved = self.engine.export_current_pose_to_anim_file(dst_path, clip_name=clip_title)
            self._rescan_avaterpose_folder(keep_selection=True, force_refresh_cache=True)
            self.notify_user_action(
                _tr("status.anim_saved", "Exported tweaked pose animation: {name}", name=os.path.basename(saved)),
                state="ok",
                toast=True,
                btn=self.btn_save_inline,
                flash_text=_tr("flash.saved", "✓ Saved!"),
            )
            QtWidgets.QMessageBox.information(
                parent_win or self.win,
                _tr("dialog.save_anim_ok_title", "Tweaked Pose Saved"),
                _tr("dialog.save_anim_ok_msg", "Saved tweaked pose to:\n\n{path}\n\nand added it to the Pose Gallery!", path=saved),
            )
        except Exception as exc:
            self.notify_user_action(str(exc), state="error", toast=True)
            QtWidgets.QMessageBox.critical(parent_win or self.win, _tr("dialog.save_anim_err_title", "Save Failed"), str(exc))

    def _clear_layout(self, layout) -> None:
        if not HAS_QT or layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _rebuild_category_cards_ui(self) -> None:
        if not HAS_QT or self.win is None:
            return
        self._clear_layout(self.cat_list_vbox)
        for idx, cat_info in enumerate(self.category_infos):
            is_sel = (idx == self.selected_category_idx)
            pix = self.cover_engine.get_category_qpixmap(cat_info, is_dark=self.is_dark_mode, width=68, height=68)
            card = CategoryCardWidget(
                idx=idx,
                cat_info=cat_info,
                is_selected=is_sel,
                pixmap=pix,
                on_click=lambda i=idx: self._select_category_by_index(i, user_clicked=True),
            )
            self.cat_list_vbox.addWidget(card)
        self.cat_list_vbox.addStretch(1)

    def _compute_pose_gallery_columns(self, avail_w_override: Optional[int] = None) -> int:
        is_mega = (self.pose_gallery_mode == "mega")
        card_pitch = 282 if is_mega else 204
        avail_w = int(avail_w_override or 0)
        if avail_w <= 60 and hasattr(self, "pose_scroll"):
            if hasattr(self.pose_scroll, "viewport") and self.pose_scroll.viewport() is not None:
                avail_w = self.pose_scroll.viewport().width()
            if avail_w <= 60:
                avail_w = self.pose_scroll.width()
        if avail_w <= 100:
            return 1 if is_mega else 2
        return max(1, int((avail_w - 8) // card_pitch))

    def _on_pose_gallery_width_changed(self, avail_w: int) -> None:
        if not HAS_QT or self.win is None:
            return
        new_cols = self._compute_pose_gallery_columns(avail_w)
        if new_cols != self._current_pose_grid_cols and self._pose_card_list:
            self._reflow_pose_cards_in_place(new_cols)

    def _reflow_pose_cards_in_place(self, num_cols: int) -> None:
        if not HAS_QT or self.win is None or not self._pose_card_list:
            return
        num_cols = max(1, int(num_cols))
        self._current_pose_grid_cols = num_cols
        while self.pose_grid_layout.count():
            self.pose_grid_layout.takeAt(0)
        for idx, card in enumerate(self._pose_card_list):
            r = idx // num_cols
            c = idx % num_cols
            self.pose_grid_layout.addWidget(card, r, c)
        self.pose_grid_layout.setRowStretch((len(self._pose_card_list) // num_cols) + 1, 1)

    def _rebuild_pose_cards_ui(self) -> None:
        if not HAS_QT or self.win is None:
            return
        self._clear_layout(self.pose_grid_layout)
        self._pose_card_by_path.clear()
        self._pose_card_list.clear()
        is_mega = (self.pose_gallery_mode == "mega")
        num_cols = self._compute_pose_gallery_columns()
        self._current_pose_grid_cols = num_cols
        thumb_w = 256 if is_mega else 180
        thumb_h = 184 if is_mega else 136

        for idx, entry in enumerate(self.filtered_entries):
            is_sel = (entry.filepath == self.selected_pose_filepath)
            pix = None
            if HAS_POSE_THUMBNAILER and pose_thumb is not None:
                pix = pose_thumb.GLOBAL_POSE_THUMB_SERVICE.get_pose_qpixmap_if_cached(
                    entry.filepath, is_dark=self.is_dark_mode, pose_root=self.avaterpose_root, width=thumb_w, height=thumb_h
                )
                if pix is None:
                    self._request_async_pose_thumb(entry.filepath, thumb_w, thumb_h)
            card = PoseCardWidget(
                idx=idx,
                entry=entry,
                is_selected=is_sel,
                pixmap=pix,
                thumb_w=thumb_w,
                thumb_h=thumb_h,
                on_click=self._on_pose_card_clicked,
                on_hover=self._on_pose_card_hovered,
            )
            self._pose_card_by_path[entry.filepath] = card
            self._pose_card_list.append(card)
            r = idx // num_cols
            c = idx % num_cols
            self.pose_grid_layout.addWidget(card, r, c)

        self.pose_grid_layout.setRowStretch((len(self.filtered_entries) // num_cols) + 1, 1)
        self._refresh_live_pose_stage()

    def _update_pose_card_selection_in_place(
        self, old_filepath: Optional[str], new_filepath: Optional[str]
    ) -> None:
        if not HAS_QT or self.win is None:
            return
        if old_filepath and old_filepath != new_filepath:
            old_card = self._pose_card_by_path.get(old_filepath)
            if old_card is not None:
                old_card.set_selected_state(False)
        if new_filepath:
            new_card = self._pose_card_by_path.get(new_filepath)
            if new_card is not None:
                new_card.set_selected_state(True)

    def _refresh_missing_pose_card_thumbnails_in_place(self) -> None:
        if not HAS_QT or self.win is None or not HAS_POSE_THUMBNAILER or pose_thumb is None:
            return
        is_mega = (self.pose_gallery_mode == "mega")
        thumb_w = 256 if is_mega else 180
        thumb_h = 184 if is_mega else 136
        for fp, card in list(self._pose_card_by_path.items()):
            if not card.has_pixmap:
                pix = pose_thumb.GLOBAL_POSE_THUMB_SERVICE.get_pose_qpixmap_if_cached(
                    fp, is_dark=self.is_dark_mode, pose_root=self.avaterpose_root, width=thumb_w, height=thumb_h
                )
                if pix is not None:
                    card.set_thumbnail_pixmap(pix)

    def _on_pose_card_clicked(self, idx: int) -> None:
        if 0 <= idx < len(self.filtered_entries):
            entry = self.filtered_entries[idx]
            prev_filepath = self.selected_pose_filepath
            self.selected_pose_filepath = entry.filepath
            self._rt_preview_override_ch = None
            self._update_pose_card_selection_in_place(prev_filepath, entry.filepath)
            self._load_anim_from_path(entry.filepath, auto_trigger=self.chk_auto_apply.isChecked(), user_clicked=True)

    def _on_col3_tab_changed(self, idx: int) -> None:
        if idx == 1:
            self._refresh_channel_table(force=True)
        if hasattr(self, "col3_tabs"):
            animate_widget_fade_in(self.col3_tabs.widget(idx), 170)
        self._update_drawer_buttons_ui()

    def _on_drawer_tab_button_clicked(self, tab_idx: int) -> None:
        if not HAS_QT or self.win is None:
            return
        if not self.col3_drawer_expanded:
            self._set_col3_drawer_state(expanded=True, tab_index=tab_idx)
        elif self.col3_tabs.currentIndex() == tab_idx:
            self._set_col3_drawer_state(expanded=False)
        else:
            self.col3_tabs.setCurrentIndex(tab_idx)
            self._update_drawer_buttons_ui()

    def _set_col3_drawer_state(
        self,
        expanded: bool,
        tab_index: Optional[int] = None,
        refresh_stage: bool = True,
        notify: bool = True,
    ) -> None:
        """
        Expands or collapses the bottom detail drawer with a smooth `200ms` `OutCubic` splitter transition
        (`desktop-app-ui-standards-v2` Step 4).
        """
        self.col3_drawer_expanded = bool(expanded)
        if not HAS_QT or self.win is None:
            return
        if tab_index is not None and hasattr(self, "col3_tabs"):
            self.col3_tabs.setCurrentIndex(int(tab_index))

        if hasattr(self, "col3_tabs") and hasattr(self, "drawer_panel") and hasattr(self, "col3_vsplitter"):
            total_h = max(600, self.col3_vsplitter.height() or 680)
            if self.col3_drawer_expanded:
                self.col3_tabs.setVisible(True)
                self.drawer_panel.setMinimumHeight(210)
                self.drawer_panel.setMaximumHeight(16777215)
                self.live_stage_lbl.setMinimumHeight(190)
                self.live_stage_lbl.setMaximumHeight(16777215)
                self.col3_vsplitter.setStretchFactor(0, 4)
                self.col3_vsplitter.setStretchFactor(1, 6)
                target_drawer_h = int(total_h * 0.58)
                start_drawer_h = 44
                if self.col3_tabs.currentIndex() == 1:
                    self._refresh_channel_table(force=True)
                animate_widget_fade_in(self.col3_tabs, 180)
            else:
                self.col3_tabs.setVisible(False)
                self.drawer_panel.setFixedHeight(44)
                self.live_stage_lbl.setMinimumHeight(360)
                self.live_stage_lbl.setMaximumHeight(16777215)
                self.col3_vsplitter.setStretchFactor(0, 1)
                self.col3_vsplitter.setStretchFactor(1, 0)
                start_drawer_h = int(total_h * 0.58)
                target_drawer_h = 44

            if hasattr(self.col3_vsplitter, "setSizes"):
                if notify and hasattr(QtCore, "QVariantAnimation"):
                    try:
                        if self._drawer_anim is not None:
                            self._drawer_anim.stop()
                        anim = QtCore.QVariantAnimation(self.win)
                        anim.setDuration(190)
                        anim.setStartValue(start_drawer_h)
                        anim.setEndValue(target_drawer_h)
                        if hasattr(QtCore, "QEasingCurve"):
                            curve = (
                                QtCore.QEasingCurve.Type.OutCubic
                                if hasattr(QtCore.QEasingCurve, "Type")
                                else QtCore.QEasingCurve.OutCubic
                            )
                            anim.setEasingCurve(curve)
                        anim.valueChanged.connect(
                            lambda dh, th=total_h: self.col3_vsplitter.setSizes([max(180, th - int(dh)), int(dh)])
                        )
                        anim.start()
                        self._drawer_anim = anim
                    except Exception:
                        self.col3_vsplitter.setSizes([max(180, total_h - target_drawer_h), target_drawer_h])
                else:
                    self.col3_vsplitter.setSizes([max(180, total_h - target_drawer_h), target_drawer_h])

        self._update_drawer_buttons_ui()
        self._live_stage_sig = None
        if refresh_stage:
            self._refresh_live_pose_stage(force=True)
        if notify:
            msg = (
                _tr("status.drawer_expanded", "Expanded bottom fine-tune & 93-channel detail drawer")
                if self.col3_drawer_expanded
                else _tr("status.drawer_collapsed", "Collapsed bottom drawer to maximize 3D Preview Stage")
            )
            self.notify_user_action(msg, state="ok", toast=False)

    def _update_drawer_buttons_ui(self) -> None:
        if not HAS_QT or self.win is None or not hasattr(self, "btn_drawer_tweak"):
            return
        cur_tab = self.col3_tabs.currentIndex() if hasattr(self, "col3_tabs") else 0
        if self.col3_drawer_expanded:
            if cur_tab == 0:
                self.btn_drawer_tweak.setText(_tr("drawer.collapse_tweak", "▼ 🎛️ Head & Wrist Tune (Collapse)"))
                self.btn_drawer_tweak.setObjectName("BtnPink")
                self.btn_drawer_channels.setText(_tr("drawer.tab_channels", "📊 93 Channels"))
                self.btn_drawer_channels.setObjectName("")
            else:
                self.btn_drawer_tweak.setText(_tr("drawer.tab_tweak", "🎛️ Head & Wrist Tune"))
                self.btn_drawer_tweak.setObjectName("")
                self.btn_drawer_channels.setText(_tr("drawer.collapse_channels", "▼ 📊 93 Channels (Collapse)"))
                self.btn_drawer_channels.setObjectName("BtnMint")
            self.btn_drawer_toggle.setText(_tr("drawer.btn_push_down", "▼ Collapse (Maximize 3D)"))
            self.btn_drawer_toggle.setObjectName("BtnPinkSoft")
        else:
            self.btn_drawer_tweak.setText(_tr("drawer.expand_tweak", "▲ Expand: 🎛️ Head & Wrist Tune"))
            self.btn_drawer_tweak.setObjectName("BtnPinkSoft")
            self.btn_drawer_channels.setText(_tr("drawer.expand_channels", "▲ Expand: 📊 93 Channels"))
            self.btn_drawer_channels.setObjectName("BtnMintSoft")
            self.btn_drawer_toggle.setText(_tr("drawer.btn_pull_up", "▲ Pull Up Details"))
            self.btn_drawer_toggle.setObjectName("")
        _repolish_widget(self.btn_drawer_tweak)
        _repolish_widget(self.btn_drawer_channels)
        _repolish_widget(self.btn_drawer_toggle)

    def _on_live_stage_resized(self, _w: int, _h: int) -> None:
        self._live_stage_sig = None
        self._refresh_live_pose_stage(force=True)

    def _get_stage_target_dimensions(self) -> Tuple[int, int]:
        w, h = 0, 0
        if HAS_QT and hasattr(self, "live_stage_lbl") and self.live_stage_lbl is not None:
            w = int(self.live_stage_lbl.width())
            h = int(self.live_stage_lbl.height())
        if w > 140 and h > 120:
            if self.col3_drawer_expanded:
                return (max(280, w - 6), max(190, h - 6))
            return (max(348, w - 6), max(420, h - 6))
        if self.col3_drawer_expanded:
            return (310, 210)
        return (356, 440)

    def _on_rt_gpu_toggled(self, checked: bool) -> None:
        if HAS_POSE_THUMBNAILER and pose_thumb is not None and hasattr(pose_thumb, "GLOBAL_GPU_ACCEL"):
            pose_thumb.GLOBAL_GPU_ACCEL.set_enabled(bool(checked), persist=True)
        self._live_stage_sig = None
        self._update_db_idle_status_ui()
        self._refresh_live_pose_stage(force=True)
        msg = _tr("status.gpu_on", "Enabled GPU hardware acceleration") if checked else _tr("status.gpu_off", "Switched to CPU vector rendering")
        self.notify_user_action(msg, state="ok" if checked else "working", toast=True)

    def _on_rt_mirror_toggled(self, checked: bool) -> None:
        self.rt_mirror_view = bool(checked)
        self._live_stage_sig = None
        self._refresh_live_pose_stage(force=True)
        msg = _tr("status.mirror_cam_on", "Switched 3D Stage to Mirror Camera view") if checked else _tr("status.mirror_cam_off", "Switched 3D Stage to 3rd-Person Front view")
        self.notify_user_action(msg, state="working" if checked else "ok", toast=True)

    def _on_rt_enable_toggled(self, checked: bool) -> None:
        self.rt_stage_enabled = bool(checked)
        self._live_stage_sig = None
        if not self.rt_stage_enabled and hasattr(self, "rt_fps_badge"):
            self.rt_fps_badge.setText(_tr("stage.static_mode_badge", "🖼️ Static Mode"))
        self._refresh_live_pose_stage(force=True)
        msg = _tr("status.rt_stage_on", "Enabled Real-Time 3D VRM Preview Stage") if checked else _tr("status.rt_stage_off", "Switched to static thumbnail preview mode")
        self.notify_user_action(msg, state="ok" if checked else "working", toast=True)

    def _on_rt_res_combo_changed(self, idx: int) -> None:
        if not HAS_QT or not hasattr(self, "rt_res_combo") or self._suppress_ui_cb:
            return
        preset = self.rt_res_combo.itemData(idx)
        if preset:
            self.rt_resolution_preset = str(preset)
            self._live_stage_sig = None
            self._refresh_live_pose_stage(force=True)
            res_txt = self.rt_res_combo.currentText()
            self.notify_user_action(_tr("status.res_changed", "Changed 3D Stage render resolution: {res}", res=res_txt), state="ok", toast=True)

    def _on_rt_camera_dragged(self, yaw_deg: float, pitch_deg: float, zoom: float) -> None:
        self.rt_cam_yaw_deg = yaw_deg
        self.rt_cam_pitch_deg = pitch_deg
        self.rt_cam_zoom = zoom
        self._refresh_live_pose_stage(force=True)

    def _reset_rt_camera(self) -> None:
        self.rt_cam_yaw_deg = 0.0
        self.rt_cam_pitch_deg = 0.0
        self.rt_cam_zoom = 1.0
        if HAS_QT and hasattr(self, "live_stage_lbl"):
            self.live_stage_lbl.yaw_deg = 0.0
            self.live_stage_lbl.pitch_deg = 0.0
            self.live_stage_lbl.zoom = 1.0
        self._refresh_live_pose_stage(force=True)
        self.notify_user_action(
            _tr("status.cam_reset", "Reset 3D Stage camera orbit and zoom"),
            state="ok",
            toast=True,
            btn=self.btn_reset_cam,
            flash_text=_tr("flash.reset", "✓ Reset!"),
        )

    def _on_pose_card_hovered(self, idx: int) -> None:
        if idx < 0:
            self.hovered_pose_idx = None
            self._rt_preview_override_ch = None
            return
        self.hovered_pose_idx = idx

    def _apply_completed_stage_frame(self, res: Dict[str, Any]) -> None:
        if not HAS_QT or self.win is None or not HAS_POSE_THUMBNAILER or pose_thumb is None:
            return
        pil_im = res.get("pil_im")
        if pil_im is None:
            return
        elapsed_ms = float(res.get("elapsed_ms", 0.0))
        pose_name = str(res.get("pose_name", "Pose"))
        off_cnt = int(res.get("off_cnt", 0))
        yaw_deg = float(res.get("yaw_deg", 0.0))

        self.rt_last_frame_ms = elapsed_ms
        inst_fps = 1000.0 / max(0.5, elapsed_ms)
        self.rt_ema_fps = self.rt_ema_fps * 0.75 + inst_fps * 0.25

        rw, rh = pil_im.size
        if hasattr(self, "rt_fps_badge"):
            gpu_tag = (
                pose_thumb.GLOBAL_GPU_ACCEL.get_short_badge()
                if (HAS_POSE_THUMBNAILER and pose_thumb is not None and hasattr(pose_thumb, "GLOBAL_GPU_ACCEL"))
                else "3D"
            )
            self.rt_fps_badge.setText(f"🚀 {gpu_tag} · {rw}×{rh} · {self.rt_ema_fps:.0f} FPS ({elapsed_ms:.1f}ms)")

        cam_tag = f"Yaw {yaw_deg:+.0f}°" if abs(yaw_deg) > 0.5 else _tr("stage.cam_drag_hint", "Drag Orbit")
        mir_tag = _tr("stage.mirror_badge", " · 🪞Mirrored") if self.engine.pose_mirrored else ""
        twk_tag = _tr("stage.tweak_badge_fmt", " · ✦{count}ch", count=off_cnt) if off_cnt > 0 else ""
        self.stage_title_lbl.setText(
            _tr("stage.title_live_fmt", "💃 {name} · {cam}{mirror}{tweak}", name=_elide_label_text(pose_name, 14), cam=cam_tag, mirror=mir_tag, tweak=twk_tag)
        )

        pix = pose_thumb.pil_to_qpixmap(pil_im)
        if pix is not None:
            self.live_stage_lbl.setPixmap(pix)
            self.live_stage_lbl.setText("")

        if self.rt_auto_downgrade and elapsed_ms > 85.0:
            self._rt_slow_frame_streak += 1
            if self._rt_slow_frame_streak >= 5:
                self._rt_slow_frame_streak = 0
                downgrade_order = ["ultra_crisp", "native", "balanced", "fast"]
                if self.rt_resolution_preset in downgrade_order:
                    cur_i = downgrade_order.index(self.rt_resolution_preset)
                    if cur_i + 1 < len(downgrade_order):
                        next_preset = downgrade_order[cur_i + 1]
                        self.rt_resolution_preset = next_preset
                        for c_idx in range(self.rt_res_combo.count()):
                            if self.rt_res_combo.itemData(c_idx) == next_preset:
                                self.rt_res_combo.setCurrentIndex(c_idx)
                                break
        else:
            self._rt_slow_frame_streak = 0

    def _poll_async_stage_worker(self) -> None:
        if self._async_stage_worker is None:
            return
        res = self._async_stage_worker.pop_completed_result()
        if res is not None:
            self._apply_completed_stage_frame(res)

    def _refresh_live_pose_stage(self, force: bool = False, sync_immediate: bool = False) -> None:
        if not HAS_QT or self.win is None or not HAS_POSE_THUMBNAILER or pose_thumb is None:
            return
        canon_w, canon_h = self._get_stage_target_dimensions()

        if not self.rt_stage_enabled:
            target_entry: Optional[PoseFileEntry] = None
            if self.selected_pose_filepath:
                for e in self.filtered_entries:
                    if e.filepath == self.selected_pose_filepath:
                        target_entry = e
                        break
            if target_entry is None and self.filtered_entries:
                target_entry = self.filtered_entries[0]
            if target_entry is not None:
                self.stage_title_lbl.setText(_tr("stage.title_static_fmt", "🖼️ Static Thumb: {name}", name=_elide_label_text(target_entry.display_name, 18)))
                pix = pose_thumb.GLOBAL_POSE_THUMB_SERVICE.get_pose_qpixmap_if_cached(
                    target_entry.filepath, is_dark=self.is_dark_mode, pose_root=self.avaterpose_root, width=canon_w, height=canon_h
                )
                if pix is None:
                    pix = pose_thumb.GLOBAL_POSE_THUMB_SERVICE.get_pose_qpixmap_if_cached(
                        target_entry.filepath, is_dark=self.is_dark_mode, pose_root=self.avaterpose_root, width=180, height=136
                    )
                    self._request_async_pose_thumb(target_entry.filepath, canon_w, canon_h)
                if pix is not None:
                    self.live_stage_lbl.setPixmap(pix)
                    self.live_stage_lbl.setText("")
            return

        ch_source = self.engine.current_values
        state_sig = hash((
            self.is_dark_mode,
            self.rt_resolution_preset,
            canon_w,
            canon_h,
            self.rt_mirror_view,
            round(self.rt_cam_yaw_deg, 1),
            round(self.rt_cam_pitch_deg, 1),
            round(self.rt_cam_zoom, 2),
            tuple((k, round(v, 3)) for k, v in sorted(ch_source.items())),
        ))
        if not force and self._live_stage_sig == state_sig:
            return
        self._live_stage_sig = state_sig

        rt_eng = pose_thumb.GLOBAL_POSE_THUMB_SERVICE.renderer.get_realtime_stage_engine()
        if rt_eng is None:
            return

        pose_name = self.engine.anim.name if self.engine.anim else "Pose"
        off_cnt = self.engine.get_active_offset_count()
        cam_tag = f"Yaw {self.rt_cam_yaw_deg:+.0f}°" if abs(self.rt_cam_yaw_deg) > 0.5 else _tr("stage.cam_drag_hint", "Drag Orbit")
        mir_tag = _tr("stage.mirror_badge", " · 🪞Mirrored") if self.engine.pose_mirrored else ""
        twk_tag = _tr("stage.tweak_badge_fmt", " · ✦{count}ch", count=off_cnt) if off_cnt > 0 else ""
        self.stage_title_lbl.setText(
            _tr("stage.title_live_fmt", "💃 {name} · {cam}{mirror}{tweak}", name=_elide_label_text(pose_name, 14), cam=cam_tag, mirror=mir_tag, tweak=twk_tag)
        )

        has_initial_pix = (
            hasattr(self, "live_stage_lbl")
            and self.live_stage_lbl.pixmap() is not None
            and not self.live_stage_lbl.pixmap().isNull()
        )
        if sync_immediate or not has_initial_pix or self._async_stage_worker is None:
            pil_im, elapsed_ms = rt_eng.render_realtime_frame(
                dict(ch_source),
                preset_key=self.rt_resolution_preset,
                out_w=canon_w,
                out_h=canon_h,
                is_dark=self.is_dark_mode,
                yaw_offset_deg=self.rt_cam_yaw_deg,
                pitch_offset_deg=self.rt_cam_pitch_deg,
                zoom=self.rt_cam_zoom,
                mirror_view=self.rt_mirror_view,
            )
            self._apply_completed_stage_frame({
                "pil_im": pil_im,
                "elapsed_ms": elapsed_ms,
                "preset_key": self.rt_resolution_preset,
                "pose_name": pose_name,
                "off_cnt": off_cnt,
                "yaw_deg": self.rt_cam_yaw_deg,
                "state_sig": state_sig,
            })
        else:
            self._async_stage_worker.submit_job({
                "rt_eng": rt_eng,
                "channels": dict(ch_source),
                "preset_key": self.rt_resolution_preset,
                "out_w": canon_w,
                "out_h": canon_h,
                "is_dark": self.is_dark_mode,
                "yaw_deg": self.rt_cam_yaw_deg,
                "pitch_deg": self.rt_cam_pitch_deg,
                "zoom": self.rt_cam_zoom,
                "mirror_view": self.rt_mirror_view,
                "pose_name": pose_name,
                "off_cnt": off_cnt,
                "state_sig": state_sig,
            })

    def _muscle_matches_filter(self, m: MuscleDef) -> bool:
        if self.selected_muscle_group == "ALL":
            return True
        if self.selected_muscle_group == "Fingers":
            return m.group in ("Left Hand", "Right Hand")
        return m.group == self.selected_muscle_group

    def _set_muscle_group_filter(self, group_key: str) -> None:
        self.selected_muscle_group = group_key
        for k, btn in self.group_buttons.items():
            btn.setObjectName("BtnMint" if k == group_key else "BtnCompact")
            _repolish_widget(btn)
        self._populate_channel_table_rows()
        self._refresh_channel_table(force=True)
        self.notify_user_action(
            _tr("status.filter_group_fmt", "Filtered 93-channel table by group: {group}", group=group_key),
            state="ok",
            toast=False,
        )

    def _populate_channel_table_rows(self) -> None:
        if not HAS_QT or self.win is None:
            return
        filtered = [m for m in MUSCLE_TABLE if self._muscle_matches_filter(m)]
        self.ch_table.setRowCount(len(filtered))
        self._table_row_by_ch: Dict[int, int] = {}
        for row_idx, m in enumerate(filtered):
            self._table_row_by_ch[m.channel_id] = row_idx
            self.ch_table.setItem(row_idx, 0, QtWidgets.QTableWidgetItem(f"{m.channel_id:02d}"))
            self.ch_table.setItem(row_idx, 1, QtWidgets.QTableWidgetItem(m.group))
            self.ch_table.setItem(row_idx, 2, QtWidgets.QTableWidgetItem(m.human_name))
            self.ch_table.setItem(row_idx, 3, QtWidgets.QTableWidgetItem("-"))
            self.ch_table.setItem(row_idx, 4, QtWidgets.QTableWidgetItem("+0.000"))

    def _format_channel_status_label(self, ch_id: int, active_set: set) -> str:
        eff_off = self.engine.get_effective_channel_offset(ch_id)
        if abs(eff_off) > 1e-4:
            return _tr("channels.status_tweaked_fmt", "✦ Tune({val:+.2f})", val=eff_off)
        return _tr("channels.status_curve", "● Curve") if ch_id in active_set else _tr("channels.status_rest", "Rest Pose")

    def _refresh_channel_table(self, force: bool = False) -> None:
        if not HAS_QT or self.win is None or not self.engine.anim:
            return
        if not force and (not getattr(self, "col3_drawer_expanded", False) or (hasattr(self, "col3_tabs") and self.col3_tabs.currentIndex() != 1)):
            return
        active_set = set(self.engine.anim.curves.keys())
        for ch_id, row_idx in getattr(self, "_table_row_by_ch", {}).items():
            status_str = self._format_channel_status_label(ch_id, active_set)
            val = self.engine.current_values.get(ch_id, 0.0)
            st_item = self.ch_table.item(row_idx, 3)
            val_item = self.ch_table.item(row_idx, 4)
            if st_item is not None:
                st_item.setText(status_str)
            if val_item is not None:
                val_item.setText(f"{val:+.3f}")

    def _on_table_row_selected(self) -> None:
        items = self.ch_table.selectedItems()
        if not items:
            return
        row_idx = items[0].row()
        ch_item = self.ch_table.item(row_idx, 0)
        if ch_item is None:
            return
        try:
            ch_id = int(ch_item.text())
            self._select_quick_tweak_channel(ch_id)
        except ValueError:
            pass

    def _select_quick_tweak_channel(self, ch_id: int) -> None:
        if not HAS_QT or self.win is None or not (1 <= ch_id <= len(MUSCLE_TABLE)):
            return
        self.selected_tweak_ch_id = ch_id
        m = MUSCLE_TABLE[ch_id - 1]
        self.quick_ch_lbl.setText(f"🎯 CH{ch_id:02d} {_elide_label_text(m.human_name, 13)}")
        cur_off = self.engine.get_channel_offset(ch_id)
        self._suppress_ui_cb = True
        try:
            self.quick_ch_slider.setValue(int(round(cur_off * 100.0)))
            self.quick_ch_val_lbl.setText(f"{cur_off:+.2f}")
        finally:
            self._suppress_ui_cb = False

    def _on_quick_table_slider_changed(self, int_val: int) -> None:
        if self._suppress_ui_cb:
            return
        off = int_val / 100.0
        ch_id = self.selected_tweak_ch_id
        self.quick_ch_val_lbl.setText(f"{off:+.2f}")
        self.engine.set_channel_offset(ch_id, off, transmit_now=True)
        self._sync_inline_tweak_sliders()
        self._on_external_tweak_updated(sync_inline=False)
        if self._tweak_window_ref is not None and self._tweak_window_ref.is_alive():
            self._tweak_window_ref.sync_sliders_from_engine()

    def _reset_selected_table_channel(self) -> None:
        ch_id = self.selected_tweak_ch_id
        self.engine.set_channel_offset(ch_id, 0.0, transmit_now=True)
        self._on_external_tweak_updated()
        if self._tweak_window_ref is not None and self._tweak_window_ref.is_alive():
            self._tweak_window_ref.sync_sliders_from_engine()
        self.notify_user_action(
            _tr("status.channel_reset_fmt", "Reset fine-tuning offset for channel CH{ch:02d}", ch=ch_id),
            state="ok",
            toast=True,
        )

    def _select_category_by_index(self, idx: int, user_clicked: bool = False) -> None:
        if not self.category_infos:
            self.current_category_entries = []
            self._rebuild_category_cards_ui()
            self._filter_anim_list()
            return
        idx = max(0, min(len(self.category_infos) - 1, idx))
        self.selected_category_idx = idx
        self.selected_category_name = self.category_infos[idx].category_name
        self.current_category_entries = list(self.category_infos[idx].entries)
        self._rebuild_category_cards_ui()
        self._filter_anim_list()
        self._schedule_low_priority_category_warmup(self.current_category_entries)
        if user_clicked:
            self.notify_user_action(
                _tr(
                    "status.category_selected",
                    "Selected category: '{cat}' ({count} poses)",
                    cat=self.selected_category_name,
                    count=len(self.current_category_entries),
                ),
                state="working",
                toast=True,
            )

    def _filter_category_list(self, preferred_cat_name: Optional[str] = None) -> None:
        target_name = preferred_cat_name if preferred_cat_name is not None else self.selected_category_name
        query = self.cat_search_edit.text() if (HAS_QT and hasattr(self, "cat_search_edit")) else ""
        self.category_infos = filter_categories_by_query(self.all_category_infos, query)
        if self.category_infos:
            chosen_idx = 0
            if target_name:
                for i, cat in enumerate(self.category_infos):
                    if cat.category_name == target_name:
                        chosen_idx = i
                        break
            self._select_category_by_index(chosen_idx, user_clicked=False)
        else:
            self.current_category_entries = []
            self._rebuild_category_cards_ui()
            self._filter_anim_list()

    def _filter_anim_list(self) -> None:
        keyword = self.pose_search_edit.text().strip().lower() if (HAS_QT and hasattr(self, "pose_search_edit")) else ""
        self.filtered_entries = [
            e for e in self.current_category_entries
            if not keyword or keyword in e.display_name.lower() or keyword in e.category.lower()
        ]
        self.hovered_pose_idx = None
        if self.selected_pose_filepath is None and self.filtered_entries:
            first_fp = self.filtered_entries[0].filepath
            self.selected_pose_filepath = first_fp
            try:
                parsed = GLOBAL_CACHE_MANAGER.load_or_parse_anim(first_fp, pose_root=self.avaterpose_root)
                if parsed.curves:
                    self.engine.load_animation(parsed, force_resync=True)
                    if HAS_QT and self.win is not None and hasattr(self, "active_pose_lbl"):
                        self.active_pose_lbl.setText(
                            _tr("stream.active_pose_fmt", "{name} · {count}/93 ch · {dur:.2f}s · {fmt}", name=parsed.name, count=len(parsed.curves), dur=parsed.duration, fmt=parsed.source_format)
                        )
            except Exception:
                pass
        self._rebuild_pose_cards_ui()

    def _on_rescan_button_clicked(self) -> None:
        self._rescan_avaterpose_folder(keep_selection=True, force_refresh_cache=True)
        self.notify_user_action(
            _tr("status.rescan_done", "Rescanned pose library: {cats} categories ready", cats=len(self.all_category_infos)),
            state="ok",
            toast=True,
            btn=self.btn_rescan,
            flash_text="✓",
        )

    def _rescan_avaterpose_folder(
        self,
        keep_selection: bool = False,
        custom_dir: Optional[str] = None,
        force_refresh_cache: bool = False,
    ) -> None:
        prev_cat = self.selected_category_name if keep_selection else None
        self.avaterpose_root = get_avaterpose_root_dir(custom_dir=custom_dir)
        if HAS_QT and hasattr(self, "dir_path_lbl"):
            self.dir_path_lbl.setText(f"📂 {_elide_label_text(self.avaterpose_root, 36)}")
        self.all_category_infos = scan_avaterpose_categories_with_covers(
            self.avaterpose_root, use_cache=not force_refresh_cache
        )
        self.categories_map = {
            c.category_name: c.entries for c in self.all_category_infos if not c.is_all_bucket
        }
        self._filter_category_list(preferred_cat_name=prev_cat)

    def _request_async_pose_thumb(self, anim_filepath: str, width: int, height: int) -> None:
        if not HAS_POSE_THUMBNAILER or pose_thumb is None:
            return
        queue_list = getattr(self, "_async_thumb_queue", None)
        if queue_list is None:
            queue_list = []
            self._async_thumb_queue = queue_list
            self._async_thumb_worker_active = False

        key = (anim_filepath, int(width), int(height), bool(self.is_dark_mode))
        if key in queue_list:
            return
        queue_list.append(key)
        if getattr(self, "_async_thumb_worker_active", False):
            return
        self._async_thumb_worker_active = True

        def _worker():
            if HAS_POSE_THUMBNAILER and pose_thumb is not None:
                pose_thumb.lower_current_thread_priority()
            try:
                while queue_list:
                    if HAS_POSE_THUMBNAILER and pose_thumb is not None:
                        while (time.monotonic() - getattr(pose_thumb, "GLOBAL_STAGE_LAST_ACTIVE_TS", 0.0)) < 0.18:
                            time.sleep(0.08)
                    fp, w, h, dark_flag = queue_list.pop(0)
                    try:
                        parsed = GLOBAL_CACHE_MANAGER.load_or_parse_anim(fp, pose_root=self.avaterpose_root)
                        rest_map = {m.channel_id: m.rest_value for m in MUSCLE_TABLE}
                        ch_vals = pose_thumb.evaluate_anim_representative_channels(parsed, rest_map)
                        pose_thumb.GLOBAL_POSE_THUMB_SERVICE.get_or_create_pose_pil_image(
                            fp, ch_vals, is_dark=dark_flag, width=w, height=h, pose_root=self.avaterpose_root
                        )
                        if HAS_QT and self.win is not None:
                            QtCore.QTimer.singleShot(0, self._on_warmup_progress_ui)
                    except Exception:
                        pass
                    time.sleep(0.04)
            finally:
                self._async_thumb_worker_active = False

        threading.Thread(target=_worker, daemon=True).start()

    def _schedule_low_priority_category_warmup(self, entries: List[PoseFileEntry]) -> None:
        if not entries or not HAS_POSE_THUMBNAILER or pose_thumb is None:
            return
        uncached = [
            e for e in entries
            if pose_thumb.GLOBAL_POSE_THUMB_SERVICE.get_pose_pil_if_cached(
                e.filepath, is_dark=self.is_dark_mode, pose_root=self.avaterpose_root, width=180, height=136
            ) is None
        ][:12]
        if not uncached:
            self._update_db_idle_status_ui()
            return
        GLOBAL_CACHE_MANAGER.start_background_warmup(
            self.avaterpose_root,
            uncached,
            on_complete=lambda: QtCore.QTimer.singleShot(0, self._on_warmup_finished_ui) if (HAS_QT and self.win) else None,
            on_progress=lambda _d, _t: QtCore.QTimer.singleShot(0, self._on_warmup_progress_ui) if (HAS_QT and self.win) else None,
            on_tqdm=lambda snap: QtCore.QTimer.singleShot(0, lambda s=snap: self._on_tqdm_snapshot_ui(s)) if (HAS_QT and self.win) else None,
            is_streaming_fn=lambda: bool(self.engine.pose_enabled or self.engine.is_playing),
            max_thumb_batch=12,
            micro_batch_size=3,
            active_dark_mode=self.is_dark_mode,
        )

    def _on_tqdm_snapshot_ui(self, snap) -> None:
        if not HAS_QT or self.win is None:
            return
        animate_progress_bar(self.tqdm_progress_bar, int(round(float(getattr(snap, "percent", 0.0)))), 150)
        self.tqdm_status_lbl.setText(f"📊 {getattr(snap, 'formatted_bar', '')}")

    def _update_db_idle_status_ui(self) -> None:
        if not HAS_QT or self.win is None:
            return
        animate_progress_bar(self.tqdm_progress_bar, 100, 150)
        if HAS_POSE_THUMBNAILER and pose_thumb is not None:
            st = pose_thumb.GLOBAL_POSE_DB.get_stats(self.avaterpose_root)
            gpu_str = (
                pose_thumb.GLOBAL_GPU_ACCEL.get_short_badge()
                if hasattr(pose_thumb, "GLOBAL_GPU_ACCEL")
                else "Ready"
            )
            self.tqdm_status_lbl.setText(
                _tr("col2.db_ready_stats_fmt", "🗄️ SQLite DB ({db}): {anims} poses / {thumbs} thumbs · 🚀 {gpu}", db=os.path.basename(str(st["db_path"])), anims=st["animations"], thumbs=st["pose_thumbnails"], gpu=gpu_str)
            )

    def _on_warmup_progress_ui(self) -> None:
        now = time.monotonic()
        if now - getattr(self, "_last_prog_redraw_ts", 0.0) < 0.25:
            return
        self._last_prog_redraw_ts = now
        self._refresh_missing_pose_card_thumbnails_in_place()

    def _on_warmup_finished_ui(self) -> None:
        self._update_db_idle_status_ui()
        self._refresh_missing_pose_card_thumbnails_in_place()

    def _toggle_pose_gallery_mode(self) -> None:
        if self.pose_gallery_mode == "grid":
            self.pose_gallery_mode = "mega"
            self.btn_gallery_mode.setText(_tr("col2.btn_gallery_grid", "🖼️ Multi-Col"))
            msg = _tr("status.gallery_mode_mega", "Switched gallery to Mega View (256×184)")
        else:
            self.pose_gallery_mode = "grid"
            self.btn_gallery_mode.setText(_tr("col2.btn_gallery_mega", "🌟 Mega View"))
            msg = _tr("status.gallery_mode_grid", "Switched gallery to Responsive Multi-Col View (180×136)")
        self._rebuild_pose_cards_ui()
        animate_widget_fade_in(self.pose_grid_container, 180)
        self.notify_user_action(msg, state="ok", toast=True)

    def _set_selected_category_cover(self) -> None:
        if not HAS_QT or not self.category_infos:
            return
        cat_info = self.category_infos[self.selected_category_idx]
        os.makedirs(cat_info.folder_path, exist_ok=True)
        src_img, _ = QtWidgets.QFileDialog.getOpenFileName(
            self.win,
            _tr("dialog.choose_cover_title", "Choose 1:1 Square Cover Image (cover.jpg) for '{cat}'", cat=cat_info.category_name),
            cat_info.folder_path,
            "Image Files (*.jpg *.jpeg *.png *.webp *.bmp);;All Files (*.*)",
        )
        if not src_img:
            return
        dst_cover = os.path.join(cat_info.folder_path, "cover.jpg")
        try:
            if HAS_PIL:
                with Image.open(src_img) as im:
                    im.convert("RGB").save(dst_cover, format="JPEG", quality=92)
            else:
                shutil.copy2(src_img, dst_cover)
            self.cover_engine.clear_cache()
            self._rescan_avaterpose_folder(keep_selection=True)
            self.notify_user_action(
                _tr("status.cover_updated", "Updated 1:1 cover image for category '{cat}'", cat=cat_info.category_name),
                state="ok",
                toast=True,
                btn=self.btn_set_cover,
                flash_text=_tr("flash.saved", "✓ Saved!"),
            )
        except Exception as exc:
            self.notify_user_action(str(exc), state="error", toast=True)
            QtWidgets.QMessageBox.critical(self.win, _tr("dialog.choose_cover_err_title", "Cover Update Failed"), str(exc))

    def _choose_custom_avaterpose_folder(self) -> None:
        if not HAS_QT:
            return
        picked = QtWidgets.QFileDialog.getExistingDirectory(
            self.win,
            _tr("dialog.choose_dir_title", "Select Pose Library Folder (AvaterPose)"),
            self.avaterpose_root if os.path.isdir(self.avaterpose_root) else get_application_base_dir(),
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
        self.notify_user_action(
            _tr("status.folder_updated", "Switched pose library folder: {path}", path=os.path.basename(resolved)),
            state="ok",
            toast=True,
        )

    def _create_local_avaterpose_folder_ui(self) -> None:
        try:
            local_dir = create_local_avaterpose_dir(populate_samples=True)
            self.cover_engine.clear_cache()
            self._rescan_avaterpose_folder(keep_selection=False, custom_dir=local_dir)
            self.notify_user_action(
                _tr("status.folder_updated", "Switched pose library folder: {path}", path=local_dir),
                state="ok",
                toast=True,
            )
            if HAS_QT:
                QtWidgets.QMessageBox.information(
                    self.win,
                    _tr("dialog.local_dir_ok_title", "Local AvaterPose Folder Ready"),
                    _tr("dialog.local_dir_ok_msg", "Created and switched to local AvaterPose folder:\n\n{path}", path=local_dir),
                )
        except Exception as exc:
            self.notify_user_action(str(exc), state="error", toast=True)
            if HAS_QT:
                QtWidgets.QMessageBox.critical(self.win, _tr("dialog.load_err_title", "Error"), str(exc))

    def _rebuild_cache_ui(self) -> None:
        GLOBAL_CACHE_MANAGER.clear_all_caches(self.avaterpose_root)
        self.cover_engine.clear_cache()
        self._rescan_avaterpose_folder(keep_selection=True, force_refresh_cache=True)
        all_entries = self.all_category_infos[0].entries if self.all_category_infos else []
        GLOBAL_CACHE_MANAGER.start_background_warmup(
            self.avaterpose_root,
            all_entries,
            on_complete=lambda: QtCore.QTimer.singleShot(0, self._on_warmup_finished_ui) if (HAS_QT and self.win) else None,
            on_progress=lambda _d, _t: QtCore.QTimer.singleShot(0, self._on_warmup_progress_ui) if (HAS_QT and self.win) else None,
            on_tqdm=lambda snap: QtCore.QTimer.singleShot(0, lambda s=snap: self._on_tqdm_snapshot_ui(s)) if (HAS_QT and self.win) else None,
            is_streaming_fn=lambda: bool(self.engine.pose_enabled or self.engine.is_playing),
            max_thumb_batch=0,
            micro_batch_size=3,
            active_dark_mode=self.is_dark_mode,
        )

    def _open_vrm_thumbnailer_window(self) -> None:
        if not HAS_POSE_THUMBNAILER or pose_thumb is None:
            return
        self.notify_user_action(_tr("status.thumb_win_opened", "Opened VRM Thumbnailer & GPU Acceleration dialog"), state="working", toast=True)
        rest_map = {m.channel_id: m.rest_value for m in MUSCLE_TABLE}
        pose_thumb.MinitoThumbnailerWindow(
            parent=self.win,
            pose_root=self.avaterpose_root,
            parse_anim_fn=parse_unity_anim_file,
            rest_values_by_ch=rest_map,
            on_thumbnails_updated=lambda: self._rebuild_pose_cards_ui(),
            is_dark=self.is_dark_mode,
        )

    def _open_avaterpose_folder(self) -> None:
        os.makedirs(self.avaterpose_root, exist_ok=True)
        try:
            if sys.platform.startswith("win"):
                os.startfile(self.avaterpose_root)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", self.avaterpose_root])
            else:
                subprocess.Popen(["xdg-open", self.avaterpose_root])
        except Exception:
            pass

    def _browse_anim_file(self) -> None:
        if not HAS_QT:
            return
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self.win,
            _tr("dialog.choose_anim_title", "Select Unity .anim Pose File"),
            self.avaterpose_root,
            "Unity Animation / JSON (*.anim *.json);;All Files (*.*)",
        )
        if path:
            self.selected_pose_filepath = path
            self._load_anim_from_path(path, auto_trigger=self.chk_auto_apply.isChecked(), user_clicked=True)
            self._rebuild_pose_cards_ui()

    def _load_demo_anim(self) -> None:
        self.engine.is_playing = False
        demo = create_builtin_demo_animation()
        self.selected_pose_filepath = None
        self.engine.load_animation(demo, force_resync=True)
        if HAS_QT and self.win is not None:
            self.active_pose_lbl.setText(_tr("stream.active_pose_demo_fmt", "{name} · {count}/93 ch · {fmt}", name=demo.name, count=len(demo.curves), fmt=demo.source_format))
        self._on_external_tweak_updated()
        self._rebuild_pose_cards_ui()

    def _load_anim_from_path(self, path: str, auto_trigger: bool = False, user_clicked: bool = False) -> None:
        try:
            parsed = GLOBAL_CACHE_MANAGER.load_or_parse_anim(path, pose_root=self.avaterpose_root)
            if not parsed.curves:
                self.notify_user_action(_tr("dialog.no_curves_title", "No Valid Humanoid Curves Found"), state="error", toast=True)
                if HAS_QT:
                    QtWidgets.QMessageBox.warning(self.win, _tr("dialog.no_curves_title", "No Valid Humanoid Curves Found"), os.path.basename(path))
                return
            self.engine.is_playing = False
            self.engine.load_animation(parsed, force_resync=True)
            if HAS_QT and self.win is not None:
                self.active_pose_lbl.setText(
                    _tr("stream.active_pose_fmt", "{name} · {count}/93 ch · {dur:.2f}s · {fmt}", name=parsed.name, count=len(parsed.curves), dur=parsed.duration, fmt=parsed.source_format)
                )
            if auto_trigger:
                need_btn_sync = False
                if self.engine.pose_frozen:
                    self.engine.set_pose_frozen(False)
                    need_btn_sync = True
                if not self.engine.pose_enabled:
                    self.engine.set_pose_enabled(True)
                    need_btn_sync = True
                else:
                    self.engine.force_resend_all()
                if need_btn_sync:
                    self._update_stream_buttons_ui()
                if parsed.duration > 0.05:
                    self.engine.is_playing = True
            self._on_external_tweak_updated()
            if user_clicked:
                self.notify_user_action(
                    _tr("status.pose_selected", "Loaded pose: '{name}' ({count}/93 channels)", name=parsed.name, count=len(parsed.curves)),
                    state="active" if self.engine.pose_enabled else "ok",
                    toast=True,
                )
        except Exception as exc:
            self.notify_user_action(str(exc), state="error", toast=True)
            if HAS_QT:
                QtWidgets.QMessageBox.critical(self.win, _tr("dialog.load_err_title", "Load Failed"), str(exc))

    def _apply_connection(self) -> None:
        if not HAS_QT:
            return
        ip_str = self.ip_edit.text().strip() or "127.0.0.1"
        port_val = int(self.port_spin.value())
        self.osc_client.set_target(ip_str, port_val)
        self.notify_user_action(
            _tr("status.osc_applied", "Applied OSC target connection: {ip}:{port}", ip=ip_str, port=port_val),
            state="ok",
            toast=True,
            btn=self.btn_apply_osc,
            flash_text=_tr("flash.applied", "✓ Applied!"),
        )

    def _on_mode_change(self, *_args) -> None:
        if not HAS_QT or self._suppress_ui_cb:
            return
        self.engine.use_tdm_sync = bool(self.chk_tdm.isChecked())
        self.engine.tdm_buses = int(self.bus_spin.value())
        mode_lbl = "TDM" if self.engine.use_tdm_sync else "Direct"
        self.notify_user_action(
            _tr("status.tdm_updated", "Updated OSC transport mode: {mode} ({buses} buses)", mode=mode_lbl, buses=self.engine.tdm_buses),
            state="ok",
            toast=True,
        )

    def _on_resend_all_clicked(self) -> None:
        self.engine.force_resend_all()
        self.notify_user_action(
            _tr("status.resend_all", "Force-resent all 93 humanoid muscle & root channels"),
            state="active" if self.engine.pose_enabled else "ok",
            toast=True,
            btn=self.btn_resend,
            flash_text=_tr("flash.resent", "✓ Resent!"),
        )

    def _toggle_stream_enable(self) -> None:
        self.engine.set_pose_enabled(not self.engine.pose_enabled)
        self._update_stream_buttons_ui()
        if self.engine.pose_enabled:
            msg = _tr("status.stream_enabled", "Enabled 93-channel real-time OSC stream ({ip}:{port})", ip=getattr(self.osc_client, "host", "127.0.0.1"), port=self.osc_client.port)
            self.notify_user_action(msg, state="active", toast=True)
        else:
            msg = _tr("status.stream_disabled", "Paused OSC pose streaming")
            self.notify_user_action(msg, state="working", toast=True)

    def _toggle_pose_freeze(self) -> None:
        self.engine.set_pose_frozen(not self.engine.pose_frozen)
        self._update_stream_buttons_ui()
        msg = _tr("status.pose_frozen", "Pose frozen (safe to engage in-game APS)") if self.engine.pose_frozen else _tr("status.pose_unfrozen", "Pose unfrozen; resumed live OSC streaming")
        self.notify_user_action(msg, state="working" if self.engine.pose_frozen else "active", toast=True)

    def _toggle_pose_mirror(self) -> None:
        self.engine.set_pose_mirrored(not self.engine.pose_mirrored, transmit_now=True)
        self._update_stream_buttons_ui()
        self._refresh_channel_table()
        self._refresh_live_pose_stage(force=True)
        self._refresh_root_telemetry()
        msg = _tr("status.mirror_on", "Enabled bilateral Left/Right pose mirroring") if self.engine.pose_mirrored else _tr("status.mirror_off", "Disabled bilateral pose mirroring")
        self.notify_user_action(msg, state="ok" if self.engine.pose_mirrored else "working", toast=True)

    def _update_stream_buttons_ui(self) -> None:
        if not HAS_QT or self.win is None:
            return
        if self.engine.pose_enabled:
            self.btn_enable_stream.setText(_tr("stream.btn_enable_on", "● OSC Stream Active (ON)"))
            self.btn_enable_stream.setObjectName("BtnMint")
        else:
            self.btn_enable_stream.setText(_tr("stream.btn_enable_off", "▶ Enable OSC Stream (OFF)"))
            self.btn_enable_stream.setObjectName("BtnPink")
        if self.engine.pose_frozen:
            self.btn_freeze_pose.setText(_tr("stream.btn_freeze_on", "❄ Frozen (APS Ready)"))
            self.btn_freeze_pose.setObjectName("BtnPinkSoft")
        else:
            self.btn_freeze_pose.setText(_tr("stream.btn_freeze_off", "❄ Freeze Pose (APS Lock)"))
            self.btn_freeze_pose.setObjectName("")
        if hasattr(self, "btn_mirror_pose"):
            if self.engine.pose_mirrored:
                self.btn_mirror_pose.setText(_tr("stream.btn_mirror_on", "🪞 Mirror Pose: ON"))
                self.btn_mirror_pose.setObjectName("BtnMint")
            else:
                self.btn_mirror_pose.setText(_tr("stream.btn_mirror_off", "🪞 Mirror Pose: OFF"))
                self.btn_mirror_pose.setObjectName("")
            _repolish_widget(self.btn_mirror_pose)
        _repolish_widget(self.btn_enable_stream)
        _repolish_widget(self.btn_freeze_pose)

    def retranslate_ui(self) -> None:
        """Dynamically updates all UI strings in-place when switching between external language packs (`zh_TW` / `en_US`)."""
        if not HAS_QT or self.win is None:
            return
        self.win.setWindowTitle(_tr("app.window_title", "Minito_OSCPOSE [UI-Beta] · VRChat 93-Channel Pose Streaming & Fine-Tuning System"))
        self.brand_badge_lbl.setText(_tr("app.brand_badge", "MINITO // UI-BETA"))
        self.brand_sub_lbl.setText(_tr("app.brand_subtitle", "93-Channel Pose Streaming & Real-Time Joint Fine-Tuning"))
        self.lbl_ip.setText(_tr("nav.osc_ip", "OSC IP:"))
        self.lbl_port.setText(_tr("nav.port", "Port:"))
        self.btn_apply_osc.setText(_tr("nav.apply_conn", "Apply Target"))
        self.chk_tdm.setText(_tr("nav.tdm_mode", "TDM Multiplex"))
        self.lbl_bus.setText(_tr("nav.buses", "Buses:"))
        if hasattr(self, "btn_lang_quick"):
            self.btn_lang_quick.setText(_tr("nav.btn_lang_toggle", "🌐 EN / ZH"))
        self.btn_theme.setText(_tr("nav.theme_dark", "🌙 Theme: Dark") if self.palette.is_dark else _tr("nav.theme_light", "☀️ Theme: Light"))

        self.active_tag_lbl.setText(_tr("stream.active_pose_tag", "ACTIVE POSE"))
        cnt = self.engine.get_active_offset_count()
        self.tweak_summary_tag.setText(_tr("stream.tweak_tag_fmt", "✦ Tweaked: {count} axes", count=cnt))
        self.btn_resend.setText(_tr("stream.btn_resend", "⚡ Resend All"))
        self.btn_open_studio.setText(_tr("stream.btn_open_studio", "🎛️ Fine-Tune Studio"))
        self._update_stream_buttons_ui()

        self.c1_tag_lbl.setText(_tr("col1.tag", "01 // CATEGORIES"))
        self.c1_title_lbl.setText(_tr("col1.title", "Category Folders (Non-Empty)"))
        self.btn_set_cover.setText(_tr("col1.btn_set_cover", "🖼️ Cover"))
        self.cat_search_edit.setPlaceholderText(_tr("col1.search_placeholder", "🔍 Search categories or poses..."))
        self.btn_choose_dir.setText(_tr("col1.btn_choose_dir", "📁 Folder"))
        self.btn_local_dir.setText(_tr("col1.btn_local_dir", "➕ Local"))

        self.c2_tag_lbl.setText(_tr("col2.tag", "02 // POSE GALLERY"))
        self.c2_title_lbl.setText(_tr("col2.title", "3D VRM Pose Visual Gallery"))
        self.btn_vrm_mgr.setText(_tr("col2.btn_vrm_mgr", "🎨 Thumbnailer & GPU"))
        self.pose_search_edit.setPlaceholderText(_tr("col2.search_placeholder", "🔍 Search poses in current category..."))
        self.chk_auto_apply.setText(_tr("col2.chk_auto_apply", "Auto Apply"))
        self.chk_rest_pose.setText(_tr("col2.chk_rest_pose", "Natural Rest"))
        self.btn_gallery_mode.setText(
            _tr("col2.btn_gallery_grid", "🖼️ Multi-Col") if self.pose_gallery_mode == "mega" else _tr("col2.btn_gallery_mega", "🌟 Mega View")
        )

        self.c3_tag_lbl.setText(_tr("col3.tag", "03 // STAGE & TUNE"))
        self.c3_title_lbl.setText(_tr("col3.title", "Real-Time 3D Stage & Fine-Tune"))
        self.btn_pop_tweak.setText(_tr("col3.btn_pop_tweak", "🎛️ Studio Window"))
        self.chk_rt_enable.setText(_tr("stage.chk_rt_enable", "⚡ Live 3D"))
        if hasattr(self, "chk_rt_gpu"):
            self.chk_rt_gpu.setText(_tr("stage.chk_gpu_accel", "🚀 GPU Accel"))
        self.chk_rt_mirror.setText(_tr("stage.chk_rt_mirror_cam", "🪞 Mirror Cam"))
        self.btn_reset_cam.setText(_tr("stage.btn_reset_cam", "Reset View"))
        self.btn_stage_vrm.setText(_tr("stage.btn_change_vrm", "🎨 VRM Model"))

        self._suppress_ui_cb = True
        try:
            cur_res_idx = self.rt_res_combo.currentIndex()
            if hasattr(self.rt_res_combo, "setItemText"):
                self.rt_res_combo.setItemText(0, _tr("stage.res_native", "🌟 1:1 Native Crisp"))
                self.rt_res_combo.setItemText(1, _tr("stage.res_ultra", "💎 1.25x Ultra SSAA"))
                self.rt_res_combo.setItemText(2, _tr("stage.res_balanced", "🟢 0.85x Balanced"))
                self.rt_res_combo.setItemText(3, _tr("stage.res_fast", "⚡ 0.70x Fast"))
            self.rt_res_combo.setCurrentIndex(max(0, cur_res_idx))
        finally:
            self._suppress_ui_cb = False

        if hasattr(self.col3_tabs, "setTabText"):
            self.col3_tabs.setTabText(0, _tr("drawer.tab_tweak", "🎛️ Head & Wrist Tune"))
            self.col3_tabs.setTabText(1, _tr("drawer.tab_channels", "📊 93 Channels"))
        self._update_drawer_buttons_ui()

        self.h_tweak_lbl.setText(_tr("tweak.head_title", "👤 Head Direction (Drag Crosshair or Sliders)"))
        self.btn_h_rst.setText(_tr("tweak.btn_head_reset", "Reset Head"))
        self.chk_inline_neck.setText(_tr("tweak.chk_neck_coupled", "🔗 Coupled Neck Follow (45% Auto Follow)"))
        self.w_tweak_title_lbl.setText(_tr("tweak.wrist_title", "✋ Left & Right Wrist Angles (Flex / Deviate / Twist)"))
        self.btn_w_mir.setText(_tr("tweak.btn_wrist_mirror_l2r", "🪞 Copy L -> R"))
        self.btn_w_rst.setText(_tr("tweak.btn_wrist_reset", "Reset Wrists"))
        self.btn_save_inline.setText(_tr("tweak.btn_save_anim", "💾 Export Tweaked .anim"))
        self.btn_rst_all_inline.setText(_tr("tweak.btn_reset_all", "🔄 Reset All Tweaks"))

        slider_tr_map = {
            CH_HEAD_TURN: ("tweak.head_turn", "Head Turn L/R"),
            CH_HEAD_NOD: ("tweak.head_nod", "Head Nod D/U"),
            CH_HEAD_TILT: ("tweak.head_tilt", "Head Tilt L/R"),
            CH_L_WRIST_DOWN_UP: ("tweak.l_wrist_du", "L Wrist Down-Up"),
            CH_L_WRIST_IN_OUT: ("tweak.l_wrist_io", "L Wrist In-Out"),
            CH_L_FOREARM_TWIST: ("tweak.l_forearm_tw", "L Forearm Twist"),
            CH_R_WRIST_DOWN_UP: ("tweak.r_wrist_du", "R Wrist Down-Up"),
            CH_R_WRIST_IN_OUT: ("tweak.r_wrist_io", "R Wrist In-Out"),
            CH_R_FOREARM_TWIST: ("tweak.r_forearm_tw", "R Forearm Twist"),
        }
        for cid, (tk, fb) in slider_tr_map.items():
            if cid in self._inline_tweak_row_labels:
                self._inline_tweak_row_labels[cid].setText(_tr(tk, fb))

        grp_tr_map = {
            "ALL": ("channels.filter_all", "All(93)"),
            "Root & Height": ("channels.filter_root", "Root(4)"),
            "Torso & Head": ("channels.filter_torso", "Torso(15)"),
            "Legs": ("channels.filter_legs", "Legs(16)"),
            "Arms": ("channels.filter_arms", "Arms(18)"),
            "Fingers": ("channels.filter_fingers", "Fingers(40)"),
        }
        for gk, (tk, fb) in grp_tr_map.items():
            if gk in self.group_buttons:
                self.group_buttons[gk].setText(_tr(tk, fb))

        self.ch_table.setHorizontalHeaderLabels([
            _tr("channels.col_ch", "CH"),
            _tr("channels.col_group", "Group"),
            _tr("channels.col_name", "Humanoid Channel Name"),
            _tr("channels.col_status", "State"),
            _tr("channels.col_value", "Value"),
        ])

        self.btn_play.setText(_tr("bottom.btn_play", "▶ Play"))
        self.btn_pause.setText(_tr("bottom.btn_pause", "⏸ Pause"))
        self.btn_stop.setText(_tr("bottom.btn_stop", "⏹ Stop"))
        self.lbl_tl.setText(_tr("bottom.lbl_timeline", "⏱️ Timeline:"))
        self.chk_loop.setText(_tr("bottom.chk_loop", "Loop"))
        self.lbl_ht.setText(_tr("bottom.lbl_height", "📏 Avatar Menu Height:"))
        self.btn_rst_h.setText(_tr("bottom.btn_reset_height", "Reset 50%"))

        root_tr_map = {
            CHANNEL_ROOT_PITCH: ("bottom.root_pitch", "CH90 Root Pitch"),
            CHANNEL_ROOT_ROLL: ("bottom.root_roll", "CH91 Root Roll"),
            CHANNEL_ROOT_YAW: ("bottom.root_yaw", "CH92 Root Yaw"),
            CHANNEL_ROOT_HEIGHT: ("bottom.root_height", "CH93 Root Height"),
        }
        for cid, (tk, fb) in root_tr_map.items():
            if cid in self.root_key_labels:
                self.root_key_labels[cid].setText(_tr(tk, fb))

        if self.all_category_infos and self.all_category_infos[0].is_all_bucket:
            self.all_category_infos[0].category_name = _tr("col1.all_poses", "All Poses")
        self._rebuild_category_cards_ui()
        self._rebuild_pose_cards_ui()
        self._refresh_channel_table(force=True)
        self._update_db_idle_status_ui()
        self._refresh_live_pose_stage(force=True)

    def _on_rest_fallback_toggle(self, checked: bool) -> None:
        self.engine.use_natural_rest_fallback = bool(checked)
        self.engine.evaluate_frame(self.engine.current_time)
        self.engine.force_resend_all()
        self._refresh_channel_table()
        self._refresh_live_pose_stage()
        msg = _tr("status.rest_fallback_on", "Enabled Natural Standing Rest Pose baseline") if checked else _tr("status.rest_fallback_off", "Switched to raw 0.0 muscle baseline")
        self.notify_user_action(msg, state="ok" if checked else "working", toast=True)

    def _on_loop_toggled(self, checked: bool) -> None:
        self.engine.loop = bool(checked)
        msg = _tr("status.loop_on", "Enabled timeline loop playback") if checked else _tr("status.loop_off", "Disabled timeline loop playback")
        self.notify_user_action(msg, state="ok", toast=False)

    def _play(self) -> None:
        if not self.engine.pose_enabled:
            self.engine.set_pose_enabled(True)
            self._update_stream_buttons_ui()
        self.engine.is_playing = True
        pose_name = self.engine.anim.name if self.engine.anim else "Pose"
        self.notify_user_action(_tr("status.playback_play", "Started timeline playback: {name}", name=pose_name), state="active", toast=True)

    def _pause(self) -> None:
        self.engine.is_playing = False
        self.notify_user_action(_tr("status.playback_pause", "Paused timeline playback"), state="working", toast=True)

    def _stop(self) -> None:
        self.engine.is_playing = False
        self.engine.current_time = 0.0
        self.engine.evaluate_frame(0.0)
        self.engine.transmit_current_state()
        self._refresh_root_telemetry()
        self.notify_user_action(_tr("status.playback_stop", "Reset timeline to start frame (0.00s)"), state="ok", toast=True)

    def _on_timeline_slider_changed(self, int_val: int) -> None:
        if self._suppress_ui_cb or not self.engine.anim:
            return
        dur = max(0.0167, self.engine.anim.duration)
        t = (int_val / 300.0) * dur
        self.engine.current_time = t
        self.engine.evaluate_frame(t)
        if not self.engine.is_playing:
            self.engine.transmit_current_state()
        self._refresh_root_telemetry()

    def _on_height_slider_changed(self, int_val: int) -> None:
        r = int_val / 100.0
        offset_m = (r - 0.5) * 2.0 * MAX_HEIGHT_OFFSET_METERS
        self.height_readout_lbl.setText(f"{int_val}% ({offset_m:+.2f}m)")
        self.engine.set_menu_height_radial(r)

    def _reset_height(self) -> None:
        self.height_slider.setValue(50)
        self.notify_user_action(
            _tr("status.height_reset", "Reset Avatar Menu Height to 50% (+0.00m)"),
            state="ok",
            toast=True,
            btn=self.btn_rst_h,
            flash_text=_tr("flash.reset", "✓ Reset!"),
        )

    def _refresh_root_telemetry(self) -> None:
        if not HAS_QT or self.win is None:
            return
        for cid, lbl in self.root_val_labels.items():
            v = self.engine.current_values.get(cid, 0.0)
            if cid == CHANNEL_ROOT_HEIGHT:
                lbl.setText(f"{v * MAX_HEIGHT_OFFSET_METERS:+.2f}m")
            else:
                lbl.setText(f"{v * 180.0:+.0f}°")

    def _on_ui_timer_tick(self) -> None:
        if not HAS_QT or self.win is None:
            return
        self._poll_async_stage_worker()
        if not self.engine.anim:
            return
        dur = max(0.0167, self.engine.anim.duration)
        cur = self.engine.current_time
        self.time_readout_lbl.setText(f"{cur:.2f}s / {dur:.2f}s")
        if self.engine.is_playing:
            self._rt_preview_override_ch = None
            self._suppress_ui_cb = True
            try:
                self.timeline_slider.setValue(int(round((cur / dur) * 300.0)))
            finally:
                self._suppress_ui_cb = False
            self._refresh_channel_table()
            if self.rt_stage_enabled:
                self._refresh_live_pose_stage(force=False)
        self._refresh_root_telemetry()


def render_flat_ui_preview_png(
    output_path: str,
    pose_root: Optional[str] = None,
    is_dark: bool = True,
    width: int = 1360,
    height: int = 900,
) -> Optional[str]:
    """
    Renders a pixel-accurate visual verification snapshot of the UI-Beta PyQt Flat UI
    (`desktop-app-ui-standards-v2` 60-30-10 surface elevation palette, 8pt grid, animated toggle switches,
    floating toast notification, and persistent status bar).
    """
    if not HAS_PIL:
        return None
    p = DARK_THEME_PALETTE if is_dark else LIGHT_THEME_PALETTE
    root_dir = pose_root or get_avaterpose_root_dir()
    cats = scan_avaterpose_categories_with_covers(root_dir)
    cov_eng = CoverThumbnailEngine(thumb_width=64, thumb_height=64)

    img = Image.new("RGB", (width, height), _hex_to_rgb(p.window_bg))
    draw = ImageDraw.Draw(img)

    c_panel = _hex_to_rgb(p.panel_bg)
    c_card = _hex_to_rgb(p.card_bg)
    c_border = _hex_to_rgb(p.border)
    c_pri = _hex_to_rgb(p.text_primary)
    c_sec = _hex_to_rgb(p.text_secondary)
    c_mint = _hex_to_rgb(p.accent_green)
    c_mint_soft = _hex_to_rgb(p.accent_green_soft)
    c_pink = _hex_to_rgb(p.accent_pink)
    c_pink_soft = _hex_to_rgb(p.accent_pink_soft)

    # 1. Top Nav Bar (16px outer margin)
    draw.rounded_rectangle((16, 16, width - 16, 70), radius=8, fill=c_panel, outline=c_border, width=1)
    draw.ellipse((28, 38, 38, 48), fill=c_mint)
    draw.rounded_rectangle((46, 28, 174, 56), radius=6, fill=c_pink)
    draw.text((58, 36), "MINITO // UI-BETA", fill=(255, 255, 255))
    draw.text((188, 36), "93-Channel Pose Streaming & Real-Time Joint Fine-Tuning", fill=c_pri)
    draw.rounded_rectangle((width - 350, 28, width - 230, 56), radius=6, fill=c_pink_soft, outline=c_pink, width=1)
    draw.text((width - 332, 36), "EN / zh_TW", fill=c_pink)
    draw.rounded_rectangle((width - 220, 28, width - 30, 56), radius=6, fill=c_card, outline=c_mint, width=1)
    draw.text((width - 204, 36), "Theme: Dark / Light", fill=c_mint)

    # 2. Stream Control Bar
    draw.rounded_rectangle((16, 82, width - 16, 136), radius=8, fill=c_panel, outline=c_border, width=1)
    draw.rounded_rectangle((30, 96, 138, 122), radius=6, fill=c_mint_soft, outline=c_mint, width=1)
    draw.text((40, 102), "ACTIVE POSE", fill=c_mint)
    draw.text((152, 102), "Cute_Peace_Pose  |  93 Channels  |  TDM 2-Bus Sync", fill=c_pri)
    draw.rounded_rectangle((width - 430, 94, width - 236, 124), radius=6, fill=c_mint)
    draw.text((width - 410, 102), "OSC STREAM ACTIVE (ON)", fill=(255, 255, 255))
    draw.rounded_rectangle((width - 224, 94, width - 30, 124), radius=6, fill=c_pink)
    draw.text((width - 204, 102), "FINE-TUNE STUDIO", fill=(255, 255, 255))

    # 3. Three Flat Columns (8pt Grid)
    col_top, col_bot = 148, height - 150
    c1_x1, c1_x2 = 16, 336
    c2_x1, c2_x2 = 348, 896
    c3_x1, c3_x2 = 908, width - 16

    for x1, x2 in ((c1_x1, c1_x2), (c2_x1, c2_x2), (c3_x1, c3_x2)):
        draw.rounded_rectangle((x1, col_top, x2, col_bot), radius=8, fill=c_panel, outline=c_border, width=1)

    # Column 1: Categories with 1:1 Square Covers
    draw.rounded_rectangle((c1_x1 + 12, col_top + 12, c1_x1 + 144, col_top + 34), radius=6, fill=c_pink_soft, outline=c_pink, width=1)
    draw.text((c1_x1 + 20, col_top + 16), "01 // CATEGORIES", fill=c_pink)
    draw.rounded_rectangle((c1_x1 + 12, col_top + 44, c1_x2 - 12, col_top + 76), radius=6, fill=c_card, outline=c_border, width=1)
    draw.text((c1_x1 + 22, col_top + 54), "Search categories...", fill=c_sec)

    for idx, cat in enumerate(cats[:4]):
        cy1 = col_top + 88 + idx * 88
        cy2 = cy1 + 78
        is_sel = (idx == 0)
        draw.rounded_rectangle(
            (c1_x1 + 12, cy1, c1_x2 - 12, cy2),
            radius=8,
            fill=c_pink_soft if is_sel else c_card,
            outline=c_pink if is_sel else c_border,
            width=2 if is_sel else 1,
        )
        cov_im = cov_eng.get_category_pil_image(cat, is_dark=is_dark, width=60, height=60)
        if cov_im is not None:
            img.paste(cov_im.convert("RGB"), (c1_x1 + 20, cy1 + 9), cov_im)
        draw.text((c1_x1 + 92, cy1 + 15), _elide_label_text(cat.category_name, 20), fill=c_pri)
        draw.rounded_rectangle((c1_x1 + 92, cy1 + 42, c1_x1 + 166, cy1 + 62), radius=6, fill=c_mint_soft, outline=c_mint, width=1)
        draw.text((c1_x1 + 100, cy1 + 46), f"{len(cat.entries)} poses", fill=c_mint)

    # Column 2: 3D VRM Pose Gallery
    draw.rounded_rectangle((c2_x1 + 12, col_top + 12, c2_x1 + 164, col_top + 34), radius=6, fill=c_mint_soft, outline=c_mint, width=1)
    draw.text((c2_x1 + 20, col_top + 16), "02 // POSE GALLERY", fill=c_mint)
    draw.rounded_rectangle((c2_x1 + 12, col_top + 44, c2_x2 - 12, col_top + 76), radius=6, fill=c_card, outline=c_border, width=1)
    draw.text((c2_x1 + 22, col_top + 54), "Filter poses  |  Animated Pill Toggles  |  SQLite WAL DB", fill=c_sec)

    all_entries = cats[0].entries if cats else []
    rest_map = {m.channel_id: m.rest_value for m in MUSCLE_TABLE}
    for idx, entry in enumerate(all_entries[:4]):
        r, c = divmod(idx, 2)
        px1 = c2_x1 + 14 + c * 260
        py1 = col_top + 88 + r * 226
        px2 = px1 + 248
        py2 = py1 + 214
        is_sel = (idx == 0)
        draw.rounded_rectangle(
            (px1, py1, px2, py2),
            radius=8,
            fill=c_mint_soft if is_sel else c_card,
            outline=c_mint if is_sel else c_border,
            width=2 if is_sel else 1,
        )
        if HAS_POSE_THUMBNAILER and pose_thumb is not None:
            parsed = parse_unity_anim_file(entry.filepath)
            ch_vals = pose_thumb.evaluate_anim_representative_channels(parsed, rest_map)
            p_im = pose_thumb.GLOBAL_POSE_THUMB_SERVICE.get_or_create_pose_pil_image(
                entry.filepath, ch_vals, is_dark=is_dark, width=232, height=156, pose_root=root_dir
            )
            if p_im is not None:
                img.paste(p_im.convert("RGB"), (px1 + 8, py1 + 8), p_im)
        draw.rounded_rectangle((px1 + 10, py1 + 170, px1 + 44, py1 + 190), radius=6, fill=c_pink if is_sel else c_mint_soft)
        draw.text((px1 + 15, py1 + 173), f"#{idx + 1:02d}", fill=(255, 255, 255) if is_sel else c_mint)
        draw.text((px1 + 52, py1 + 173), _elide_label_text(entry.display_name, 18), fill=c_pri)
        draw.text((px1 + 10, py1 + 194), _elide_label_text(entry.category, 24), fill=c_sec)

    # Column 3: Live 3D Stage + Pull-Up Drawer
    draw.rounded_rectangle((c3_x1 + 12, col_top + 12, c3_x1 + 168, col_top + 34), radius=6, fill=c_pink_soft, outline=c_pink, width=1)
    draw.text((c3_x1 + 20, col_top + 16), "03 // STAGE & TUNE", fill=c_pink)

    st_x1, st_y1, st_x2, st_y2 = c3_x1 + 12, col_top + 44, c3_x2 - 12, col_bot - 56
    draw.rounded_rectangle((st_x1, st_y1, st_x2, st_y2), radius=8, fill=c_card, outline=c_border, width=1)
    if all_entries and HAS_POSE_THUMBNAILER and pose_thumb is not None:
        parsed0 = parse_unity_anim_file(all_entries[0].filepath)
        ch0 = pose_thumb.evaluate_anim_representative_channels(parsed0, rest_map)
        st_im = pose_thumb.GLOBAL_POSE_THUMB_SERVICE.renderer.render_pose_pil_image(
            ch0, width=st_x2 - st_x1 - 16, height=max(180, st_y2 - st_y1 - 16), is_dark=is_dark, corner_radius=6
        )
        img.paste(st_im.convert("RGB"), (st_x1 + 8, st_y1 + 8), st_im)

    # Pull-Up Drawer Bar
    dr_y1, dr_y2 = col_bot - 46, col_bot - 10
    draw.rounded_rectangle((st_x1, dr_y1, st_x2, dr_y2), radius=6, fill=c_card, outline=c_pink, width=1)
    draw.text((st_x1 + 16, dr_y1 + 10), "▲ Expand: Head & Wrist Tune  |  ▲ 93 Channels", fill=c_pink)

    # Floating Toast Banner Preview (Bottom-Right above Drawer Bar)
    toast_x1, toast_y1, toast_x2, toast_y2 = c3_x1 + 20, dr_y1 - 48, c3_x2 - 20, dr_y1 - 8
    draw.rounded_rectangle((toast_x1, toast_y1, toast_x2, toast_y2), radius=8, fill=c_panel, outline=c_mint, width=2)
    draw.ellipse((toast_x1 + 14, toast_y1 + 14, toast_x1 + 26, toast_y1 + 26), fill=c_mint)
    draw.text((toast_x1 + 36, toast_y1 + 13), "Loaded pose: Cute_Peace_Pose (93/93 ch)", fill=c_pri)

    # 4. Bottom Flat Console Bar
    draw.rounded_rectangle((16, height - 138, width - 16, height - 58), radius=8, fill=c_panel, outline=c_border, width=1)
    draw.rounded_rectangle((30, height - 124, 106, height - 98), radius=6, fill=c_mint)
    draw.text((44, height - 117), "PLAY", fill=(255, 255, 255))
    draw.text((124, height - 117), "Timeline: 0.00s / 3.00s  |  Menu Height: 50% (+0.00m)", fill=c_pri)
    draw.rounded_rectangle((124, height - 86, width - 380, height - 78), radius=4, fill=c_border)
    draw.rounded_rectangle((124, height - 86, 460, height - 78), radius=4, fill=c_mint)
    draw.ellipse((454, height - 90, 468, height - 74), fill=c_pink)

    draw.rounded_rectangle((width - 354, height - 126, width - 30, height - 70), radius=6, fill=c_card, outline=c_border, width=1)
    draw.text((width - 338, height - 116), "CH90 Pitch: +0deg     CH91 Roll: +0deg", fill=c_sec)
    draw.text((width - 338, height - 92), "CH92 Yaw:   +0deg     CH93 Height: +0.00m", fill=c_mint)

    # 5. Persistent Status Feedback Bar (`StatusFeedbackBar`)
    draw.rounded_rectangle((16, height - 48, width - 16, height - 14), radius=8, fill=c_panel, outline=c_border, width=1)
    draw.ellipse((30, height - 36, 40, height - 26), fill=c_mint)
    draw.rounded_rectangle((50, height - 42, 126, height - 20), radius=6, fill=c_mint_soft, outline=c_mint, width=1)
    draw.text((62, height - 37), "STREAMING", fill=c_mint)
    draw.text((140, height - 37), "[19:15:00] Enabled 93-channel real-time OSC stream (127.0.0.1:9000)", fill=c_sec)
    draw.rounded_rectangle((width - 230, height - 42, width - 30, height - 20), radius=6, fill=c_pink_soft, outline=c_pink, width=1)
    draw.text((width - 216, height - 37), "OSC 127.0.0.1:9000 · TDM 2B", fill=c_pink)

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    img.save(output_path, format="PNG")
    return os.path.abspath(output_path)


def _configure_high_dpi_scaling() -> None:
    """Enables automatic High-DPI scaling and crisp fractional scaling (`desktop-app-ui-standards-v2` Step 3)."""
    if not HAS_QT or QtCore is None:
        return
    try:
        app_attr = getattr(QtCore.Qt, "ApplicationAttribute", QtCore.Qt)
        for attr_name in ("AA_EnableHighDpiScaling", "AA_UseHighDpiPixmaps"):
            attr_val = getattr(app_attr, attr_name, None)
            if attr_val is not None and hasattr(QtCore.QCoreApplication, "setAttribute"):
                QtCore.QCoreApplication.setAttribute(attr_val, True)
        if QtGui is not None and hasattr(QtGui, "QGuiApplication") and hasattr(QtCore.Qt, "HighDpiScaleFactorRoundingPolicy"):
            policy = getattr(QtCore.Qt.HighDpiScaleFactorRoundingPolicy, "PassThrough", None)
            if policy is not None and hasattr(QtGui.QGuiApplication, "setHighDpiScaleFactorRoundingPolicy"):
                QtGui.QGuiApplication.setHighDpiScaleFactorRoundingPolicy(policy)
    except Exception:
        pass


def main() -> None:
    if not HAS_QT:
        print(
            "PyQt (PyQt6 / PyQt5 / PySide6) is not installed in this environment.\n"
            "To launch the UI-Beta Flat PyQt GUI on your PC, install PyQt6:\n"
            "    pip install PyQt6 Pillow tqdm numpy\n"
            "Running headless engine, localization, & database verification..."
        )
        root_dir = get_avaterpose_root_dir()
        cat_infos = scan_avaterpose_categories_with_covers(root_dir)
        print(f"Scanned AvaterPose directory: {root_dir} -> {len(cat_infos)} category cards ready.")
        return

    import traceback
    try:
        _configure_high_dpi_scaling()
        qt_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
        app = MinitoOSCPoseApp(qt_app)
        if app.win is not None:
            app.win.show()
            app.win.raise_()
            app.win.activateWindow()
        if hasattr(qt_app, "exec"):
            sys.exit(qt_app.exec())
        else:
            sys.exit(qt_app.exec_())
    except Exception:
        err_text = traceback.format_exc()
        try:
            log_path = os.path.join(get_application_base_dir(), "minito_oscpose_startup_error.log")
            with open(log_path, "w", encoding="utf-8") as f:
                f.write(err_text)
        except Exception:
            pass
        print(err_text, file=sys.stderr)


if __name__ == "__main__":
    main()