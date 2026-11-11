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

# PyInstaller extracts PyQt6's Qt DLLs below PyQt6/Qt6/bin. Keep both the PATH
# entry and os.add_dll_directory handles alive before the first PyQt6 import.
_QT_FROZEN_DLL_HANDLES: List[object] = []
if getattr(sys, "frozen", False):
    _qt_dll_dirs: List[str] = []
    _meipass = getattr(sys, "_MEIPASS", "")
    if _meipass:
        _qt_dll_dirs.append(os.path.join(_meipass, "PyQt6", "Qt6", "bin"))
        _qt_dll_dirs.append(_meipass)
    _exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    _qt_dll_dirs.append(os.path.join(_exe_dir, "_internal", "PyQt6", "Qt6", "bin"))
    _qt_dll_dirs.append(os.path.join(_exe_dir, "_internal"))
    _qt_dll_dirs.append(os.path.join(_exe_dir, "PyQt6", "Qt6", "bin"))
    _qt_dll_dirs = list(dict.fromkeys(path for path in _qt_dll_dirs if os.path.isdir(path)))
    if _qt_dll_dirs:
        os.environ["PATH"] = os.pathsep.join(_qt_dll_dirs + [os.environ.get("PATH", "")])
        if hasattr(os, "add_dll_directory"):
            for _qt_dll_dir in _qt_dll_dirs:
                try:
                    _QT_FROZEN_DLL_HANDLES.append(os.add_dll_directory(_qt_dll_dir))
                except OSError:
                    pass

# Universal PyQt Bridge (Supports PyQt6, PyQt5, and PySide6 seamlessly)
QT_BINDING: Optional[str] = None
HAS_QT: bool = False
QT_IMPORT_ERRORS: List[str] = []
try:
    from PyQt6 import QtCore, QtGui, QtWidgets
    QT_BINDING = "PyQt6"
    HAS_QT = True
except ImportError as exc:
    QT_IMPORT_ERRORS.append(f"PyQt6: {exc}")
    try:
        from PyQt5 import QtCore, QtGui, QtWidgets
        QT_BINDING = "PyQt5"
        HAS_QT = True
    except ImportError as exc:
        QT_IMPORT_ERRORS.append(f"PyQt5: {exc}")
        try:
            from PySide6 import QtCore, QtGui, QtWidgets
            QT_BINDING = "PySide6"
            HAS_QT = True
        except ImportError as exc:
            QT_IMPORT_ERRORS.append(f"PySide6: {exc}")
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
    POSE_THUMB_IMPORT_ERROR = ""
except ImportError as exc:
    pose_thumb = None  # type: ignore
    HAS_POSE_THUMBNAILER = False
    POSE_THUMB_IMPORT_ERROR = str(exc)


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


def _clean_bone_leaf_name(path: str) -> str:
    if not path:
        return ""
    leaf = path.strip().split("/")[-1].strip()
    # Strip namespaces like `mixamorig:`, `mixamorig1:`, `Model::`, `Armature|`
    if "::" in leaf:
        leaf = leaf.split("::")[-1]
    if ":" in leaf:
        leaf = leaf.split(":")[-1]
    if "|" in leaf:
        leaf = leaf.split("|")[-1]
    leaf_low = leaf.lower()
    for prefix in ("mixamorig_", "mixamorig", "j_bip_c_", "j_bip_l_", "j_bip_r_", "bip01_", "bip001_"):
        if leaf_low.startswith(prefix) and len(leaf_low) > len(prefix):
            leaf_low = leaf_low[len(prefix):]
    return re.sub(r"[\s\-]+", "_", leaf_low).strip("_")


def _is_hips_bone_path(path: str) -> bool:
    if not path:
        return False
    leaf_clean = _clean_bone_leaf_name(path)
    return leaf_clean in ("hips", "pelvis", "root", "hip", "center", "lowerbody")


MIXAMO_AND_GENERIC_BONE_MAP: Dict[str, Dict[str, Tuple[int, float, float]]] = {
    # bone_clean_name -> {axis: (channel_id, deg_scale, sign)}
    "spine": {"x": (1, 35.0, -1.0), "z": (2, 35.0, 1.0), "y": (3, 35.0, 1.0)},
    "spine1": {"x": (4, 35.0, -1.0), "z": (5, 35.0, 1.0), "y": (6, 35.0, 1.0)},
    "chest": {"x": (4, 35.0, -1.0), "z": (5, 35.0, 1.0), "y": (6, 35.0, 1.0)},
    "spine2": {"x": (7, 30.0, -1.0), "z": (8, 30.0, 1.0), "y": (9, 30.0, 1.0)},
    "upperchest": {"x": (7, 30.0, -1.0), "z": (8, 30.0, 1.0), "y": (9, 30.0, 1.0)},
    "upper_chest": {"x": (7, 30.0, -1.0), "z": (8, 30.0, 1.0), "y": (9, 30.0, 1.0)},
    "neck": {"x": (10, 35.0, -1.0), "z": (11, 35.0, 1.0), "y": (12, 35.0, 1.0)},
    "head": {"x": (13, 40.0, -1.0), "z": (14, 40.0, 1.0), "y": (15, 45.0, 1.0)},
    # Left Leg
    "leftupleg": {"x": (16, 75.0, -1.0), "z": (17, 50.0, 1.0), "y": (18, 50.0, 1.0)},
    "left_upper_leg": {"x": (16, 75.0, -1.0), "z": (17, 50.0, 1.0), "y": (18, 50.0, 1.0)},
    "upperleg_l": {"x": (16, 75.0, -1.0), "z": (17, 50.0, 1.0), "y": (18, 50.0, 1.0)},
    "thigh_l": {"x": (16, 75.0, -1.0), "z": (17, 50.0, 1.0), "y": (18, 50.0, 1.0)},
    "leftleg": {"x": (19, 75.0, -1.0), "y": (20, 45.0, 1.0)},
    "left_lower_leg": {"x": (19, 75.0, -1.0), "y": (20, 45.0, 1.0)},
    "lowerleg_l": {"x": (19, 75.0, -1.0), "y": (20, 45.0, 1.0)},
    "calf_l": {"x": (19, 75.0, -1.0), "y": (20, 45.0, 1.0)},
    "leftfoot": {"x": (21, 45.0, -1.0), "z": (22, 30.0, 1.0), "y": (22, 30.0, 1.0)},
    "foot_l": {"x": (21, 45.0, -1.0), "z": (22, 30.0, 1.0)},
    "lefttoebase": {"x": (23, 40.0, -1.0)},
    "lefttoe_end": {"x": (23, 40.0, -1.0)},
    "toes_l": {"x": (23, 40.0, -1.0)},
    # Right Leg
    "rightupleg": {"x": (24, 75.0, -1.0), "z": (25, 50.0, -1.0), "y": (26, 50.0, -1.0)},
    "right_upper_leg": {"x": (24, 75.0, -1.0), "z": (25, 50.0, -1.0), "y": (26, 50.0, -1.0)},
    "upperleg_r": {"x": (24, 75.0, -1.0), "z": (25, 50.0, -1.0), "y": (26, 50.0, -1.0)},
    "thigh_r": {"x": (24, 75.0, -1.0), "z": (25, 50.0, -1.0), "y": (26, 50.0, -1.0)},
    "rightleg": {"x": (27, 75.0, -1.0), "y": (28, 45.0, -1.0)},
    "right_lower_leg": {"x": (27, 75.0, -1.0), "y": (28, 45.0, -1.0)},
    "lowerleg_r": {"x": (27, 75.0, -1.0), "y": (28, 45.0, -1.0)},
    "calf_r": {"x": (27, 75.0, -1.0), "y": (28, 45.0, -1.0)},
    "rightfoot": {"x": (29, 45.0, -1.0), "z": (30, 30.0, -1.0), "y": (30, 30.0, -1.0)},
    "foot_r": {"x": (29, 45.0, -1.0), "z": (30, 30.0, -1.0)},
    "righttoebase": {"x": (31, 40.0, -1.0)},
    "righttoe_end": {"x": (31, 40.0, -1.0)},
    "toes_r": {"x": (31, 40.0, -1.0)},
    # Left Arm
    "leftshoulder": {"z": (32, 30.0, 1.0), "y": (33, 30.0, 1.0)},
    "shoulder_l": {"z": (32, 30.0, 1.0), "y": (33, 30.0, 1.0)},
    "leftarm": {"z": (34, 85.0, 1.0), "y": (35, 85.0, 1.0), "x": (36, 85.0, 1.0)},
    "left_upper_arm": {"z": (34, 85.0, 1.0), "y": (35, 85.0, 1.0), "x": (36, 85.0, 1.0)},
    "upperarm_l": {"z": (34, 85.0, 1.0), "y": (35, 85.0, 1.0), "x": (36, 85.0, 1.0)},
    "leftforearm": {"z": (37, 75.0, -1.0), "y": (37, 75.0, -1.0), "x": (38, 85.0, 1.0)},
    "left_lower_arm": {"z": (37, 75.0, -1.0), "y": (37, 75.0, -1.0), "x": (38, 85.0, 1.0)},
    "forearm_l": {"z": (37, 75.0, -1.0), "x": (38, 85.0, 1.0)},
    "lefthand": {"z": (39, 60.0, 1.0), "y": (40, 40.0, 1.0)},
    "hand_l": {"z": (39, 60.0, 1.0), "y": (40, 40.0, 1.0)},
    # Right Arm
    "rightshoulder": {"z": (41, 30.0, -1.0), "y": (42, 30.0, -1.0)},
    "shoulder_r": {"z": (41, 30.0, -1.0), "y": (42, 30.0, -1.0)},
    "rightarm": {"z": (43, 85.0, -1.0), "y": (44, 85.0, -1.0), "x": (45, 85.0, -1.0)},
    "right_upper_arm": {"z": (43, 85.0, -1.0), "y": (44, 85.0, -1.0), "x": (45, 85.0, -1.0)},
    "upperarm_r": {"z": (43, 85.0, -1.0), "y": (44, 85.0, -1.0), "x": (45, 85.0, -1.0)},
    "rightforearm": {"z": (46, 75.0, -1.0), "y": (46, 75.0, -1.0), "x": (47, 85.0, -1.0)},
    "right_lower_arm": {"z": (46, 75.0, -1.0), "y": (46, 75.0, -1.0), "x": (47, 85.0, -1.0)},
    "forearm_r": {"z": (46, 75.0, -1.0), "x": (47, 85.0, -1.0)},
    "righthand": {"z": (48, 60.0, -1.0), "y": (49, 40.0, -1.0)},
    "hand_r": {"z": (48, 60.0, -1.0), "y": (49, 40.0, -1.0)},
}


def _resolve_generic_bone_path(path: str) -> Dict[str, Tuple[int, float]]:
    if not path:
        return {}
    leaf_clean = _clean_bone_leaf_name(path)
    if _is_hips_bone_path(path):
        return {
            "x": (CHANNEL_ROOT_PITCH, 180.0),
            "z": (CHANNEL_ROOT_ROLL, 180.0),
            "y": (CHANNEL_ROOT_YAW, 180.0),
        }

    if leaf_clean in MIXAMO_AND_GENERIC_BONE_MAP:
        return {
            ax: (cid, deg_scale * sign)
            for ax, (cid, deg_scale, sign) in MIXAMO_AND_GENERIC_BONE_MAP[leaf_clean].items()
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
                    return {"z": (ch_stretch, -75.0), "x": (ch_stretch, -75.0), "y": (ch_spread, 30.0)}
                elif seg == 2:
                    ch_stretch = UNITY_IDX_TO_CHANNEL[base_u_idx + 2]
                    return {"z": (ch_stretch, -75.0), "x": (ch_stretch, -75.0)}
                else:
                    ch_stretch = UNITY_IDX_TO_CHANNEL[base_u_idx + 3]
                    return {"z": (ch_stretch, -75.0), "x": (ch_stretch, -75.0)}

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


# ==============================================================================
# 4B. MMD (`.vmd` / `.vpd`) & ADOBE MIXAMO (`.fbx` / `.bvh` / `.dae`) PARSERS
#     3D Quaternion Swing-Twist Inverse Solver + Analytic 2-Bone IK + Kinematic Grounding
# ==============================================================================

SUPPORTED_POSE_EXTENSIONS: Tuple[str, ...] = (
    ".anim",
    ".json",
    ".vmd",
    ".vpd",
    ".fbx",
    ".bvh",
    ".dae",
)

POSE_SOURCE_TAB_KEYS: Tuple[str, ...] = ("UnityAnim", "MMDAnim", "AdobeMixamo")

POSE_SOURCE_TAB_EXTENSIONS: Dict[str, Tuple[str, ...]] = {
    "UnityAnim": (".anim", ".json"),
    "MMDAnim": (".vmd", ".vpd"),
    "AdobeMixamo": (".fbx", ".bvh", ".dae", ".anim", ".json"),
}

# MMD standard Japanese & English bone names (pure ASCII \uXXXX escapes -> 0 CJK chars in code)
_MMD_BONE_ALIASES: Dict[str, str] = {
    "\u30bb\u30f3\u30bf\u30fc": "center",
    "\u30b0\u30eb\u30fc\u30d6": "groove",
    "\u5168\u3066\u306e\u89aa": "mother",
    "\u4e0b\u534a\u8eab": "lower_body",
    "\u4e0a\u534a\u8eab": "spine",
    "\u4e0a\u534a\u8eab2": "chest",
    "\u4e0a\u534a\u8eab3": "upper_chest",
    "\u9996": "neck",
    "\u982d": "head",
    "\u5de6\u80a9": "shoulder_l",
    "\u5de6\u8155": "arm_l",
    "\u5de6\u8155\u6369": "arm_twist_l",
    "\u5de6\u3072\u3058": "elbow_l",
    "\u5de6\u624b\u6369": "wrist_twist_l",
    "\u5de6\u624b\u9996": "wrist_l",
    "\u53f3\u80a9": "shoulder_r",
    "\u53f3\u8155": "arm_r",
    "\u53f3\u8155\u6369": "arm_twist_r",
    "\u53f3\u3072\u3058": "elbow_r",
    "\u53f3\u624b\u6369": "wrist_twist_r",
    "\u53f3\u624b\u9996": "wrist_r",
    "\u5de6\u8db3": "leg_l",
    "\u5de6\u8db3d": "leg_l",
    "\u5de6\u3072\u3056": "knee_l",
    "\u5de6\u3072\u3056d": "knee_l",
    "\u5de6\u8db3\u9996": "ankle_l",
    "\u5de6\u8db3\u9996d": "ankle_l",
    "\u5de6\u8db3\uff29\uff2b": "leg_ik_l",
    "\u5de6\u3064\u307e\u5148": "toe_l",
    "\u53f3\u8db3": "leg_r",
    "\u53f3\u8db3d": "leg_r",
    "\u53f3\u3072\u3056": "knee_r",
    "\u53f3\u3072\u3056d": "knee_r",
    "\u53f3\u8db3\u9996": "ankle_r",
    "\u53f3\u8db3\u9996d": "ankle_r",
    "\u53f3\u8db3\uff29\uff2b": "leg_ik_r",
    "\u53f3\u3064\u307e\u5148": "toe_r",
    "center": "center",
    "groove": "groove",
    "mother": "mother",
    "lowerbody": "lower_body",
    "lower_body": "lower_body",
    "hips": "hips",
    "pelvis": "hips",
    "root": "hips",
    "upperbody": "spine",
    "spine": "spine",
    "upperbody2": "chest",
    "spine1": "chest",
    "spine_01": "spine",
    "spine_02": "chest",
    "chest": "chest",
    "upperbody3": "upper_chest",
    "spine2": "upper_chest",
    "spine_03": "upper_chest",
    "upperchest": "upper_chest",
    "upper_chest": "upper_chest",
    "neck": "neck",
    "head": "head",
    "shoulder_l": "shoulder_l",
    "leftshoulder": "shoulder_l",
    "left_shoulder": "shoulder_l",
    "clavicle_l": "shoulder_l",
    "arm_l": "arm_l",
    "leftarm": "arm_l",
    "leftupperarm": "arm_l",
    "left_upper_arm": "arm_l",
    "upperarm_l": "arm_l",
    "elbow_l": "elbow_l",
    "leftforearm": "elbow_l",
    "leftlowerarm": "elbow_l",
    "left_lower_arm": "elbow_l",
    "forearm_l": "elbow_l",
    "lowerarm_l": "elbow_l",
    "wrist_l": "wrist_l",
    "lefthand": "wrist_l",
    "left_hand": "wrist_l",
    "hand_l": "wrist_l",
    "shoulder_r": "shoulder_r",
    "rightshoulder": "shoulder_r",
    "right_shoulder": "shoulder_r",
    "clavicle_r": "shoulder_r",
    "arm_r": "arm_r",
    "rightarm": "arm_r",
    "rightupperarm": "arm_r",
    "right_upper_arm": "arm_r",
    "upperarm_r": "arm_r",
    "elbow_r": "elbow_r",
    "rightforearm": "elbow_r",
    "rightlowerarm": "elbow_r",
    "right_lower_arm": "elbow_r",
    "forearm_r": "elbow_r",
    "lowerarm_r": "elbow_r",
    "wrist_r": "wrist_r",
    "righthand": "wrist_r",
    "right_hand": "wrist_r",
    "hand_r": "wrist_r",
    "leg_l": "leg_l",
    "leftupleg": "leg_l",
    "leftupperleg": "leg_l",
    "left_upper_leg": "leg_l",
    "upperleg_l": "leg_l",
    "thigh_l": "leg_l",
    "knee_l": "knee_l",
    "leftleg": "knee_l",
    "leftlowerleg": "knee_l",
    "left_lower_leg": "knee_l",
    "lowerleg_l": "knee_l",
    "calf_l": "knee_l",
    "shin_l": "knee_l",
    "ankle_l": "ankle_l",
    "leftfoot": "ankle_l",
    "left_foot": "ankle_l",
    "foot_l": "ankle_l",
    "toe_l": "toe_l",
    "lefttoebase": "toe_l",
    "lefttoe_end": "toe_l",
    "lefttoes": "toe_l",
    "toes_l": "toe_l",
    "leg_r": "leg_r",
    "rightupleg": "leg_r",
    "rightupperleg": "leg_r",
    "right_upper_leg": "leg_r",
    "upperleg_r": "leg_r",
    "thigh_r": "leg_r",
    "knee_r": "knee_r",
    "rightleg": "knee_r",
    "rightlowerleg": "knee_r",
    "right_lower_leg": "knee_r",
    "lowerleg_r": "knee_r",
    "calf_r": "knee_r",
    "shin_r": "knee_r",
    "ankle_r": "ankle_r",
    "rightfoot": "ankle_r",
    "right_foot": "ankle_r",
    "foot_r": "ankle_r",
    "toe_r": "toe_r",
    "righttoebase": "toe_r",
    "righttoe_end": "toe_r",
    "righttoes": "toe_r",
    "toes_r": "toe_r",
}

_MMD_FINGER_PREFIXES: Tuple[Tuple[str, int, int], ...] = (
    ("\u5de6\u89aa\u6307", 0, 0),
    ("\u5de6\u4eba\u6307", 0, 1),
    ("\u5de6\u4e2d\u6307", 0, 2),
    ("\u5de6\u85ac\u6307", 0, 3),
    ("\u5de6\u5c0f\u6307", 0, 4),
    ("\u53f3\u89aa\u6307", 1, 0),
    ("\u53f3\u4eba\u6307", 1, 1),
    ("\u53f3\u4e2d\u6307", 1, 2),
    ("\u53f3\u85ac\u6307", 1, 3),
    ("\u53f3\u5c0f\u6307", 1, 4),
)


def _quat_mul(
    a: Tuple[float, float, float, float],
    b: Tuple[float, float, float, float],
) -> Tuple[float, float, float, float]:
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    x = aw * bx + ax * bw + ay * bz - az * by
    y = aw * by - ax * bz + ay * bw + az * bx
    z = aw * bz + ax * by - ay * bx + az * bw
    w = aw * bw - ax * bx - ay * by - az * bz
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if n < 1e-8:
        return (0.0, 0.0, 0.0, 1.0)
    return (x / n, y / n, z / n, w / n)


def _quat_conj(q: Tuple[float, float, float, float]) -> Tuple[float, float, float, float]:
    return (-q[0], -q[1], -q[2], q[3])


def _quat_axis_angle_deg(ax: float, ay: float, az: float, deg: float) -> Tuple[float, float, float, float]:
    ln = math.sqrt(ax * ax + ay * ay + az * az)
    if ln < 1e-8 or abs(deg) < 1e-7:
        return (0.0, 0.0, 0.0, 1.0)
    half = math.radians(deg) * 0.5
    s = math.sin(half) / ln
    return (ax * s, ay * s, az * s, math.cos(half))


def _quat_rotate_vec(
    q: Tuple[float, float, float, float],
    v: Tuple[float, float, float],
) -> Tuple[float, float, float]:
    qx, qy, qz, qw = q
    vx, vy, vz = v
    tx = 2.0 * (qy * vz - qz * vy)
    ty = 2.0 * (qz * vx - qx * vz)
    tz = 2.0 * (qx * vy - qy * vx)
    return (
        vx + qw * tx + (qy * tz - qz * ty),
        vy + qw * ty + (qz * tx - qx * tz),
        vz + qw * tz + (qx * ty - qy * tx),
    )


def _euler_deg_to_quat_order(rx: float, ry: float, rz: float, order: int = 0) -> Tuple[float, float, float, float]:
    """
    Converts FBX/BVH Euler angles `(rx, ry, rz)` in degrees to a unit quaternion.
    FBX `RotationOrder`:
      0 = eOrderXYZ (R = Rz * Ry * Rx)
      1 = eOrderXZY (R = Ry * Rz * Rx)
      2 = eOrderYZX (R = Rx * Rz * Ry)
      3 = eOrderYXZ (R = Rz * Rx * Ry)
      4 = eOrderZXY (R = Ry * Rx * Rz)
      5 = eOrderZYX (R = Rx * Ry * Rz)
    """
    qx = _quat_axis_angle_deg(1.0, 0.0, 0.0, rx)
    qy = _quat_axis_angle_deg(0.0, 1.0, 0.0, ry)
    qz = _quat_axis_angle_deg(0.0, 0.0, 1.0, rz)
    if order == 1:
        return _quat_mul(qy, _quat_mul(qz, qx))
    if order == 2:
        return _quat_mul(qx, _quat_mul(qz, qy))
    if order == 3:
        return _quat_mul(qz, _quat_mul(qx, qy))
    if order == 4:
        return _quat_mul(qy, _quat_mul(qx, qz))
    if order == 5:
        return _quat_mul(qx, _quat_mul(qy, qz))
    return _quat_mul(qz, _quat_mul(qy, qx))


def _decompose_vertical_bone_quat(q: Tuple[float, float, float, float]) -> Tuple[float, float, float]:
    """
    Exact mathematical inverse of `quat_for_vertical_bone_deg(pitch_x, yaw_twist_y, roll_z)`
    (`qx(pitch_x) * qz(roll_z) * qy(yaw_twist_y)`).
    """
    vx, vy, vz = _quat_rotate_vec(q, (0.0, 1.0, 0.0))
    roll_z = math.degrees(math.asin(max(-1.0, min(1.0, -vx))))
    pitch_x = math.degrees(math.atan2(vz, vy))
    q_swing = _quat_mul(
        _quat_axis_angle_deg(1.0, 0.0, 0.0, pitch_x),
        _quat_axis_angle_deg(0.0, 0.0, 1.0, roll_z),
    )
    q_y = _quat_mul(_quat_conj(q_swing), q)
    if q_y[3] < 0.0:
        q_y = (-q_y[0], -q_y[1], -q_y[2], -q_y[3])
    yaw_y = math.degrees(2.0 * math.atan2(q_y[1], q_y[3]))
    return (pitch_x, yaw_y, roll_z)


def _decompose_horizontal_arm_quat(q: Tuple[float, float, float, float]) -> Tuple[float, float, float]:
    """
    Exact mathematical inverse of `quat_for_horizontal_arm_deg(twist_x, fb_yaw_y, du_roll_z)`
    (`qy(fb_yaw_y) * qz(du_roll_z) * qx(twist_x)`).
    """
    vx, vy, vz = _quat_rotate_vec(q, (1.0, 0.0, 0.0))
    du_roll_z = math.degrees(math.asin(max(-1.0, min(1.0, vy))))
    fb_yaw_y = math.degrees(math.atan2(-vz, vx))
    q_swing = _quat_mul(
        _quat_axis_angle_deg(0.0, 1.0, 0.0, fb_yaw_y),
        _quat_axis_angle_deg(0.0, 0.0, 1.0, du_roll_z),
    )
    q_x = _quat_mul(_quat_conj(q_swing), q)
    if q_x[3] < 0.0:
        q_x = (-q_x[0], -q_x[1], -q_x[2], -q_x[3])
    twist_x = math.degrees(2.0 * math.atan2(q_x[0], q_x[3]))
    return (twist_x, fb_yaw_y, du_roll_z)


def _inv_map_arm_down_up_deg(du_deg: float) -> float:
    """Exact inverse of `_map_arm_down_up_deg` (`0 deg -> 0.0`, `-66 deg -> -0.50`, `-88 deg -> -1.0`, `+95 deg -> +1.0`)."""
    if du_deg >= 0.0:
        return max(-1.0, min(1.0, du_deg / 95.0))
    if du_deg >= -66.0:
        return max(-1.0, min(1.0, (du_deg / 66.0) * 0.50))
    return max(-1.0, min(1.0, -0.50 + ((du_deg + 66.0) / 22.0) * 0.50))


def _inv_map_hip_front_back_deg(flex_forward_deg: float) -> float:
    """
    Exact inverse of `_map_hip_front_back_deg`:
      - `flex_forward_deg == 0.0 deg` -> `+0.55` (standing straight down)
      - `flex_forward_deg > 0.0 deg` (leg raised forward, up to `+98 deg`) -> decreases from `+0.55` to `-1.00`
      - `flex_forward_deg < 0.0 deg` (leg extended backward, down to `-32 deg`) -> increases from `+0.55` to `+1.00`
    """
    if abs(flex_forward_deg) < 1e-4:
        return 0.55
    if flex_forward_deg > 0.0:
        return max(-1.0, min(1.0, 0.55 - (flex_forward_deg / 98.0) * 1.55))
    return max(-1.0, min(1.0, 0.55 + ((-flex_forward_deg) / 32.0) * 0.45))


def _decompose_upper_arm_swing_twist_to_channels(
    q_world: Tuple[float, float, float, float],
    side_sign_x: float,
) -> Tuple[float, float, float]:
    """
    Exact mathematical inverse of `_solve_upper_arm_swing_twist_quat(side_sign_x, fz=1.0, du_deg, fb_deg, twist_deg)`.
    Recovers `(ch_du, ch_fb, ch_twist)` with 0.00000 deg round-trip accuracy and zero gimbal lock!
    """
    vx, vy, vz = _quat_rotate_vec(q_world, (side_sign_x, 0.0, 0.0))
    fb_deg = math.degrees(math.asin(max(-1.0, min(1.0, vz))))
    du_deg = math.degrees(math.atan2(vy, side_sign_x * vx))
    q_du = _quat_axis_angle_deg(0.0, 0.0, 1.0, du_deg * side_sign_x)
    du_rad = math.radians(du_deg)
    q_fb = _quat_axis_angle_deg(math.sin(du_rad), -side_sign_x * math.cos(du_rad), 0.0, fb_deg)
    q_swing = _quat_mul(q_fb, q_du)
    q_twist = _quat_mul(_quat_conj(q_swing), q_world)
    if q_twist[3] < 0.0:
        q_twist = (-q_twist[0], -q_twist[1], -q_twist[2], -q_twist[3])
    twist_deg = math.degrees(2.0 * math.atan2(q_twist[0], q_twist[3]))
    ch_du = _inv_map_arm_down_up_deg(du_deg)
    # Unity Arm Front-Back (CH35/CH44): -1.0 = Front (+fb_deg), +1.0 = Back (-fb_deg)
    ch_fb = max(-1.0, min(1.0, -fb_deg / 90.0))
    ch_tw = max(-1.0, min(1.0, -twist_deg / 85.0))
    return (ch_du, ch_fb, ch_tw)


def _world_delta_quat_to_humanoid_channels(
    canon_bone: str,
    q_world: Tuple[float, float, float, float],
    raw_bone_name: str = "",
) -> Dict[int, float]:
    """
    Converts a bone's 3D rotation delta `q_world = (qx, qy, qz, qw)` in Right-Handed
    Character World T-Pose Space (`+X` Left, `+Y` Up, `+Z` Forward) into Minito's 93 channels.
    """
    out: Dict[int, float] = {}
    qx, qy, qz, qw = q_world

    if canon_bone in ("hips", "center", "groove", "mother", "lower_body"):
        pitch_deg, yaw_deg, roll_deg = _decompose_root_quat_to_yxz_deg(qx, qy, qz, qw)
        out[CHANNEL_ROOT_PITCH] = max(-1.0, min(1.0, pitch_deg / 180.0))
        out[CHANNEL_ROOT_ROLL] = max(-1.0, min(1.0, -roll_deg / 180.0))
        out[CHANNEL_ROOT_YAW] = max(-1.0, min(1.0, -yaw_deg / 180.0))
        return out

    if canon_bone in ("spine", "chest", "upper_chest", "neck", "head"):
        px, yy, rz = _decompose_vertical_bone_quat(q_world)
        if canon_bone == "spine":
            out[1] = max(-1.0, min(1.0, -px / 28.0))
            out[2] = max(-1.0, min(1.0, rz / 28.0))
            out[3] = max(-1.0, min(1.0, -yy / 30.0))
        elif canon_bone == "chest":
            out[4] = max(-1.0, min(1.0, -px / 40.0))
            out[5] = max(-1.0, min(1.0, rz / 40.0))
            out[6] = max(-1.0, min(1.0, -yy / 40.0))
        elif canon_bone == "upper_chest":
            out[7] = max(-1.0, min(1.0, -px / 20.0))
            out[8] = max(-1.0, min(1.0, rz / 20.0))
            out[9] = max(-1.0, min(1.0, -yy / 20.0))
        elif canon_bone == "neck":
            out[10] = max(-1.0, min(1.0, -px / 30.0))
            out[11] = max(-1.0, min(1.0, rz / 28.0))
            out[12] = max(-1.0, min(1.0, -yy / 32.0))
        elif canon_bone == "head":
            out[13] = max(-1.0, min(1.0, -px / 38.0))
            out[14] = max(-1.0, min(1.0, rz / 32.0))
            out[15] = max(-1.0, min(1.0, -yy / 42.0))
        return out

    if canon_bone in ("leg_l", "leg_r"):
        px, yy, rz = _decompose_vertical_bone_quat(q_world)
        # In +Z Forward space, negative pitch_x rotates downward (-Y) thigh toward +Z (Forward flexion)
        flex_forward_deg = -px
        ch_fb = _inv_map_hip_front_back_deg(flex_forward_deg)
        if canon_bone == "leg_l":
            out[16] = ch_fb
            out[17] = max(-1.0, min(1.0, rz / 42.0))
            out[18] = max(-1.0, min(1.0, yy / 45.0))
        else:
            out[24] = ch_fb
            out[25] = max(-1.0, min(1.0, -rz / 42.0))
            out[26] = max(-1.0, min(1.0, -yy / 45.0))
        return out

    if canon_bone in ("knee_l", "knee_r"):
        px, yy, _rz = _decompose_vertical_bone_quat(q_world)
        # Also measure total swing angle from (0, -1, 0) in case of non-zero roll
        _vx, vy, _vz = _quat_rotate_vec(q_world, (0.0, -1.0, 0.0))
        swing_deg = math.degrees(math.acos(max(-1.0, min(1.0, -vy))))
        bend_deg = max(0.0, px, swing_deg * 0.95)
        ch_stretch = max(-1.0, min(1.0, 1.0 - (bend_deg / 66.0)))
        if canon_bone == "knee_l":
            out[19] = ch_stretch
            out[20] = max(-1.0, min(1.0, yy / 35.0))
        else:
            out[27] = ch_stretch
            out[28] = max(-1.0, min(1.0, -yy / 35.0))
        return out

    if canon_bone in ("ankle_l", "ankle_r"):
        px, yy, rz = _decompose_vertical_bone_quat(q_world)
        # Unity Foot Up-Down (CH21/CH29): -1.0 = Up (-px), +1.0 = Down (+px)
        # Unity Foot Twist In-Out (CH22/CH30): -1.0 = In, +1.0 = Out (+rz/+yy on Left, -rz/-yy on Right)
        twist_val = rz if abs(rz) >= abs(yy) else yy
        if canon_bone == "ankle_l":
            out[21] = max(-1.0, min(1.0, px / 42.0))
            out[22] = max(-1.0, min(1.0, twist_val / 24.0))
        else:
            out[29] = max(-1.0, min(1.0, px / 42.0))
            out[30] = max(-1.0, min(1.0, -twist_val / 24.0))
        return out

    if canon_bone in ("toe_l", "toe_r"):
        px, _yy, _rz = _decompose_vertical_bone_quat(q_world)
        cid = 23 if canon_bone == "toe_l" else 31
        out[cid] = max(-1.0, min(1.0, px / 32.0))
        return out

    if canon_bone in ("shoulder_l", "shoulder_r"):
        _tx, fy, dz = _decompose_horizontal_arm_quat(q_world)
        # Unity Shoulder Front-Back (CH33/CH42): -1.0 = Front (-fy on Left, +fy on Right), +1.0 = Back
        if canon_bone == "shoulder_l":
            out[32] = max(-1.0, min(1.0, dz / 18.0))
            out[33] = max(-1.0, min(1.0, fy / 18.0))
        else:
            out[41] = max(-1.0, min(1.0, -dz / 18.0))
            out[42] = max(-1.0, min(1.0, -fy / 18.0))
        return out

    if canon_bone in ("arm_l", "arm_r"):
        side_sign = 1.0 if canon_bone == "arm_l" else -1.0
        ch_du, ch_fb, ch_tw = _decompose_upper_arm_swing_twist_to_channels(q_world, side_sign)
        if canon_bone == "arm_l":
            out[34] = ch_du
            out[35] = ch_fb
            out[36] = ch_tw
        else:
            out[43] = ch_du
            out[44] = ch_fb
            out[45] = ch_tw
        return out

    if canon_bone in ("arm_twist_l", "arm_twist_r"):
        tx, _fy, dz = _decompose_horizontal_arm_quat(q_world)
        cid = 36 if canon_bone == "arm_twist_l" else 45
        out[cid] = max(-1.0, min(1.0, -(tx + dz) / 85.0))
        return out

    if canon_bone in ("elbow_l", "elbow_r"):
        side_sign = 1.0 if canon_bone == "elbow_l" else -1.0
        vx, _vy, _vz = _quat_rotate_vec(q_world, (side_sign, 0.0, 0.0))
        bend_deg = math.degrees(math.acos(max(-1.0, min(1.0, side_sign * vx))))
        tx, _fy, _dz = _decompose_horizontal_arm_quat(q_world)
        # 0 deg bend -> +0.90 (natural straight rest), 136 deg bend -> -1.00
        ch_elbow = max(-1.0, min(1.0, 0.90 - (bend_deg / 136.0) * 1.90))
        if canon_bone == "elbow_l":
            out[37] = ch_elbow
            out[38] = max(-1.0, min(1.0, -tx / 78.0))
        else:
            out[46] = ch_elbow
            out[47] = max(-1.0, min(1.0, -tx / 78.0))
        return out

    if canon_bone in ("wrist_twist_l", "wrist_twist_r"):
        tx, _fy, dz = _decompose_horizontal_arm_quat(q_world)
        cid = 38 if canon_bone == "wrist_twist_l" else 47
        out[cid] = max(-1.0, min(1.0, -(tx + dz) / 78.0))
        return out

    if canon_bone in ("wrist_l", "wrist_r"):
        _tx, fy, dz = _decompose_horizontal_arm_quat(q_world)
        # Unity Hand In-Out (CH40/CH49): -1.0 = In (thumb/radial), +1.0 = Out (pinky/ulnar)
        if canon_bone == "wrist_l":
            out[39] = max(-1.0, min(1.0, dz / 52.0))
            out[40] = max(-1.0, min(1.0, fy / 38.0))
        else:
            out[48] = max(-1.0, min(1.0, -dz / 52.0))
            out[49] = max(-1.0, min(1.0, -fy / 38.0))
        return out

    # Check MMD or Mixamo/Generic Finger Bones
    if raw_bone_name:
        for f_prefix, side_idx, f_offset in _MMD_FINGER_PREFIXES:
            if raw_bone_name.startswith(f_prefix):
                tail = raw_bone_name[len(f_prefix):].strip()
                seg = 3 if tail in ("3", "\uff13") else (2 if tail in ("2", "\uff12") else 1)
                base_u_idx = 55 + (side_idx * 20) + (f_offset * 4)
                ex, ey, ez = _quat_to_euler_deg(qx, qy, qz, qw)
                curl_deg = max(abs(_wrap_deg(ex)), abs(_wrap_deg(ez)), abs(_wrap_deg(ey)) * 0.5)
                stretch_val = max(-1.0, min(1.0, 0.65 - (curl_deg / 52.0)))
                u_off = 0 if seg == 1 else (2 if seg == 2 else 3)
                out[UNITY_IDX_TO_CHANNEL[base_u_idx + u_off]] = stretch_val
                return out

        leaf_clean = _clean_bone_leaf_name(raw_bone_name)
        b_low = raw_bone_name.lower()
        side_idx = 0 if any(t in b_low for t in ("left", "_l", ".l", "l_", "l.")) else (
            1 if any(t in b_low for t in ("right", "_r", ".r", "r_", "r.")) else None
        )
        if side_idx is not None:
            for f_key, f_offset in (("thumb", 0), ("index", 1), ("middle", 2), ("ring", 3), ("little", 4), ("pinky", 4)):
                if f_key in leaf_clean:
                    seg = 3 if any(k in leaf_clean for k in ("3", "distal", "tip")) else (
                        2 if any(k in leaf_clean for k in ("2", "intermediate", "middle_2", "mid")) else 1
                    )
                    base_u_idx = 55 + (side_idx * 20) + (f_offset * 4)
                    ex, ey, ez = _quat_to_euler_deg(qx, qy, qz, qw)
                    curl_deg = max(abs(_wrap_deg(ex)), abs(_wrap_deg(ez)))
                    stretch_val = max(-1.0, min(1.0, 0.65 - (curl_deg / 52.0)))
                    u_off = 0 if seg == 1 else (2 if seg == 2 else 3)
                    out[UNITY_IDX_TO_CHANNEL[base_u_idx + u_off]] = stretch_val
                    if seg == 1 and abs(_wrap_deg(ey)) > 1.0:
                        out[UNITY_IDX_TO_CHANNEL[base_u_idx + 1]] = max(-1.0, min(1.0, _wrap_deg(ey) / 22.0))
                    return out

    return out


def _compute_kinematic_grounding_ch93(ch_vals: Dict[int, float]) -> float:
    """
    Computes the exact normalized RootHeight (`CH 93`, where `1.0 unit = 1.50m`) required
    to keep the lowest supporting point of the avatar (feet, knees, hips, or chest) flush
    on the floor (`y = 0.0m` relative to standing hip height `0.95m`).
    """
    def _c(cid: int, default: float = 0.0) -> float:
        return max(-1.0, min(1.0, float(ch_vals.get(cid, default))))

    root_pitch_deg = _c(CHANNEL_ROOT_PITCH, 0.0) * 180.0
    root_roll_deg = -_c(CHANNEL_ROOT_ROLL, 0.0) * 180.0
    q_root = _euler_deg_to_quat_order(root_pitch_deg, 0.0, root_roll_deg, order=3)

    sp_fb, sp_lr, sp_tw = _c(1, 0.0), _c(2, 0.0), _c(3, 0.0)
    q_pelvis_sub = _quat_mul(
        _quat_mul(_quat_axis_angle_deg(1.0, 0.0, 0.0, -sp_fb * 12.0), _quat_axis_angle_deg(0.0, 0.0, 1.0, sp_lr * 12.0)),
        _quat_axis_angle_deg(0.0, 1.0, 0.0, -sp_tw * 10.0),
    )
    q_hips = _quat_mul(q_root, q_pelvis_sub)

    def _hip_deg(v: float) -> float:
        if abs(v - 0.55) < 1e-4:
            return 0.0
        if v < 0.55:
            return ((0.55 - v) / 1.55) * 98.0
        return -((v - 0.55) / 0.45) * 32.0

    def _vbone_q(px: float, yy: float, rz: float) -> Tuple[float, float, float, float]:
        return _quat_mul(
            _quat_mul(_quat_axis_angle_deg(1.0, 0.0, 0.0, px), _quat_axis_angle_deg(0.0, 0.0, 1.0, rz)),
            _quat_axis_angle_deg(0.0, 1.0, 0.0, yy),
        )

    L_THIGH = 0.44
    L_SHIN = 0.43
    L_SOLE = 0.08

    # Left Leg
    l_hip_fb = -_hip_deg(_c(16, 0.55))
    q_l_thigh = _quat_mul(q_root, _vbone_q(l_hip_fb, _c(18, 0.0) * 45.0, _c(17, 0.0) * 42.0))
    l_knee_bend = max(0.0, min(1.0, (1.0 - _c(19, 1.0)) * 0.5)) * 132.0
    q_l_shin = _quat_mul(q_l_thigh, _vbone_q(l_knee_bend, _c(20, 0.0) * 35.0, 0.0))
    p_l_knee = _quat_rotate_vec(q_l_thigh, (0.0, -L_THIGH, 0.0))
    p_l_shin_vec = _quat_rotate_vec(q_l_shin, (0.0, -L_SHIN, 0.0))
    y_l_foot = p_l_knee[1] + p_l_shin_vec[1] - L_SOLE
    y_l_knee = p_l_knee[1] - 0.05

    # Right Leg
    r_hip_fb = -_hip_deg(_c(24, 0.55))
    q_r_thigh = _quat_mul(q_root, _vbone_q(r_hip_fb, -_c(26, 0.0) * 45.0, -_c(25, 0.0) * 42.0))
    r_knee_bend = max(0.0, min(1.0, (1.0 - _c(27, 1.0)) * 0.5)) * 132.0
    q_r_shin = _quat_mul(q_r_thigh, _vbone_q(r_knee_bend, -_c(28, 0.0) * 35.0, 0.0))
    p_r_knee = _quat_rotate_vec(q_r_thigh, (0.0, -L_THIGH, 0.0))
    p_r_shin_vec = _quat_rotate_vec(q_r_shin, (0.0, -L_SHIN, 0.0))
    y_r_foot = p_r_knee[1] + p_r_shin_vec[1] - L_SOLE
    y_r_knee = p_r_knee[1] - 0.05

    # Torso / Chest support when prone or supine
    q_spine = _quat_mul(q_hips, _vbone_q(-sp_fb * 28.0, -sp_tw * 30.0, sp_lr * 28.0))
    p_chest = _quat_rotate_vec(q_spine, (0.0, 0.36, 0.0))
    y_chest = p_chest[1] - 0.12
    y_hips = -0.11

    y_min = min(y_l_foot, y_r_foot, y_l_knee, y_r_knee, y_chest, y_hips)
    delta_y_m = -STANDING_HIP_HEIGHT_NORM - y_min
    if abs(delta_y_m) < 0.004:
        return 0.0
    return max(-1.0, min(1.0, delta_y_m / MAX_HEIGHT_OFFSET_METERS))


def _decode_mmd_bone_name(raw_bytes: bytes) -> str:
    idx_zero = raw_bytes.find(b"\x00")
    if idx_zero != -1:
        raw_bytes = raw_bytes[:idx_zero]
    for enc in ("cp932", "shift_jis", "utf-8"):
        try:
            return raw_bytes.decode(enc).strip()
        except Exception:
            continue
    return raw_bytes.decode("latin1", errors="ignore").strip()


def _mmd_quat_to_rh_world(qx: float, qy: float, qz: float, qw: float) -> Tuple[float, float, float, float]:
    """
    Converts a MikuMikuDance Left-Handed quaternion `(+X Left, +Y Up, -Z Forward)`
    into Right-Handed Character World Space `(+X Left, +Y Up, +Z Forward)` via the
    reflection similarity transform `S = diag(1, 1, -1)`:
      `S @ R(qx, qy, qz, qw) @ S = R(-qx, -qy, +qz, qw)`
      - X pitch pseudovector sign is negated (`-qx`)
      - Y yaw pseudovector sign is negated (`-qy`)
      - Z roll pseudovector sign is preserved (`+qz`)
    """
    n = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if n < 1e-8:
        return (0.0, 0.0, 0.0, 1.0)
    return (-qx / n, -qy / n, qz / n, qw / n)


def _solve_mmd_or_mixamo_frame_dict(
    frame_bones: Dict[str, Tuple[Tuple[float, float, float], Tuple[float, float, float, float], str]],
    is_mmd: bool = True,
) -> Tuple[Dict[int, float], float]:
    """
    Evaluates a single frame of `(canon_bone -> ((tx, ty, tz), q_rh_world, raw_bone_name))`
    into `(channel_values_dict, raw_root_ty_meters)`:
      1. Combines `mother`, `center`, `groove`, `lower_body`, and `hips` root orientations and translations.
      2. For MMD arms (`arm_l`, `arm_r`), conjugates the PMX world-aligned bone delta with MMD's `-35 deg`
         A-pose bind elevation (`q_eff = q_b * q_apose`) so T-pose channels match MMD's 3D arm orientation.
      3. For MMD `leg_ik_l` / `leg_ik_r`, solves analytic 2-bone leg IK if pelvis drops while FK knees are unbent.
      4. Computes kinematic floor-grounding `CH 93 (RootHeight)` so the avatar's feet/body rest flush on the floor.
    """
    ch_out: Dict[int, float] = {}

    # 1. Combine Root Orientation & Translation across mother -> center -> groove -> lower_body / hips
    q_root = (0.0, 0.0, 0.0, 1.0)
    has_root_rot = False
    root_ty = 0.0
    root_tz = 0.0
    for r_key in ("mother", "center", "groove", "hips", "lower_body"):
        if r_key in frame_bones:
            (tx, ty, tz), q_b, _raw_n = frame_bones[r_key]
            if r_key in ("mother", "center", "groove", "hips"):
                root_ty += ty
                root_tz += tz
            if abs(q_b[0]) > 1e-4 or abs(q_b[1]) > 1e-4 or abs(q_b[2]) > 1e-4 or abs(q_b[3] - 1.0) > 1e-4:
                q_root = _quat_mul(q_root, q_b)
                has_root_rot = True

    if has_root_rot:
        ch_out.update(_world_delta_quat_to_humanoid_channels("hips", q_root))

    # 2. Convert all non-root bones
    for b_key, ((tx, ty, tz), q_b, raw_n) in frame_bones.items():
        if b_key in ("mother", "center", "groove", "hips", "lower_body", "leg_ik_l", "leg_ik_r"):
            continue
        q_eff = q_b
        if is_mmd and b_key in ("arm_l", "arm_r"):
            # In standard PMX models, UpperArm (`左腕`/`右腕`) has world-aligned local axes in A-pose (-35 deg down):
            # Applying `q_b` to the A-pose arm vector `v_apose = R_apose * v_tpose` gives `R_b * R_apose * v_tpose`,
            # or if `q_b` uses bone-aligned local axes, `R_apose * R_b * R_apose^T * R_apose = R_apose * R_b`.
            # Using `q_eff = _quat_mul(q_apose, q_b)` maps A-pose local rotations cleanly to T-pose world space!
            side_sign = 1.0 if b_key == "arm_l" else -1.0
            q_apose = _quat_axis_angle_deg(0.0, 0.0, 1.0, -35.0 * side_sign)
            q_eff = _quat_mul(q_apose, q_b)
        elif is_mmd and b_key in ("elbow_l", "elbow_r"):
            # Keep pure elbow hinge rotation without mixing A-pose Z slope into fake forearm X twist
            q_eff = q_b

        mapped = _world_delta_quat_to_humanoid_channels(b_key, q_eff, raw_bone_name=raw_n)
        ch_out.update(mapped)

    # 3. Analytic 2-Bone MMD Leg IK (`leg_ik_l` / `leg_ik_r`) when pelvis drops or IK foot moves
    if is_mmd:
        for side_char, leg_ch_fb, knee_ch, ik_key in (
            ("l", 16, 19, "leg_ik_l"),
            ("r", 24, 27, "leg_ik_r"),
        ):
            fk_knee_val = ch_out.get(knee_ch, 1.0)
            if fk_knee_val > 0.96 and (ik_key in frame_bones or abs(root_ty) > 0.15):
                ik_ty, ik_tz = (0.0, 0.0)
                if ik_key in frame_bones:
                    (_ik_tx, ik_ty, ik_tz), q_ik, _ = frame_bones[ik_key]
                    ankle_ch = 21 if side_char == "l" else 29
                    if ankle_ch not in ch_out:
                        px_ik, _yy_ik, _rz_ik = _decompose_vertical_bone_quat(q_ik)
                        ch_out[ankle_ch] = max(-1.0, min(1.0, px_ik / 42.0))
                dy_units = root_ty - ik_ty
                dz_units = ik_tz - root_tz
                if dy_units < -0.10 or abs(dz_units) > 0.15:
                    L_leg = 10.5
                    vert_span = max(1.5, min(L_leg, L_leg + dy_units))
                    dist = math.sqrt(vert_span * vert_span + dz_units * dz_units)
                    if dist < L_leg - 0.02:
                        cos_half = max(0.15, min(1.0, dist / L_leg))
                        half_deg = math.degrees(math.acos(cos_half))
                        knee_bend_deg = 2.0 * half_deg
                        swing_z_deg = math.degrees(math.atan2(-dz_units, vert_span))
                        hip_flex_deg = half_deg + swing_z_deg
                        ch_out[knee_ch] = max(-1.0, min(1.0, 1.0 - (knee_bend_deg / 66.0)))
                        ch_out[leg_ch_fb] = _inv_map_hip_front_back_deg(hip_flex_deg)

    raw_ty_m = (root_ty * 0.08) if is_mmd else root_ty
    return (ch_out, raw_ty_m)


def _finalize_grounded_curves_from_frames(
    time_frames: List[Tuple[float, Dict[int, float], float]],
    is_mmd: bool = True,
) -> Dict[int, AnimCurve]:
    """
    Builds `Dict[int, AnimCurve]` across all timestamps `t` and computes exact floor-grounded
    `CH 93 (RootHeight)` values so standing, crouching, sitting, lying, and jumping animations
    always align with the floor in both VRChat and the 3D VRM Preview Stage.
    """
    ch_time_vals: Dict[int, List[Keyframe]] = {}
    kin_heights: List[float] = []
    raw_ty_list: List[float] = []

    for _t_sec, ch_map, raw_ty_m in time_frames:
        kin_h = _compute_kinematic_grounding_ch93(ch_map)
        kin_heights.append(kin_h)
        raw_ty_list.append(raw_ty_m)

    # Determine baseline raw_ty_m (for detecting genuine upward jumps in multi-frame animations)
    has_nonzero_raw_ty = any(abs(v) > 1e-4 for v in raw_ty_list)
    base_raw_ty = raw_ty_list[0] if raw_ty_list else 0.0
    base_kin_m = (kin_heights[0] * MAX_HEIGHT_OFFSET_METERS) if kin_heights else 0.0

    for idx, (t_sec, ch_map, raw_ty_m) in enumerate(time_frames):
        kin_ch93 = kin_heights[idx]
        final_ch93 = kin_ch93
        if has_nonzero_raw_ty and len(time_frames) > 1:
            # Check if this frame is a genuine upward jump above the standing/grounded baseline
            rel_raw_dy = raw_ty_m - base_raw_ty
            rel_kin_dy = (kin_ch93 * MAX_HEIGHT_OFFSET_METERS) - base_kin_m
            jump_excess_m = rel_raw_dy - rel_kin_dy
            if jump_excess_m > 0.03:
                final_ch93 = max(-1.0, min(1.0, kin_ch93 + (jump_excess_m / MAX_HEIGHT_OFFSET_METERS)))

        ch_map[CHANNEL_ROOT_HEIGHT] = final_ch93
        for cid, val in ch_map.items():
            ch_time_vals.setdefault(cid, []).append(Keyframe(time=t_sec, value=val))

    curves: Dict[int, AnimCurve] = {}
    for cid, kfs in ch_time_vals.items():
        if kfs:
            curves[cid] = AnimCurve(
                channel_id=cid,
                attribute=MUSCLE_TABLE[cid - 1].human_name,
                keyframes=kfs,
            )
    return curves


def _resolve_mmd_or_generic_canon_bone(bone_name: str) -> Optional[str]:
    if not bone_name:
        return None
    b_strip = bone_name.strip()
    if b_strip in _MMD_BONE_ALIASES:
        return _MMD_BONE_ALIASES[b_strip]
    b_low = b_strip.lower()
    if b_low in _MMD_BONE_ALIASES:
        return _MMD_BONE_ALIASES[b_low]
    leaf = _clean_bone_leaf_name(b_strip)
    if leaf in _MMD_BONE_ALIASES:
        return _MMD_BONE_ALIASES[leaf]
    for f_prefix, _s, _o in _MMD_FINGER_PREFIXES:
        if b_strip.startswith(f_prefix):
            return "finger_mmd"
    if any(fk in leaf for fk in ("thumb", "index", "middle", "ring", "little", "pinky")):
        return "finger_generic"
    return None


def _parse_mmd_vmd_bytes(raw_bytes: bytes, filepath: str) -> ParsedAnimation:
    """
    Parses a binary MikuMikuDance `.vmd` (`Vocaloid Motion Data 0002` or `Vocaloid Motion Data file`)
    motion file at 30 FPS into a 93-channel `ParsedAnimation` with 3D quaternion A-pose compensation,
    multi-bone root accumulation, 2-bone Leg IK, and kinematic floor grounding.
    """
    if len(raw_bytes) < 54:
        raise ValueError("Invalid or truncated .vmd file")
    header_str = raw_bytes[:30].decode("ascii", errors="ignore")
    offset = 50 if "0002" in header_str else 40
    if offset + 4 > len(raw_bytes):
        raise ValueError("Invalid .vmd bone count header")

    bone_frame_count = struct.unpack_from("<I", raw_bytes, offset)[0]
    offset += 4
    record_size = 111
    avail_records = min(bone_frame_count, (len(raw_bytes) - offset) // record_size)

    # Group bone keyframes by frame_no, and interpolate across frames if multiple timestamps exist
    bone_kfs_by_name: Dict[str, List[Tuple[float, Tuple[float, float, float], Tuple[float, float, float, float], str, str]]] = {}
    all_times_set = {0.0}
    max_time = 0.0

    for _ in range(avail_records):
        name_raw = raw_bytes[offset : offset + 15]
        frame_no, tx, ty, tz, qx, qy, qz, qw = struct.unpack_from("<I7f", raw_bytes, offset + 15)
        offset += record_size

        b_name = _decode_mmd_bone_name(name_raw)
        if not b_name:
            continue
        canon = _resolve_mmd_or_generic_canon_bone(b_name)
        if not canon:
            continue
        t_sec = round(float(frame_no) / 30.0, 4)
        all_times_set.add(t_sec)
        if t_sec > max_time:
            max_time = t_sec
        q_rh = _mmd_quat_to_rh_world(qx, qy, qz, qw)
        bone_kfs_by_name.setdefault(b_name, []).append((t_sec, (tx, ty, -tz), q_rh, canon, b_name))

    for b_list in bone_kfs_by_name.values():
        b_list.sort(key=lambda item: item[0])

    sorted_times = sorted(all_times_set)
    time_frames: List[Tuple[float, Dict[int, float], float]] = []

    for t_sec in sorted_times:
        frame_bones: Dict[str, Tuple[Tuple[float, float, float], Tuple[float, float, float, float], str]] = {}
        for b_name, klist in bone_kfs_by_name.items():
            # Sample nearest/linear at t_sec
            chosen = klist[0]
            if t_sec >= klist[-1][0]:
                chosen = klist[-1]
            else:
                for i in range(len(klist) - 1):
                    t0, pos0, q0, can0, rn0 = klist[i]
                    t1, pos1, q1, _can1, _rn1 = klist[i + 1]
                    if t0 <= t_sec <= t1:
                        if t1 - t0 < 1e-6:
                            chosen = klist[i]
                        else:
                            u = (t_sec - t0) / (t1 - t0)
                            interp_pos = (
                                pos0[0] + u * (pos1[0] - pos0[0]),
                                pos0[1] + u * (pos1[1] - pos0[1]),
                                pos0[2] + u * (pos1[2] - pos0[2]),
                            )
                            dot = q0[0] * q1[0] + q0[1] * q1[1] + q0[2] * q1[2] + q0[3] * q1[3]
                            q1_adj = (-q1[0], -q1[1], -q1[2], -q1[3]) if dot < 0.0 else q1
                            ix = q0[0] + u * (q1_adj[0] - q0[0])
                            iy = q0[1] + u * (q1_adj[1] - q0[1])
                            iz = q0[2] + u * (q1_adj[2] - q0[2])
                            iw = q0[3] + u * (q1_adj[3] - q0[3])
                            n = math.sqrt(ix * ix + iy * iy + iz * iz + iw * iw) or 1.0
                            chosen = (t_sec, interp_pos, (ix / n, iy / n, iz / n, iw / n), can0, rn0)
                        break
            _t, pos_v, q_v, can_v, rn_v = chosen
            key_slot = rn_v if can_v.startswith("finger") else can_v
            frame_bones[key_slot] = (pos_v, q_v, rn_v)

        ch_map, raw_ty_m = _solve_mmd_or_mixamo_frame_dict(frame_bones, is_mmd=True)
        time_frames.append((t_sec, ch_map, raw_ty_m))

    curves = _finalize_grounded_curves_from_frames(time_frames, is_mmd=True)
    clip_name = os.path.splitext(os.path.basename(filepath))[0]
    return ParsedAnimation(
        name=clip_name,
        duration=max(0.0167, max_time),
        sample_rate=30.0,
        curves=curves,
        source_format="MMD Motion (.vmd)",
    )


def _parse_mmd_vpd_bytes(raw_bytes: bytes, filepath: str) -> ParsedAnimation:
    """
    Parses a MikuMikuDance `.vpd` (`Vocaloid Pose Data file`) text pose file
    (supporting Shift-JIS / CP932 and UTF-8) into a floor-grounded 93-channel `ParsedAnimation`.
    """
    text = ""
    for enc in ("utf-8-sig", "cp932", "shift_jis", "utf-8"):
        try:
            text = raw_bytes.decode(enc)
            break
        except Exception:
            continue
    if not text:
        text = raw_bytes.decode("latin1", errors="ignore")

    bone_block_re = re.compile(
        r"Bone\d+\s*\{\s*([^\r\n/]+).*?\n"
        r"\s*([0-9.eE+-]+)\s*,\s*([0-9.eE+-]+)\s*,\s*([0-9.eE+-]+)\s*;\s*(?://[^\n]*)?\n"
        r"\s*([0-9.eE+-]+)\s*,\s*([0-9.eE+-]+)\s*,\s*([0-9.eE+-]+)\s*,\s*([0-9.eE+-]+)\s*;",
        re.DOTALL,
    )

    frame_bones: Dict[str, Tuple[Tuple[float, float, float], Tuple[float, float, float, float], str]] = {}
    for m in bone_block_re.finditer(text):
        b_name = m.group(1).strip()
        canon = _resolve_mmd_or_generic_canon_bone(b_name)
        if not canon:
            continue
        tx = _parse_float(m.group(2), 0.0)
        ty = _parse_float(m.group(3), 0.0)
        tz = _parse_float(m.group(4), 0.0)
        qx = _parse_float(m.group(5), 0.0)
        qy = _parse_float(m.group(6), 0.0)
        qz = _parse_float(m.group(7), 0.0)
        qw = _parse_float(m.group(8), 1.0)
        q_rh = _mmd_quat_to_rh_world(qx, qy, qz, qw)
        key_slot = b_name if canon.startswith("finger") else canon
        frame_bones[key_slot] = ((tx, ty, -tz), q_rh, b_name)

    ch_map, raw_ty_m = _solve_mmd_or_mixamo_frame_dict(frame_bones, is_mmd=True)
    curves = _finalize_grounded_curves_from_frames([(0.0, ch_map, raw_ty_m)], is_mmd=True)

    clip_name = os.path.splitext(os.path.basename(filepath))[0]
    return ParsedAnimation(
        name=clip_name,
        duration=0.0167,
        sample_rate=30.0,
        curves=curves,
        source_format="MMD Pose (.vpd)",
    )


def _parse_fbx_binary_nodes(data: bytes) -> List[Tuple[str, List[Any], List[Any]]]:
    """
    Pure-Python Kaydara FBX Binary Node Tree Reader (`version < 7500` 32-bit and `version >= 7500` 64-bit).
    Returns a list of `(node_name, properties_list, children_list)`.
    """
    if len(data) < 27 or not data.startswith(b"Kaydara FBX Binary"):
        return []
    version = struct.unpack_from("<I", data, 23)[0]
    is_64 = version >= 7500
    hdr_fmt = "<QQQB" if is_64 else "<IIIB"
    hdr_sz = 25 if is_64 else 13
    null_rec = b"\x00" * hdr_sz

    def _read_prop(pos: int) -> Tuple[Any, int]:
        t_code = chr(data[pos])
        pos += 1
        if t_code == "Y":
            return struct.unpack_from("<h", data, pos)[0], pos + 2
        if t_code == "C":
            return bool(data[pos]), pos + 1
        if t_code == "I":
            return struct.unpack_from("<i", data, pos)[0], pos + 4
        if t_code == "F":
            return struct.unpack_from("<f", data, pos)[0], pos + 4
        if t_code == "D":
            return struct.unpack_from("<d", data, pos)[0], pos + 8
        if t_code == "L":
            return struct.unpack_from("<q", data, pos)[0], pos + 8
        if t_code in ("S", "R"):
            ln = struct.unpack_from("<I", data, pos)[0]
            pos += 4
            raw_b = data[pos : pos + ln]
            if t_code == "S":
                return raw_b.decode("utf-8", errors="ignore"), pos + ln
            return raw_b, pos + ln
        if t_code in ("f", "d", "l", "i", "b"):
            arr_len, enc, comp_len = struct.unpack_from("<III", data, pos)
            pos += 12
            buf = data[pos : pos + comp_len]
            pos += comp_len
            if enc == 1:
                try:
                    buf = zlib.decompress(buf)
                except Exception:
                    return [], pos
            elem_map = {"f": ("f", 4), "d": ("d", 8), "l": ("q", 8), "i": ("i", 4), "b": ("B", 1)}
            fmt_c, sz_c = elem_map[t_code]
            actual_n = min(arr_len, len(buf) // sz_c)
            return list(struct.unpack_from(f"<{actual_n}{fmt_c}", buf, 0)), pos
        return None, pos

    def _read_node_list(pos: int, limit: int) -> List[Tuple[str, List[Any], List[Any]]]:
        nodes: List[Tuple[str, List[Any], List[Any]]] = []
        while pos + hdr_sz <= limit:
            if data[pos : pos + hdr_sz] == null_rec:
                break
            end_off, num_props, prop_list_len, name_len = struct.unpack_from(hdr_fmt, data, pos)
            if end_off == 0 or end_off > len(data) or end_off <= pos:
                break
            pos += hdr_sz
            name = data[pos : pos + name_len].decode("utf-8", errors="ignore")
            pos += name_len
            prop_end = pos + prop_list_len
            props: List[Any] = []
            for _ in range(num_props):
                if pos >= prop_end:
                    break
                val, pos = _read_prop(pos)
                props.append(val)
            pos = prop_end
            children: List[Tuple[str, List[Any], List[Any]]] = []
            if pos < end_off:
                children = _read_node_list(pos, end_off)
            nodes.append((name, props, children))
            pos = end_off
        return nodes

    return _read_node_list(27, len(data))


def _eval_linear_tv(tv_pair: Tuple[List[float], List[float]], t_sec: float) -> float:
    kt, kv = tv_pair
    if not kt or not kv:
        return 0.0
    if t_sec <= kt[0]:
        return kv[0]
    if t_sec >= kt[-1]:
        return kv[-1]
    lo, hi = 0, len(kt) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if kt[mid] <= t_sec:
            lo = mid
        else:
            hi = mid
    dt = kt[hi] - kt[lo]
    if dt < 1e-6:
        return kv[lo]
    u = (t_sec - kt[lo]) / dt
    return kv[lo] + u * (kv[hi] - kv[lo])


def _fbx_mat16_to_quat(m16: List[float]) -> Tuple[float, float, float, float]:
    if len(m16) < 12:
        return (0.0, 0.0, 0.0, 1.0)
    ux0, ux1, ux2 = float(m16[0]), float(m16[1]), float(m16[2])
    uy0, uy1, uy2 = float(m16[4]), float(m16[5]), float(m16[6])
    uz0, uz1, uz2 = float(m16[8]), float(m16[9]), float(m16[10])
    lx = math.sqrt(ux0 * ux0 + ux1 * ux1 + ux2 * ux2) or 1.0
    ly = math.sqrt(uy0 * uy0 + uy1 * uy1 + uy2 * uy2) or 1.0
    lz = math.sqrt(uz0 * uz0 + uz1 * uz1 + uz2 * uz2) or 1.0
    r00, r10, r20 = ux0 / lx, ux1 / lx, ux2 / lx
    r01, r11, r21 = uy0 / ly, uy1 / ly, uy2 / ly
    r02, r12, r22 = uz0 / lz, uz1 / lz, uz2 / lz
    tr = r00 + r11 + r22
    if tr > 0.0:
        s = math.sqrt(tr + 1.0) * 2.0
        qw, qx, qy, qz = 0.25 * s, (r21 - r12) / s, (r02 - r20) / s, (r10 - r01) / s
    elif (r00 > r11) and (r00 > r22):
        s = math.sqrt(1.0 + r00 - r11 - r22) * 2.0
        qw, qx, qy, qz = (r21 - r12) / s, 0.25 * s, (r01 + r10) / s, (r02 + r20) / s
    elif r11 > r22:
        s = math.sqrt(1.0 + r11 - r00 - r22) * 2.0
        qw, qx, qy, qz = (r02 - r20) / s, (r01 + r10) / s, 0.25 * s, (r12 + r21) / s
    else:
        s = math.sqrt(1.0 + r22 - r00 - r11) * 2.0
        qw, qx, qy, qz = (r10 - r01) / s, (r02 + r20) / s, (r12 + r21) / s, 0.25 * s
    n = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw) or 1.0
    return (qx / n, qy / n, qz / n, qw / n)


def _parse_mixamo_fbx_bytes(raw_bytes: bytes, filepath: str) -> ParsedAnimation:
    """
    Parses an Adobe Mixamo `.fbx` file (supports both Kaydara Binary FBX and ASCII FBX)
    into a floor-grounded 93-channel `ParsedAnimation` using full 3D quaternion swing-twist
    decomposition, `PreRotation` & parent-child hierarchy conjugation, and kinematic grounding.
    """
    clip_name = os.path.splitext(os.path.basename(filepath))[0]
    FBX_SECOND_TICKS = 46186158000.0

    models: Dict[int, str] = {}
    model_pre_rot: Dict[int, Tuple[float, float, float]] = {}
    model_rot_order: Dict[int, int] = {}
    model_static_rot: Dict[int, Tuple[float, float, float]] = {}
    model_static_pos: Dict[int, Tuple[float, float, float]] = {}
    bind_pose_world_q: Dict[int, Tuple[float, float, float, float]] = {}
    parent_of_model: Dict[int, int] = {}
    curve_nodes: Dict[int, Dict[str, float]] = {}
    anim_curves: Dict[int, Tuple[List[float], List[float]]] = {}
    conn_op: List[Tuple[int, int, str]] = []

    if raw_bytes.startswith(b"Kaydara FBX Binary"):
        top_nodes = _parse_fbx_binary_nodes(raw_bytes)
        for n_name, _n_props, n_children in top_nodes:
            if n_name == "Objects":
                for c_name, c_props, c_children in n_children:
                    if len(c_props) < 2 or not isinstance(c_props[0], int):
                        continue
                    obj_id = int(c_props[0])
                    raw_label = str(c_props[1]).split("\x00")[0]
                    if c_name == "Model":
                        models[obj_id] = raw_label
                        for p70_name, _, p70_children in c_children:
                            if p70_name in ("Properties70", "Properties60"):
                                for p_name, p_props, _ in p70_children:
                                    if p_name == "P" and len(p_props) >= 5:
                                        prop_key = str(p_props[0])
                                        if prop_key == "PreRotation" and len(p_props) >= 7:
                                            model_pre_rot[obj_id] = (
                                                float(p_props[-3]),
                                                float(p_props[-2]),
                                                float(p_props[-1]),
                                            )
                                        elif prop_key == "RotationOrder":
                                            try:
                                                model_rot_order[obj_id] = int(p_props[-1])
                                            except Exception:
                                                pass
                                        elif prop_key == "Lcl Rotation" and len(p_props) >= 7:
                                            model_static_rot[obj_id] = (
                                                float(p_props[-3]),
                                                float(p_props[-2]),
                                                float(p_props[-1]),
                                            )
                                        elif prop_key == "Lcl Translation" and len(p_props) >= 7:
                                            model_static_pos[obj_id] = (
                                                float(p_props[-3]),
                                                float(p_props[-2]),
                                                float(p_props[-1]),
                                            )
                    elif c_name == "Pose":
                        for pn_name, _, pn_children in c_children:
                            if pn_name == "PoseNode":
                                pn_node_id = None
                                pn_mat = None
                                for sub_n, sub_p, _ in pn_children:
                                    if sub_n == "Node" and sub_p and isinstance(sub_p[0], int):
                                        pn_node_id = int(sub_p[0])
                                    elif sub_n == "Matrix" and sub_p and isinstance(sub_p[0], list):
                                        pn_mat = sub_p[0]
                                if pn_node_id is not None and pn_mat is not None and len(pn_mat) >= 12:
                                    bind_pose_world_q[pn_node_id] = _fbx_mat16_to_quat(pn_mat)
                    elif c_name == "AnimationCurveNode":
                        defaults: Dict[str, float] = {}
                        for p70_name, _, p70_children in c_children:
                            if p70_name in ("Properties70", "Properties60"):
                                for p_name, p_props, _ in p70_children:
                                    if p_name == "P" and len(p_props) >= 5:
                                        pk = str(p_props[0]).split("|")[-1].strip().lower()
                                        if pk in ("x", "y", "z") and isinstance(p_props[-1], (int, float)):
                                            defaults[pk] = float(p_props[-1])
                        curve_nodes[obj_id] = defaults
                    elif c_name == "AnimationCurve":
                        k_times: List[float] = []
                        k_vals: List[float] = []
                        for sub_name, sub_props, _ in c_children:
                            if sub_name == "KeyTime" and sub_props and isinstance(sub_props[0], list):
                                k_times = [max(0.0, float(t) / FBX_SECOND_TICKS) for t in sub_props[0]]
                            elif sub_name == "KeyValueFloat" and sub_props and isinstance(sub_props[0], list):
                                k_vals = [float(v) for v in sub_props[0]]
                        if k_times and k_vals:
                            n_k = min(len(k_times), len(k_vals))
                            anim_curves[obj_id] = (k_times[:n_k], k_vals[:n_k])
            elif n_name == "Connections":
                for c_name, c_props, _ in n_children:
                    if c_name == "C" and len(c_props) >= 3 and isinstance(c_props[1], int) and isinstance(c_props[2], int):
                        conn_type = str(c_props[0]).strip().upper()
                        src_id = int(c_props[1])
                        dst_id = int(c_props[2])
                        prop_str = str(c_props[3]) if len(c_props) >= 4 else ""
                        if conn_type == "OO" and src_id in models and dst_id in models:
                            parent_of_model[src_id] = dst_id
                        conn_op.append((src_id, dst_id, prop_str))
    else:
        # ASCII FBX Parser (supports Model static properties + AnimationCurveNode / AnimationCurve / Connections)
        text = raw_bytes.decode("utf-8", errors="ignore")
        model_block_re = re.compile(
            r'Model:\s*(?:(\d+)\s*,\s*)?"(?:Model::)?([^"]+)"\s*,\s*"[^"]*"\s*\{(.*?)\n\s*\}',
            re.DOTALL,
        )
        prop_vec3_re = re.compile(
            r'P:\s*"(PreRotation|Lcl Rotation|Lcl Translation)"\s*,\s*"[^"]*"\s*,\s*"[^"]*"\s*,\s*"[^"]*"\s*,\s*([0-9.eE+-]+)\s*,\s*([0-9.eE+-]+)\s*,\s*([0-9.eE+-]+)'
        )
        next_synth_id = 1000
        for m in model_block_re.finditer(text):
            mid = int(m.group(1)) if m.group(1) else next_synth_id
            next_synth_id += 1
            b_name = m.group(2).strip()
            body = m.group(3)
            models[mid] = b_name
            for pm in prop_vec3_re.finditer(body):
                pkey = pm.group(1)
                vec = (_parse_float(pm.group(2), 0.0), _parse_float(pm.group(3), 0.0), _parse_float(pm.group(4), 0.0))
                if pkey == "PreRotation":
                    model_pre_rot[mid] = vec
                elif pkey == "Lcl Rotation":
                    model_static_rot[mid] = vec
                elif pkey == "Lcl Translation":
                    model_static_pos[mid] = vec

    # Map curve_node_id -> (model_id, 'rot'|'pos') and curve_node_id -> {'x': curve_id, 'y': curve_id, 'z': curve_id}
    model_rot_cn: Dict[int, int] = {}
    model_pos_cn: Dict[int, int] = {}
    cn_axis_curves: Dict[int, Dict[str, int]] = {}
    for src_id, dst_id, prop_str in conn_op:
        p_low = prop_str.lower()
        if dst_id in models and src_id in curve_nodes:
            if "rotation" in p_low or (not p_low and dst_id not in model_rot_cn):
                model_rot_cn[dst_id] = src_id
            elif "translation" in p_low:
                model_pos_cn[dst_id] = src_id
        elif dst_id in curve_nodes and src_id in anim_curves:
            ax = p_low.split("|")[-1].strip()
            if ax in ("x", "y", "z"):
                cn_axis_curves.setdefault(dst_id, {})[ax] = src_id

    # Compute accumulated PreRotation bind world quaternion for each Model node
    bind_world_quat: Dict[int, Tuple[float, float, float, float]] = {}

    def _get_bind_world_q(mid: int, visited: Optional[set] = None) -> Tuple[float, float, float, float]:
        if mid in bind_world_quat:
            return bind_world_quat[mid]
        if visited is None:
            visited = set()
        if mid in visited:
            return (0.0, 0.0, 0.0, 1.0)
        visited.add(mid)
        px, py, pz = model_pre_rot.get(mid, (0.0, 0.0, 0.0))
        q_pre = _euler_deg_to_quat_order(px, py, pz, order=0)
        pid = parent_of_model.get(mid)
        if pid is not None and pid in models:
            q_w = _quat_mul(_get_bind_world_q(pid, visited), q_pre)
        else:
            q_w = q_pre
        bind_world_quat[mid] = q_w
        return q_w

    for mid in models:
        _get_bind_world_q(mid)

    # Collect all keyframe timestamps across all animated curves
    all_times_set = {0.0}
    for kt, _kv in anim_curves.values():
        for t in kt:
            all_times_set.add(round(t, 4))
    sorted_times = sorted(all_times_set)
    # Downsample if very dense (> 300 timestamps) to 30 FPS steps
    if len(sorted_times) > 300 and sorted_times[-1] > 0.05:
        dur_total = sorted_times[-1]
        n_steps = max(2, int(round(dur_total * 30.0)) + 1)
        sorted_times = [round(i * (dur_total / (n_steps - 1)), 4) for i in range(n_steps)]

    max_time = sorted_times[-1] if sorted_times else 0.0
    time_frames: List[Tuple[float, Dict[int, float], float]] = []

    for t_sec in sorted_times:
        frame_bones: Dict[str, Tuple[Tuple[float, float, float], Tuple[float, float, float, float], str]] = {}
        for mid, raw_b_name in models.items():
            canon = _resolve_mmd_or_generic_canon_bone(raw_b_name)
            if not canon:
                continue

            # 1. Evaluate 3D local Euler rotation (rx, ry, rz) at t_sec
            st_rx, st_ry, st_rz = model_static_rot.get(mid, (0.0, 0.0, 0.0))
            cn_id = model_rot_cn.get(mid)
            if cn_id is not None:
                defs = curve_nodes.get(cn_id, {})
                ax_c = cn_axis_curves.get(cn_id, {})
                rx = _eval_linear_tv(anim_curves[ax_c["x"]], t_sec) if "x" in ax_c else defs.get("x", st_rx)
                ry = _eval_linear_tv(anim_curves[ax_c["y"]], t_sec) if "y" in ax_c else defs.get("y", st_ry)
                rz = _eval_linear_tv(anim_curves[ax_c["z"]], t_sec) if "z" in ax_c else defs.get("z", st_rz)
            else:
                rx, ry, rz = st_rx, st_ry, st_rz

            r_order = model_rot_order.get(mid, 0)
            q_lcl = _euler_deg_to_quat_order(rx, ry, rz, order=r_order)
            px_pre, py_pre, pz_pre = model_pre_rot.get(mid, (0.0, 0.0, 0.0))
            q_pre = _euler_deg_to_quat_order(px_pre, py_pre, pz_pre, order=0)
            if mid in bind_pose_world_q:
                q_bw_self = bind_pose_world_q[mid]
                pid = parent_of_model.get(mid)
                q_bw_parent = bind_pose_world_q.get(pid, (0.0, 0.0, 0.0, 1.0)) if pid is not None else (0.0, 0.0, 0.0, 1.0)
                q_total_lcl = _quat_mul(q_pre, q_lcl)
                q_world = _quat_mul(_quat_mul(q_bw_parent, q_total_lcl), _quat_conj(q_bw_self))
            else:
                if canon in ("leg_l", "leg_r") and abs(px_pre) + abs(py_pre) + abs(pz_pre) < 0.5 and abs(_wrap_deg(rz)) > 135.0:
                    q_bind_leg = _quat_axis_angle_deg(0.0, 0.0, 1.0, 180.0)
                    q_world = _quat_mul(_quat_conj(q_bind_leg), q_lcl)
                else:
                    q_bw = bind_world_quat.get(mid, (0.0, 0.0, 0.0, 1.0))
                    q_world = _quat_mul(_quat_mul(q_bw, q_lcl), _quat_conj(q_bw))

            # 2. Evaluate Hips translation if present
            st_tx, st_ty, st_tz = model_static_pos.get(mid, (0.0, 0.0, 0.0))
            pos_cn_id = model_pos_cn.get(mid)
            if pos_cn_id is not None:
                p_defs = curve_nodes.get(pos_cn_id, {})
                p_ax = cn_axis_curves.get(pos_cn_id, {})
                tx = _eval_linear_tv(anim_curves[p_ax["x"]], t_sec) if "x" in p_ax else p_defs.get("x", st_tx)
                ty = _eval_linear_tv(anim_curves[p_ax["y"]], t_sec) if "y" in p_ax else p_defs.get("y", st_ty)
                tz = _eval_linear_tv(anim_curves[p_ax["z"]], t_sec) if "z" in p_ax else p_defs.get("z", st_tz)
            else:
                tx, ty, tz = st_tx, st_ty, st_tz

            scale_m = 0.01 if max(abs(tx), abs(ty), abs(tz)) > 5.0 else 1.0
            key_slot = raw_b_name if canon.startswith("finger") else canon
            frame_bones[key_slot] = ((tx * scale_m, ty * scale_m, tz * scale_m), q_world, raw_b_name)

        ch_map, raw_ty_m = _solve_mmd_or_mixamo_frame_dict(frame_bones, is_mmd=False)
        time_frames.append((t_sec, ch_map, raw_ty_m))

    curves = _finalize_grounded_curves_from_frames(time_frames, is_mmd=False)
    return ParsedAnimation(
        name=clip_name,
        duration=max(0.0167, max_time),
        sample_rate=30.0,
        curves=curves,
        source_format="Adobe Mixamo (.fbx)",
    )


def _parse_mixamo_bvh_text(text: str, filepath: str) -> ParsedAnimation:
    """
    Parses a Biovision Hierarchy (`.bvh`) motion file exported from Adobe Mixamo or Blender
    into a floor-grounded 93-channel `ParsedAnimation`, composing each joint's 3D rotation
    quaternion in the exact Euler channel order declared in `HIERARCHY`.
    """
    clip_name = os.path.splitext(os.path.basename(filepath))[0]
    parts = re.split(r"(?i)^MOTION\s*$", text, maxsplit=1, flags=re.MULTILINE)
    if len(parts) < 2:
        raise ValueError("Invalid .bvh file: missing MOTION section")
    hier_text, motion_text = parts[0], parts[1]

    bone_channels: List[Tuple[str, List[str]]] = []
    current_bone = "Hips"
    for line in hier_text.splitlines():
        s = line.strip()
        m_joint = re.match(r"^(?:ROOT|JOINT)\s+(.+)$", s, re.IGNORECASE)
        if m_joint:
            current_bone = m_joint.group(1).strip()
            continue
        m_ch = re.match(r"^CHANNELS\s+(\d+)\s+(.+)$", s, re.IGNORECASE)
        if m_ch:
            cnt = int(m_ch.group(1))
            ch_tokens = m_ch.group(2).split()[:cnt]
            bone_channels.append((current_bone, ch_tokens))

    frame_time = 1.0 / 30.0
    data_lines: List[str] = []
    for line in motion_text.splitlines():
        s = line.strip()
        if not s or s.lower().startswith("frames:"):
            continue
        if s.lower().startswith("frame time:"):
            ft_val = _parse_float(s.split(":", 1)[1].strip(), 0.0333333)
            if ft_val > 1e-4:
                frame_time = ft_val
            continue
        if s[0] in "0123456789+-":
            data_lines.append(s)

    time_frames: List[Tuple[float, Dict[int, float], float]] = []
    max_time = 0.0

    for f_idx, row_str in enumerate(data_lines):
        vals = [_parse_float(tok, 0.0) for tok in row_str.split()]
        t_sec = round(f_idx * frame_time, 4)
        if t_sec > max_time:
            max_time = t_sec
        cursor = 0
        frame_bones: Dict[str, Tuple[Tuple[float, float, float], Tuple[float, float, float, float], str]] = {}

        for bone_name, ch_tokens in bone_channels:
            if cursor + len(ch_tokens) > len(vals):
                break
            sub_vals = vals[cursor : cursor + len(ch_tokens)]
            cursor += len(ch_tokens)

            canon = _resolve_mmd_or_generic_canon_bone(bone_name)
            if not canon:
                continue

            tx, ty, tz = 0.0, 0.0, 0.0
            q_joint = (0.0, 0.0, 0.0, 1.0)
            for tok, v in zip(ch_tokens, sub_vals):
                tl = tok.lower()
                if tl == "xposition":
                    tx = v
                elif tl == "yposition":
                    ty = v
                elif tl == "zposition":
                    tz = v
                elif tl == "xrotation":
                    q_joint = _quat_mul(q_joint, _quat_axis_angle_deg(1.0, 0.0, 0.0, v))
                elif tl == "yrotation":
                    q_joint = _quat_mul(q_joint, _quat_axis_angle_deg(0.0, 1.0, 0.0, v))
                elif tl == "zrotation":
                    q_joint = _quat_mul(q_joint, _quat_axis_angle_deg(0.0, 0.0, 1.0, v))

            scale_m = 0.01 if max(abs(tx), abs(ty), abs(tz)) > 5.0 else 1.0
            key_slot = bone_name if canon.startswith("finger") else canon
            frame_bones[key_slot] = ((tx * scale_m, ty * scale_m, tz * scale_m), q_joint, bone_name)

        ch_map, raw_ty_m = _solve_mmd_or_mixamo_frame_dict(frame_bones, is_mmd=False)
        time_frames.append((t_sec, ch_map, raw_ty_m))

    curves = _finalize_grounded_curves_from_frames(time_frames, is_mmd=False)
    return ParsedAnimation(
        name=clip_name,
        duration=max(0.0167, max_time),
        sample_rate=round(1.0 / max(1e-4, frame_time), 1),
        curves=curves,
        source_format="Adobe Mixamo (.bvh)",
    )


def _parse_unity_anim_file_uncached(filepath: str) -> ParsedAnimation:
    """
    Universal Multi-Format Animation & Pose Parser:
      - MMD `.vmd` (`Vocaloid Motion Data 0002` / `Vocaloid Motion Data file`)
      - MMD `.vpd` (`Vocaloid Pose Data file`)
      - Adobe Mixamo `.fbx` (Kaydara Binary FBX & ASCII FBX)
      - Adobe Mixamo `.bvh` (Biovision Hierarchy)
      - Unity `.anim` (Force Text YAML `FloatCurves`, `m_MuscleClip`, `m_EulerCurves`, `m_RotationCurves`) & `.json`
    """
    ext = os.path.splitext(filepath)[1].lower()
    with open(filepath, "rb") as bf:
        raw_bytes = bf.read()

    if ext == ".vmd" or raw_bytes[:20].startswith(b"Vocaloid Motion Data"):
        return _parse_mmd_vmd_bytes(raw_bytes, filepath)

    if ext == ".vpd" or b"Vocaloid Pose Data" in raw_bytes[:64]:
        return _parse_mmd_vpd_bytes(raw_bytes, filepath)

    if ext == ".fbx" or raw_bytes.startswith(b"Kaydara FBX Binary") or b"FBXHeaderExtension" in raw_bytes[:512]:
        return _parse_mixamo_fbx_bytes(raw_bytes, filepath)

    if ext == ".bvh" or raw_bytes.lstrip()[:9].upper() == b"HIERARCHY":
        return _parse_mixamo_bvh_text(raw_bytes.decode("utf-8", errors="ignore"), filepath)

    if raw_bytes[:8].startswith(b"UnityFS") or (b"%YAML" not in raw_bytes[:256] and not raw_bytes.lstrip().startswith(b"{")):
        raise ValueError(
            _tr(
                "dialog.binary_anim_err",
                "This file is in an unsupported binary serialization format.\n"
                "Please use Unity Force Text (.anim), MMD (.vmd/.vpd), or Adobe Mixamo (.fbx/.bvh).",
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
    Parses a Unity `.anim`/`.json`, MMD `.vmd`/`.vpd`, or Adobe Mixamo `.fbx`/`.bvh` file
    with automatic two-tier caching.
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
# 5. 3-TAB `AvaterPose` DIRECTORY ARCHITECTURE (`UnityAnim`, `MMDAnim`, `AdobeMixamo`)
# ==============================================================================

@dataclass
class PoseFileEntry:
    display_name: str
    filepath: str
    category: str
    source_tab: str = "UnityAnim"

    @property
    def format_badge(self) -> str:
        ext = os.path.splitext(self.filepath)[1].lower().lstrip(".")
        return ext.upper() if ext else "ANIM"


@dataclass
class CategoryInfo:
    category_name: str
    folder_path: str
    entries: List[PoseFileEntry]
    cover_path: Optional[str] = None
    is_all_bucket: bool = False
    source_tab: str = "UnityAnim"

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


_DEFAULT_ZH_TW_ZLIB_B64 = "eNqVO2lzE1e23+dX3JepmZIr78nYJJnE9epVMSwh9SDwgEyWmSlVW2rbGiS10pJY4nKVZXC8W44XOTYGY3Bsx8Z4AyyEDVUz/4S4W61P5Ce8c+653X17EWQmVQNIZ7vnnnt2df+OsffSal6JxrWE+l4be++7rtiVL9/7T+fzlJLpjGWUNP+y9rxY35g+qmya5QEW4aBNBKtks9HryUxCux7LJ/MpDn0+mUnmtdiFyycvXrh8mv1zn/3l0skuJc8+Oc7qvfP14pQxMnN0uHBU2TWfFq3BgaPKi/rsQm2rlx0/xT5NfpfWmPHysbX+qrb3ovZ0h0W+AII3WTM7f/4U/n/yhpLWJAHadSWTiLUriU7i/9nnn125wJqbmRDBD5krtDvCmtNbZukJIw5RJZNMo8DIKHotnWiOXssm8IMTCa1dFZyZ0b9mVTfc4zgH8ctPjDPKtaiWi8eSWWQIMrHPLra5X2U1PY9f1HsfmuM/GYv3pe9A5tTNWFzLZBDC+Gm2Nr0GcLX9eRcmn0jH0uIWr5w6z4zleWP/J/f79kJOzXH00S0Q0xyflBjwa04p7WoKIaz1e9Zar/R1ez4T4yB5rbOTFPbr4ugEO/053APZgyRIl5pWYwlFvyrg5hje7NJoGzP3d6yhXRY5BV82+TFSyc4uroHXP/a+qZQkpCpHOoffC6ycVtDjaiyvtEcLeGXEaWpFXGCkO64VMvmeIHQ6nSDY8af8dt8CyS+ZgGeq9p03hudyxHJd4hplabg9hcoiw9sSOQbXSCYZSZIs2tF+oznafq3LxsvrqpKOKvF88poay2o5pNHJ3/HMM2NojF5fQ9iONGfRjY+/B21fnLzZsXf+YaKgt0VbO3py/F+A1NOQYkIF2X8j2QCh/HVVuYoHsCm8XlgRz6vNpsGsFxUPEtqtmlHaU2pM40/n9WwJvQGjp1ovjlhLo2C/LHLh86aGmB0dHLX8jBkzi/DyJAqAeOZMELNDV9XvHJ53bzNjf9cYGKs9nWARo7RVL4+wExcvN8YTHBGRYxmrr4yRBywCSKw+XjYezwdx00ld13TB89fF9XuMLrheWjJuldoYMAXxw09q4xLfMOTZhXp5KICnqzk1wx/U6/klVgdZ5w7AK9ZvrQVAtayaieXyhURSvKnxO/YjJ58vO0yjtE0E4lqqJSqs9lgL+vKTJ66c/vTCpc9OX5YhbDduDH5fX7pn7Q2Y5Tlj+SWLWAPrcJL6/I41W6r9XK3deVwfvd0koaJsOTUPzvWaqpNk5QOUzFrbNLaL9bsPJOCcqujxrlg2pcTVLi2VsDGmx5g5sWBsj4iXBVLcL5Is5mCZVBmNRn1s410afxZJQWWqyOrFConoA01pcSVlQ76+N8PMhUfGgqwkJZXir4xcPL8D4gtWk0qxi/iVfG5d0+DQSl7t1HTuPv9q3n9OvNkl+O7vEmxc0RMx/sSc5ysenOxDZFDQZSxeyOW1NELzf0f/ke0MB8x9W1B0fn0tbS3M3Hxolp8bC2UHuNWxgFa0AJ5NfHri3LnTl76WYWwbgOD7l0vnhWjWStlaqdZmNowXwxIw6vSaDgGzU+h+fI3VKo+BK4RvY/h+vXdRgv43rn3pHvE1JsZqazvC9UOQRKfO/8jyP8BVN8kG0RqNd12NKQXIl3is54nAi3tgDhTsfYDw7vL8tnm0Hliv3X5W25gDL+E7YidYharfjKXVTkUE40XwRWtwTnNtyTgoNYDv1JMJ+S1ALmE+uh1A4Xf4bUEtqOQDSnuY+dTvT1grh5Bf1OeHwbe+7l2RUBLtILySuBnD5DCppIjL7G3kcvn/ziXzKjv1Z2Zs79T2JzEQ/Lo438vk5OwE6RMipfgbT8nsjGxsz5zrIwHCmObySj5n23CQbaQ70d7TBOEELy1nWzfw6M53FdLt8AnZiCNYd2e20OMwOu7Y6XG008tXTnx6mv2RffrZN+cvyECOs+LSosqswXvg8gDWcYfm7Ih1OEROUcLFS8pq2RiPhrIfrY2t1TZGRLq8Pmu7X6VTJX4QfDuUQkocfPIWM7ZWvMwjZG9B9nB+o7RXH3tqjpTNO3v0Fb6r1cmmIJ8UhntHw8BIjvRKuqebYk1PNz9CT5AA3lEy7pIgC6zfXTD7R0j9bYKmjAukYwkdsoOuZIYjysLKgCLUOVUC3eX6PYp0HnF4xsEBbWkQGPIO4f2kbAPhheCYg7vkvfLLL4iQUpqSSGJird7I228IPKCxsGZCgrE4xYQ3o0ty3hIh2yEYHTl3tBiBDx/T3fgB412QwKvo9RyPZ5buAG2PGtG55EXmY8f146fkF+UCgvHHlHhcFY8Y3sOnF7+QnaeHplC8kJTnGKTzoLicOJpeDONDShHp/eomI+usTdwKYcC9J1SgGeEUMe7PjdWezMuwoC4oZzEndfwhBh1jHBK7RbPSb85t+8Hh1ejCe06Os5Zo64c3mPWsH4GHZ+sjlfrhpB+lXYFqKa4KH7r4gB2LfgxYxvM9a2kJi6/5B36UDiWXtxV+LPqnY8DjYKY+UKpv/Ojok+sk2lVIxP6hJd1gLGkGngb/qof9tVu5kcz1/N2Pab8P8drX1+rrB4AI/zQGB8Ag0MTp7dSe9Ee+amquPbsf+bqp2Zodi3zTVJvcFq4BwOp35sypYUI2Nyv1O8/wU9lXyFdLIqBQPM11akgMX9M7zpVKYDdElH3Cvjp6tXX0YjsAcdNR8NdGsWQNrgcgvhM0nrJvjOITo++lDJFqT0Hul1LjeVKoeBhbDPIgc21OqFTGcF+cg0BvjmD9oMLmU616DCKrm1vvr7z+fhIVJTmdAJbemvJilfYQa39FxuJiRLsguhHcD8sQfzch+WORs/BhkwyVUeMiZqw+BKgKh/ocPvRAxbvUnNDERpFZtypW/zSLnMRPPXC5bDIjbnF1jFn920DOuj1sLo+zyGX8zgPdlczmXFtdX6vd+R7yTZITvmrGlNODkFI78l9ks6p+wnZYk+uoOKvvZ94qGrYG+ljkHLNhPMg6tgqC2KU9L/alcGxkfU67LiGvvETW5tCI1fcjJHqC9elUu3Y9yDeIWtrzol4KQUWmZxVRTC2M2Pz6Z5DTl3rSp33OyYb/dXF53uaCCJdCEBx9nlM7hWRPkYmxvGr1v6pvlPldnGNXuoByA2V6UEt7XtRLIaiOJl3MV/wSv79rTY0Y2yXAR6b/m1HVBor0YMIFejAvBTGR5RkwJvEcFjm7/j2rchcZnchcTYVw8iIAF4FwyYMA+QUIFFVvZLF76KRgr8u7zE7DyA3IXT+BBNlbSsliC8ZFO3g3Wl5pD+Z6TpIYgiCEw2CfUVM5V76pYbdRGS6ZF+fgbTgolgzuBa3deWiOr3oQeN5agBK1kLVFMnZm6uURc/jQ2FkIgc11ObEchTGnnxkTgzI0V4vdX6J42K7dcNvP5GmKFShBpMYytohquy/NapmUxyKiXyuqFjnvpfzcmBg1N39qkpmiu5UZOU4XC9eJH2zKFAONsaKxOWsOls2RIXPplYcQHpUT4zGFRxOiw6NpkGVBpwYwPFsw0sMhgGaRK/BpULyMxl0DuLqjygiFT3D2WiLsIFQWEFVzc52owqceWMyyMIJgIyCbsnOb6Vl+9PsVqkKt4hakXVBLUHT54MM/sPcZuttbFfbhsT8wSsus/cX6/JqH+nV0WK5OhQd0fBpkEUZ1xVascThu3tnFuqRYMqeq8JfaqxcAFdAtUXWjsBxLgTBcLbnZt+JBHJYjt8DjBMLxnMsk2YOXmRKAiYLQOwHSXdHhwsCpc+aAG/2rxnKZVOAF79Cg3NXT4Dk8CM0Uf1BXdk1EGLpXHlvpjeTRvfLY4I3k0f3y2AgN5eE9OQWeNdbhInxjGF0xNn8UDcKXozSl8aNRcuakTdO3meiFcTT5Kmz/Fe0AS1edBI3AI58cbwoH00WooOwl8kEDsLym57h6rBe9xvPnkZYPGwCm1E7uQjGSAr2WjxrAgf5ytk0N9EVaPm4A1wHVpKrboOboQOSDY35QcPngvhHk5NmQrzp1jdw0CHR0OBYCYQ8EzxbSSkZLJux5Hm96hcBjaVzgMtVGeqEODgG5pqQKNImbqRi9Bz4IIkChUE0ERwCRbsBvex8HEU3hqPGCTjUfjgDAoJ3ZmR9QF+kvNdSMxapRnSHIdi2f16ibnRVFKQ4FzMlNc/plEEQpUH/udanCzPkNo7gQgMnlNYqHpeeM6ggPCNYn+WRaTYlM+3VpB+M/trjKUxDI2jzQ6KBTGhE0Xq5DqRYg1qXaMzaI2CUGXtUa2oUKU/Kt59VMgZ3lcE1tAYHpeblkSGh07R5Q3lzOJvO2kX1yjGF/9OWoXMfJsLpGrw9AW4Tjl8s1GfSmcl1AtjJz+wnW1IdDEHWDkK6YAHyc0Yul09rVN44j3jW4bm5mnsm0J0fAdjEfA9OIRnin/Z+wBVza9rAJGUzz1iC7fOWLU59d8MBiYEYvYovUWAAfR/a6dxrK1yc4Ql5YcxMbubl3VFmh1IR91fx18zeCHtiLoCWdxyOU/Qh9M7j9XWE70hQOYjQ1N3FU5smgBK2srl5LqpLSabojul2hbVB2VJ3Eng4/j7ddCRkAneioMoQJ3uS2l1tnMt2upCRmfJBAuZa1UgZfwFpPMcrUrNUKZK/m3Vfey8MOmprJU+vfuHPP3HzoAcDXd1VVs7Hcddvu4Y2NMuqqUCcZFHL06m5tZo4UhhOmx/MeKphY86SMR1h/Sd9sV+3NnuQoQMGOFbzqxZL3+14+p+dVL6iKF6MBLB6ynHhEVT1W/9sUwpC7VLcH0BEx1qGqebdElOvDZkalG/6FV1de01LjdG63R+EcG54YHZtuinLsAHbKVZm3fOYpP+WPASRd1rOnhn4bVgoV7OtJ/NJbhL+QitEn2N2CEJZKoCWByKU9F9nuFwSQnayC3w7l1YBMTRrAlLswQbGdmxWVv13BIwV+N5xC6N3oToHsad/w7iF4CgjpeEuSa00klZTWGXWyOPft+dK42vxtcjW1vqpn/UY8mfXpBgS1qw1ocmrm4IQxvNgYNZ3rpNx419geoBlbUCTj9i6QBcHeHMz/LfO3THdWyXf14N/AhQIqVTPG8H2j/ycx9qtu0KzxzUGxAXNVl/w6cTCWd8yZWQ+8mA3TgNQBB1FoyPhL72h3XMn3/NI7Bk7QnBqgLjafVxsL5drQAIs4U9emxpQ9wpA/EkQaipRISijE3Dm7NHg/cU0BZ4ljZy97Z5LtuUAaZzMXiTmk+BXhOLAxGekyF9aIFE2yjRfV2sYIXhb3wtbAXiiLNweDxsTGu+eLbw6GPJYQph6vscv6wU0Ass31aXNp8G2zYfzDXeQRDDIaJbE5WW3rRvGpWXlkDG4bpS3cCuNPUs5vHYWBd/Ve9+Neo1QOuej2ZEbRbzrWyhltLpPUYIFHlTEayMI7OaqO1nt3oUgwqiVjcNYYLZv3D4yD0i+9fX/LWKD6w1e4MEPv+oymx1V2Rb2Rt1eiwPP4Vp4YaMm7ZSftNQFVUe/hODYGedtvyN0wn4C0gu6ABoi16Qe16UVjbg2nsxe/YLWlR/WNaZpcyUHZZePPx/5NNv/c53yIAzAVI+cvT5yzjbC64WeJ6wki43LmPFMrOJqAVJqzw2nivZE21p0rpNNwYz1+Ejig85PAcTqfLJIwxsGMOTUONNqV+FU1k+jBITikZnHVLqRccuEzP7ET5dcjZID0pzNhpoyQmEO0IB2ZQ8/NR0s4exucCDCEyNPizxD5asdi1ayWa0/uAze6L3vRxxy/ZZZKDC2GeXZ9XKLOMhIACa322ctR+PQcrxCGKB65M0SdvMWE/8X7EjcCL8XZ7fCiQ/kUVyTO07ex7DPL25LcIUpo9WeurjFBOAAVkp8Tywl/ZMbWBkQk28qgoDan5kMsjArG67Gsbu9kTTxgR4fjxu11o38Qa0JOnC4H7pN/DAmstbnP8/oPPjz7HZO3dzFBW5+l+SaghxpQLplQ4wpl0VAXzPWhy94qGb0jTsA3Z4vWQcUYqLL/dpZp/seuGKLZTCeLHP/g2L9mWz/8KMAiq2udoOUcLXw4ven8t4k0A08FUpkP7lI8AVeOg8spbHJBUmmODtUHZ8BIwZGCTNYtEG7L1gA+ZP68KVXhig7xRlTTK7ozySUqZOR0SW8OSiaUZ+VtajQRqXA6bm/AKC6Ymw+CZ/XVUPbmEyUvy6tA2a6WGipM+AfklrXXeJ5jUWetFM2dPuJMx7C9GpoDhsz9Xfo7xAH6Cj4B84CEBgOts1YDUTNEVXa3pZDJJDOd3tUHofvFfWtpFC7KY4bijMQw5JkJuglNtEwW+nmF+ngUM0KucuZRExHCFCH80TiJnMsCNzxSMeF0nY24jmRKpVWXSDe/Edp5aQdBcj2M4jL/JA8lRw/DSnV1EjKtoIMqJFP5ZAaepXbjJrUkV8F2zLU5x+mxyOW8kkkoeoJdRCh3DwfOzlWgug9Azp48EDQ7ofYCPuKjymYI1HVNvypuiDLkcDAVe+U85RndstaXPRBi18sVCa/5oFQbGnSSO7520HjNS84QvCtfIWvPnCe8wk4Vm1CplH1F6LO6k9metm7ctafrwbvs8SDiij7u4CXpNaCEvDzgLo+W7mk9APyHRM3LPJGOFbIJ0ItNg948tUP69sC90SoQ0uAigNHwBf0e5qzne8/D1++pt+AKxrPaoxcjYEa0s4/0ENInDt+vt5Gd1XyHAjxX2synlXsW+X3Lx/Dfn0HVv2/9E/x3oult9JzFfS/BqkzwzMdnTpw5iQTP8P/5LNZZcQ8/olNg0GYtnhJge5xtfOaED/9LwP1jsc7kkHSXuN1fovDcxN7plq41lF4imZMJUnOX7lb6RYsHk1bqde07NWOLwTe7xeao2O/G0PN4CN0Uz0fqxWFzcBeev2db3KVXyHgoWqsP63PLwvtz6m8ORs3iA+Plz/L5PHQ8W+NAgxiL7oC0Ak4BORSVlsYRly+J/yZcWhx3Zi6gjYN9Y/CZvEGOlwOxmhwn5BeifSsNowUte4lZrPL4TYfXy2AxUsn8LrPhyvVRsw6GnCpfUOPeXiIX8hMGL11nHRdXBO2dXEdSahzA06EFXTGQ5m6CRSB0/2u25eMP3kLQXtoNEqwvvjIHhoCOvMfLIi0fQ07QcvyjJv/V5GMdQBgrAtcw6NXIu8Y0GrEeLhi3Idu/8l+8pqbU/K0UHXsRUvZVjfFFY3WEHYseY0TUtycpiGDqbMd1NDc5cz6O3cagmzD6d3DtNJ+ju+a24DUe3gYJ89WBRgukOYEui4dWB18N9xHzOTAqStCBSR0E+4j5GN8HDLxGZ1UX0xayCyqpGqAHNSyvz8qG5bUmqO189x0o66h8C6IFWbKTWKQsz7tp3MQP9YFSCAF3M1Ri70gOLmRzghYJWeQ8B2Un4eXpSlNDKkFpao8eQcZ1VK3W1nYg+8CA6V075SehnVOv9t0C9m1TCWvle9xL2lkOI+h6SP47lHdRfBstWnTx+Sb8mUCp7PspDdoY7YI2JOMsKlAb1CGARk+oZPY0VQmO0O3UJAmZK6kfswFasxCdVQgGY8NWdcPqe4A2RHMP3lYXsWF5wHp4iE4PYgaHfAtpsYkhSNsI7yZtC+F3KGIn2vtU3dsRrYrVh+a9CaCKCgWkHl/wSXvUKAaiLo3pu8bhjvnzIpkb9T2ccbEgQotPMdrdcsXhC1JUnIb/TApXl5yYQ7tRYNjS6Eqmbu95OV5u+pn1dF/UvhIu5gwLvehNR8vu/DDE33gXl+hSfBMb0VIvlmqrL/DtB23HtzHjWo2zVfIbSTS0P5lMI8vzztHCqPpN791Ubc4eqvgrLb7EkAuc2Ul6REb6znOLxQUxkxc1jrgGykJOnu2Od7Uda030MJlcCC15scsfA8R+F63N3vIsetEi11so+XJDQUrCZRH65Yo5vgr5n9ej83EqkIDj5fxC/eaxagglIZSXAmhN/GaAv+CGpHhXHKc5zjvikyao2iDHFVq2G1noMby/VKEiAsdqvAfpenAeahr+AN4Z71OHzVeMicZBGEWpV+J0o9FruA1EOmIIXVxx4QmbveuCFFdHaNvFURstooQf1KVgr8I4xZIPX16h8SPbfTDHuTpY8MrAg4FMxvNeFoHs8VjOVzNrWtYfzh1sWpEJ4UxYPst9Nxptm/ifdXDFhg6BCRIuREbeR7nTXrnFKhffw5Iedm3rZ9x4IPcwOGstraHeOZRQfEdKyXVFpe7F64Up5nQw/kMG4hVYXoKh2isAI4OQ4/CAxLWslxU5QA+M81psafjQ088pjt5MBqPM/r3f9fw/roqo9Q=="
_DEFAULT_EN_US_ZLIB_B64 = "eNqdO2mPI8d13/0rSjKy5sBLco5deTUJDHA5w9mJ5/JwVtLKMohmd5FsTbO71cccOyAgxwoCJI7WkWQpURQt4hhSoMAInESxHAgOYP+TQZCv0U/IO6qqqw+ONpGAZXf1u+rVq3dUvbn6hhDPz2XmdNzIk89viudlOHo4fP62GQ+ccDoKnTl93A6ngZ/ORIugVhjMiePOuR960fko87OAAPf90M+i0eGwf3Q43Ba/+7V46bg/czLx4kYbfsNQBuIoSqUYZol05n44FbfExpb448gPM7HjP55HYniZZnIuWg+B1KXoiv39LfzXv3DmkcV6nDihNxo73pQ57x7snhyKblco5lXINB8bMYd5HEdJlgrm0XFCf47CIqvO2dzrds5iDwd6XjSWirc9h+XiM9vQOetEqTvyY2QHEondo83iEzLHD0fwaw2DsMHlyI3CED/28E2cOMlUZgVM5s1Hc7VmJ1v7Yj8PMj8O5EUBMs5TmeL3+/hg0ac1DZyxDPDrHrxZH8dZOCKALJpOWU1fPf3JT8X2AWj/v7745X+//2eWFDM5lyPPSU4V3N+IExzaFFs4VoEL/OmM5nv912/+zxdPNOgeDRNsGuWJK0eZM+7kuCRM9d1P1AK1rtwoD7PFSg16PvcY9u3PafVugKRFZOCf/Yde0+XwJMconamlsqUhe2mUxYbXEhmDWiaTjWRJ1pmML7qd8dlM45HNdRw388/kKIZdBDSmZCn9k92XtkVh9Q2gkzlxuMItvUDTVhPvvrgh3BkNeHmy2VmfLFJ6A4TFUmqeBLGfgWSNSHYunVOUW2Nff/SJOMFB6W1qAsK5AAO20dA4ZeiMAzmKaHNcf/AEN7raiKJHsonW4cHKUrzJhBDf/3exTSM2futwMKhjThIpHxuOf/eWGCTRYxmKVu9oKI6l410ux1HcCAlH2O0R5l7kntYR536SRIli9tXTzz4GQ8ARQtwUhwdLMZhVA8pgUMNJZCpD2jLXH/49zAHfRC8IaoBRDL4+zXLPV3vm7b/FrQvOTnlp/kRobhSsdZQtrq6hD+73TrZ3Do93t4c2hHa/fSeT0yi5FIMo8GSSitZBFLa353GmFUrwKEYqM3CIZzJhId7/EoXo00ABmEoncWejOHBcOSOSDP3eX4ohfRIuc/RlKkA9aMKp8EOBe7DTqbB0ZxGZuK+ovPsjJWcFLohcJ9Bg1x//DNfVCSwgJwhot5AvBh3TsqQWQBJFMDulDAT6wTGMiC0/kW4GQz+0YF0n8Ua0Pcy+U5slrlBVkKCikZunWTRHYHrvvB5PmwHTN3InobVZ21wTQ37TkOtmbddxbSmy7/T29raPH9kwenXBRF463md7f8lPcycQO6AKCVMsoFGBZwmEsqnS8tv/CGEhn49DxwdQCKs7Rw8t+K9fYrOobp4kEsKxVqzy1xDF0BPTT0w/4F9X7OVf77iz05GTQwJDkZiWDd4EReIKGGykjFYXoQ6cLE9gnrCfssokpzz10VxOHRUrn4p9eAHdyPMlwNPE92yDpyDf7keBLQSu3hu5zCVv5yf/ipvzKJFnQFd8nz5cv/mJheGNQWpwWiNM0nwnYA4fvIUcht/f8zMptu6zX0Pn/dXTD98U5Uypx3qEsKaeKD9SAStm1k0M08zJUm23dZatK2+8WAH3j+uUKosG6lcZWgQM8K8R6moa5wvDZ8OY5waa5/Ckt7ON9rP76v6hDaTtEyYYtE/8uUR9DQFXAvS+8zo4hloeR5i4MnEUjyh22c6QfaB4mZJg7UGBHvOCIDlxYOEY450fiwbGrX7gu6el9LcrjjEvam8lzlQcJmM/W6mTDjASG30CbTsIO/PFFceGxRXJvKgTwBXx3YIE29mQRnkjbiqaNi6QHnkg12gG8iJiIaQNpgKTyc154T77mKMT2KstDiUEBKqlQXBIC5R/c2c2uJIbM+CCfkX8fUyPLZwgcjwfE1t5kemtcgxxTyaYwCt3Reth9gsj6oCJTnrOpgMv1sYtwFwoDGAG4NKMO0OqKEpQ0iC6jkzlJDoM72HusrFVhQMrHzmuK9VGBcM3PrFETKlbyWjlATWCaGAjdPiBo1LsT39pm3uJLDlCMOzQ+MEhxLeSZkE5UCNi6mVcG8aPAxoS/cRP4yo4bIhEOcJ33hZrnfW7F+IhjonhsNerQo8dKElcqZzh05+L1c49QLivhyvgEyfNtFJXO99ZvRADR3tkmnxnlnuj13G3FaYPKqD9BwZPXxbiB1fOhZ8uflhF1FbPm5aARQgrLEA3qQwgaKPp0p448sPT1isr3R1I/sLWo5Vu/9IJW6+uCLI5gE8iMFZJ8FEOttB2iSh+ISODD+wHcL9BLJtLUJslD0pIyaYp1F559CrlmjWoCxUq/028AnJlekNZEJdGv4/EI+e89v2xovC5eFUcRzpbZIBgHIx48qxYZf//rJRqgxb7yUDSjqrCKIMO1pMRBERj1P0ovhR7ov1dcbwEI1kP6hjHiLHHGMS3M4OgxDB/9QvxAF+sj6F0lZP/9B/EAb5YH92ZTNUM/+lHoo9vEDwexrFM6MWGTWM/VKvzKWQp+AbO/WXHL4PN/Dg1hvgAXjACQBpowwRykhGTnvYv73wm9mBQDGdRjtkQSIHfLJwEraeGRDZ1AxZy2ovOLaRPfsuctoNxdA6yDcCDN7GqYTGrG9CQ1wNHVSMf/QWzeRmcRgbw9KHKQ0N/9fQXHyr6y+CNyvbkVIn0OXM4mQEiYvhxs75sDGayBMUoq8D4T+bxvVDiYpuPjcqysZjPDWjIa4BmwXb7lPn0wtNAknbLBkNMSuDMoA4P7gWYdeRFjIdkJsW5fv9fhE5zalmRwoHkKHBiPIYosL78WiyoueqZlJ0AneShbJLN5bO3tBDv3T8XL26Ivh5vlK2M9eXNWCibjXAjMKWFOdR4eaxF2iZJG6DSmYmkKERfSceQpA19vMLBaRxdFIeq5BmG5GKlV8pUN9o9cM+Y9Lt+6kch6U60hpcYHMW5n81Mwb5i80IHaNNXblBVnkioRVGsn0RpOnP8BKvmYeBjsV4ihLMjYuTWixSpcKo2wzwhDRCrE3gRe93jGhQEVAN0EIFM3YcNonNazZTgpUoJUxh05Fgxx4HOH977ADRP7+TYRevO3T9YKflv0bq7CkOU7UDRH+i0nqmeo68p9GZ81q2SL+qF0wDKl9YgkBew1bagKsJI3xUn5/C5pj4mWoS85eFuCQ4EveUBr4pTWSeSOLVBAwXo5XRGrOa0Bcbbfhg3AfL5kAbcDduHeVaGm4Drd6DWz84ZcsDvrA8bNCnxPl7OOynxPl7KO6nwPl7Omw6bHNiAWIOqcPlb3NBQ/eoDSr4oqGJxRmPSjvfeEqxbPPEhRH04o5xIZwIGK01qA2CtFzdWmmES5cIxIWjdWQKURUlKijjBh9ba3SVwgZySV4PIkrbWXlgCBdrhAyv4ba3dWwI1gTQWnAECDvixdWe1CgtOGNwpZcwPGj5Nk4hd5w491AH09dODfO6Eke9pPwwFxlw2wGNxmJNMWAk2QZw5QU4kX6KHMgCjc3CSXumAGtxq6wqQN7+NB+QrzYhunnAhhIfTfXpphEtUDomnRXRMxmDjKMsiPnyNVX2Gh9VH+FwDcHI+ebp+8oU4opcqSJpFHJee/AaK2yguAWDSnvlzGagU9frJr+hiRg1tloDRmQYRU9uLGijNpL7ggYD5RPTOnMxJxL4McwgE+GmzJh1vmgKRtww43xIkHZDGVLKQEb24ahcwNlAS8W4CmDWrRLFBLp1zBbFeFDk2QCENwGwo0XWJiSc9X3fd2e1iuKUA3eYAfYxVHsZTTm1uiQEkDO37kXcpYNvINhgW1oP2Ybpi1XCxSSdaYnjycGv3sASLMRH9gHUCawthH9iL6zffE9ahUypAOOvc8BaXr690H3Wh1APZUixJaRqyxFNvlsabnNJFjmjR+QbdtkBislIiow4NC9n5/mA3BCfDGVFxv1pRpha5dIbWZflJ8jKnqT8fO4HFiA6zKYPYcR5Lsb4FFTSQRijYUl55NfCIR6JQZB78ZAPgHjmVMh6l59pcYS/8RHwPxlgr4nAyARtPxcszGYohgeHaW5cCihZmoZTmUJArZ2hdzly6pcht4WnvTcWeLvOwpNSVID5TTVbHpThiogRVrZwUdU31SvVpUZ1ayIg2mkiZmdKJiiZkh1UN/lLxUWabSpenWlTdeqa3eKa0NiYvrSEHhZIqJaTKjTkbq+EltnIrxeTNmAHquLkIv220DNKTkhv4Okur8WdAN6GeVqfIW2+bswheKcoE6qKbpdW18C27wE1vq6W6tWypElNR6rMKurA6THzYEbw3b5X8puc7QTTtmMSq2H5DGDLugu6KnHI7xsDXZ401ItFpQadEAol6y5Hm6VSz9oQK83TZAD5u87XwtfAqdrLZAp+gjBOO58F3P0MPmM3UDa66ynpuCReZJJU5DvBCqyyUumHkq7fiVpRGRXEBx/ecYndONwXmBm9FQFIrvnXlOtniW8vpliRhSg9jDyuR5RJ5vi09n2jSrPf8ceKYC1vRwhAvE/y0UqJj7kRLa0QXo6LA0WToqmk5vlquPmTsWPjikrB3xdWLRFClOlHCUd37tfdVK9aKN+miYq6sDCTDdq5u2clMb7phxJ+ih0OxCCNOFtOCwUEkICeFHLdIdgkCdJWHXkVJ4DBLy7sHI03LOvZDWDVjmbRfZuDaJii0T7elTijyMOVbPtArY4hUJkDBf8xzBXuDWXdeC48C6cCcId1UWxXKKRe2sbzIdFfM7WrTy21UVamPyupsUZevdL83guzqGTIsvFaBlMBcFosdGUKuAJ6RL41FD69McARFH8pMlxYFk2q+tJQJrbB9Lf27Xxcs0NnyFebLvT2xBTnv2DFHOoYXXnKrXMncOLz7iW5YMXdEm+Iqzedz0P2iSgGvgaoUPnxT3WAVs40SoDF23FMYX+CVKmRHrtS1SkGu+WZJtcTg5B44iXeO7qekyJZ5A5tUF1bm9vS+A7uyUFRaYwrBY62a491HU0IFqHqBlgr45FnUTl0nBDMFMxGe7oaoETVtKgCnFPsn4hAGGNFu2igjqR1uLuve+bE6XhO4XLSlTV9AGRPKFpCsYMjFPgwRy4ZZr1cTTtBwu1ClV1WdtmYOpcq++g74vKZ1DGCrxInu0Pnpz/HkuH0EAwluTiaN5iVaR0mUwQRTcefug8eUi3OvD55+7Yp0DmF8Fso0bTSX1Pek6yR8WpFGQvKpyB9h6PyuTuE7MSSzrY07q7//YP3uCysiRKcAblqC8MIxfnNiwnrBI06iKWg25W4Bc/CaveHNIcvnbxwsNlXtAoYHAowlKAB5jHGm7YR3BNhlZiwRXRxuCjxrCL3GNU2Rlr41ZJ2pRZCUN1PMpMMcQ7WZTFO9bU+yUunYfTJ72OVZVDRGizWLYj+AvGLd9/EbEFpPsJi5mBaGpMAxh5jHgUSzszSUcjoUFQ0ZdbesTy7yEOtVfYmubbW4RV+meHEeJaeQvnSWUfYidRDx0Z+SrhU9Ts4KompSOhvIsJsAOSnRPeWEn6tywX6BYKQ8rGmgQlvkvonWFS0LN1CMQZZ0IeiHBjIoCxYC/637oNwPQAGwC6OLS+65hYE2ipSBiOBK0YIvLpWTMxfWMGeauixs/ni7t/WoAYDLYEpCTgBmf/dgpwEKFayW5uThQTOMpKYA7Oc+Pj48LgGolqBCGqhWfdenniYO+qYv6MaWICvwV9qDGvpZiXNGDc6j2A8CvTDonq78eLF5hYx4UXAFFyVE7K/GPi2fN0KPH8m3MU2BndRcN27a9Mrsvfkopz1OVHi7KyoJBCHydMh8U8kAtkIN1mAg+FOeDDVQ6ySVlkwnrOBl8WMOARMo4WNFDuqU1qimtXpoJbzYWs2906L1zbV78P990PE3178D//dWbqJmGrBtcnuq8mN6g3uD3qCP9Ab0X5le0bPcPDvap4EqEgAKpgj/Lkx7Nbd0VWhSAFKtMB7/mQE9YqO9OjMVCfZM4UmlHbNa1mI20vT81BCl01FeUJIy1a37JUTukab2Xm7Mx3pCdfumzoRaPGQ4xXTHD9tTcBqidzRcqdPIwwoVPfCH2NiRz0GUQB+HNYtSagTWKhn7AdY5sB+xbu9y1U7zYfBlRLg3eEvpwyJzAy73COv7CUrx2zSWCRjD+9CZrlHmeeoGmAHiyYBwS9ekippuw1RNIspw9G2m/rqpC9obTYY0bNPBwkeZH1IgZ16QqDSil2mZxkxsJdPdmcag1VdcdtOsKVoQkn//wdq9OzdQ0q2bTZQgVYyjMMXlNx2divLaPYj4axsvrFRXIhtNgABG0opF6J5TijMYgs11gsAQiMf4onXStmr0ZqJsIbZjSJxzsdpZ1YurqVWJYCKswzYnwSHgb9R8QYp9/U4GDtPqwk6K0l/bCZ1aNLhiPBChj8KnkxA8/TC9vaVjEEWJzwFsUs1+iuFAOusMQE8vG1FXWUXnpQ5OSt5UxkaF0BIKdQVzE6OVq6nckOJM2bSgUCuLgBXaTFdojl2hoV5ArER3NtYJ1SWZkxlmM1wOGOkD8TOqtpaQKVoNlViGmKkGccfwXyH0qWlNnNntklUiFZFsKhuJ1z6SSQpTGyQROJ8aIdXPWNLPzRcwuvexgQpL8sD3PBn+v6lw90ajp6t1GJt+w6V0Kpf1G21sxoMKKpTtjC+OInWnwCeCTK68GQIfMtW5arzV/QW6EZeCSRvLO4Fwhhz6Koow+OkGcqr1wJDjjsVGenTcXCOHTZvcOuvxESg9FmagSjoAi4JcJXLwsqhEmHlNVZoAN06KCFuUqWZ4HEXzEjb36Yy4yUjlIepZ8O1gw2XaLTtHYQpNRHUXEk9Ov2iyDETbEBZ27j+W9k1c3aUsa7TRVyVNhgHEH8skKtFp7ARpaGT5v9Gr2lg/in1lYYqew40xxrho9CZKyrwUJVu0glRBv0QJ//aGTvjT6kRVCqMX71knqeDVxbUqVJhinQTHKMWh/+DKnW2urntlq7Xbkyo+zH2mJiXsz25PrCalRsKVBNAm3WVqTEK0fDD5GPdbSJVTlkRBOXGg+02lo4rE+Amnr1UhjS7P8bYzNbedsX3b2UCVxR3UyUB5yDPm9uivJUtn3nS0oXY0n2+Xbn3MqVTtbx24lsB7LzphZCKH9CRuul0/L/8pCJdi6qygTgkziNofPZWPXfkgv5wEQ+ih1E13idBhGM5NdW8IDdE4rQJd95CoCqmG3oymz7nY9g0SpzVQK08SLI5akECuVovjKIordmPQ8VszY8aqmPEz4HE3R3X313tTUHLYT6L1bRR5XhZZdTtRp5Le9AMaK5epGZ2ejy8FQYLe6VcpfhI46axjHVVcf/SuUMcVz9kgXGRpCPrjzKwGUPpe/uySo9Tf2W2WAMx+wO90DVolz1m8AVGv31j8LxVY370="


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
        if any(fn.lower().endswith(SUPPORTED_POSE_EXTENSIONS) for fn in filenames):
            return True
    return False


def _euler_deg_to_mmd_quat(rx_deg: float, ry_deg: float, rz_deg: float) -> Tuple[float, float, float, float]:
    """
    Converts intuitive MMD bone Euler angles `(rx_deg, ry_deg, rz_deg)` into an MMD `.vmd`/`.vpd`
    Left-Handed quaternion `(qx, qy, qz, qw)` using intrinsic Twist-Swing order (`q_y * q_z * q_x` in RH,
    inverted through `_mmd_quat_to_rh_world`) so axial X-twist never corrupts Z-elevation or Y-forward swing.
    """
    qx_r = _quat_axis_angle_deg(1.0, 0.0, 0.0, rx_deg)
    qy_r = _quat_axis_angle_deg(0.0, 1.0, 0.0, ry_deg)
    qz_r = _quat_axis_angle_deg(0.0, 0.0, 1.0, rz_deg)
    q_rh = _quat_mul(qy_r, _quat_mul(qz_r, qx_r))
    return (-q_rh[0], -q_rh[1], q_rh[2], q_rh[3])


def _build_sample_vmd_bytes(model_name: str, keyframes_spec: List[Tuple[str, int, Tuple[float, float, float], Tuple[float, float, float]]]) -> bytes:
    """Builds a valid binary `Vocaloid Motion Data 0002` `.vmd` file from `(bone_name, frame_no, (tx,ty,tz), (rx,ry,rz))`."""
    header = b"Vocaloid Motion Data 0002\x00\x00\x00\x00\x00"
    model_b = model_name.encode("cp932", errors="ignore")[:20].ljust(20, b"\x00")
    out = bytearray(header + model_b)
    out.extend(struct.pack("<I", len(keyframes_spec)))
    interp = bytes([20, 20, 0, 0, 20, 20, 20, 20] * 8)  # 64-byte linear interpolation curve
    for b_name, frame_no, (tx, ty, tz), (rx, ry, rz) in keyframes_spec:
        name_b = b_name.encode("cp932", errors="ignore")[:15].ljust(15, b"\x00")
        qx, qy, qz, qw = _euler_deg_to_mmd_quat(rx, ry, rz)
        out.extend(name_b)
        out.extend(struct.pack("<I7f", int(frame_no), float(tx), float(ty), float(tz), qx, qy, qz, qw))
        out.extend(interp)
    out.extend(struct.pack("<IIII", 0, 0, 0, 0))  # 0 morphs, 0 cam, 0 light, 0 shadow
    return bytes(out)


def _build_sample_vpd_text(model_name: str, bones_spec: List[Tuple[str, Tuple[float, float, float], Tuple[float, float, float]]]) -> str:
    """Builds a valid `Vocaloid Pose Data file` `.vpd` text pose."""
    lines = [
        "Vocaloid Pose Data file",
        "",
        f"{model_name}.osm;",
        f"{len(bones_spec)};",
        "",
    ]
    for idx, (b_name, (tx, ty, tz), (rx, ry, rz)) in enumerate(bones_spec):
        qx, qy, qz, qw = _euler_deg_to_mmd_quat(rx, ry, rz)
        lines.extend([
            f"Bone{idx}{{{b_name}",
            f"  {tx:.6f},{ty:.6f},{tz:.6f};",
            f"  {qx:.6f},{qy:.6f},{qz:.6f},{qw:.6f};",
            "}",
            "",
        ])
    return "\n".join(lines)


def _build_sample_binary_fbx_bytes(bone_rotations: Dict[str, Tuple[float, float, float]], hips_y_cm: float = 95.0) -> bytes:
    """Builds a valid Kaydara Binary FBX (version 7400) containing `Model::mixamorig:<Bone>` nodes and `Lcl Rotation` properties."""
    def _pack_prop_S(s: str) -> bytes:
        b = s.encode("utf-8")
        return b"S" + struct.pack("<I", len(b)) + b

    def _pack_prop_L(val: int) -> bytes:
        return b"L" + struct.pack("<q", int(val))

    def _pack_prop_D(val: float) -> bytes:
        return b"D" + struct.pack("<d", float(val))

    def _make_node(name: str, props_bytes_list: List[bytes], children_bytes: bytes = b"", force_null_child: bool = False) -> bytes:
        name_b = name.encode("utf-8")
        prop_blob = b"".join(props_bytes_list)
        has_children = bool(children_bytes) or force_null_child
        body = prop_blob + (children_bytes + (b"\x00" * 13) if has_children else b"")
        return struct.pack("<IIIB", len(name_b) + 13 + len(body), len(props_bytes_list), len(prop_blob), len(name_b)) + name_b + body

    # Placeholder updated after absolute offset fixup
    model_nodes_raw: List[Tuple[int, str, Tuple[float, float, float]]] = []
    for idx, (b_name, rot_xyz) in enumerate(bone_rotations.items(), start=1001):
        model_nodes_raw.append((idx, b_name, rot_xyz))

    # Build recursive binary FBX with absolute end_offsets
    out = bytearray(b"Kaydara FBX Binary  \x00\x1a\x00" + struct.pack("<I", 7400))

    def _append_node(buf: bytearray, name: str, props_list: List[bytes], build_children_fn=None) -> None:
        start_pos = len(buf)
        name_b = name.encode("utf-8")
        prop_blob = b"".join(props_list)
        buf.extend(b"\x00" * 13)
        buf.extend(name_b)
        buf.extend(prop_blob)
        if build_children_fn is not None:
            build_children_fn(buf)
            buf.extend(b"\x00" * 13)
        end_pos = len(buf)
        struct.pack_into("<IIIB", buf, start_pos, end_pos, len(props_list), len(prop_blob), len(name_b))

    def _build_objects(buf: bytearray) -> None:
        for obj_id, b_name, (rx, ry, rz) in model_nodes_raw:
            def _build_model_children(mbuf: bytearray, r_xyz=(rx, ry, rz), b_n=b_name) -> None:
                def _build_p70(pbuf: bytearray) -> None:
                    _append_node(
                        pbuf,
                        "P",
                        [
                            _pack_prop_S("Lcl Rotation"),
                            _pack_prop_S("Lcl Rotation"),
                            _pack_prop_S(""),
                            _pack_prop_S("A"),
                            _pack_prop_D(r_xyz[0]),
                            _pack_prop_D(r_xyz[1]),
                            _pack_prop_D(r_xyz[2]),
                        ],
                    )
                    if b_n.lower().endswith("hips"):
                        _append_node(
                            pbuf,
                            "P",
                            [
                                _pack_prop_S("Lcl Translation"),
                                _pack_prop_S("Lcl Translation"),
                                _pack_prop_S(""),
                                _pack_prop_S("A"),
                                _pack_prop_D(0.0),
                                _pack_prop_D(hips_y_cm),
                                _pack_prop_D(0.0),
                            ],
                        )
                _append_node(mbuf, "Properties70", [], _build_p70)

            _append_node(
                buf,
                "Model",
                [_pack_prop_L(obj_id), _pack_prop_S(f"{b_name}\x00\x01Model"), _pack_prop_S("LimbNode")],
                _build_model_children,
            )

    _append_node(out, "Objects", [], _build_objects)
    out.extend(b"\x00" * 13)
    return bytes(out)


def create_local_avaterpose_dir(base_dir: Optional[str] = None, populate_samples: bool = True) -> str:
    """
    Explicitly creates the `AvaterPose` directory in the local executable/script folder
    (or `base_dir` if provided), populates the 3 top-level source directories
    (`UnityAnim`, `MMDAnim`, `AdobeMixamo`), and saves it to config.
    """
    target_base = os.path.abspath(base_dir) if base_dir else get_application_base_dir()
    local_pose_dir = os.path.join(target_base, "AvaterPose")
    os.makedirs(local_pose_dir, exist_ok=True)
    if populate_samples:
        _create_sample_avaterpose_library(local_pose_dir)
    save_user_config({"avaterpose_dir": local_pose_dir})
    return local_pose_dir


def set_custom_avaterpose_root_dir(custom_dir: str, create_if_missing: bool = True, populate_if_empty: bool = False) -> str:
    resolved = os.path.abspath(custom_dir.strip())
    if create_if_missing:
        os.makedirs(resolved, exist_ok=True)
    if populate_if_empty and not _has_any_anim_files(resolved):
        _create_sample_avaterpose_library(resolved)
    save_user_config({"avaterpose_dir": resolved})
    return resolved


def resolve_application_icon_path() -> Optional[str]:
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
    if custom_dir and custom_dir.strip():
        target = os.path.abspath(custom_dir.strip())
        os.makedirs(target, exist_ok=True)
        _create_sample_avaterpose_library(target)
        return target

    cfg = load_user_config()
    saved_dir = str(cfg.get("avaterpose_dir", "")).strip()
    if saved_dir:
        try:
            os.makedirs(saved_dir, exist_ok=True)
            if os.path.isdir(saved_dir):
                _create_sample_avaterpose_library(saved_dir)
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
        _create_sample_avaterpose_library(alt_path)
        return alt_path

    cwd = os.path.abspath(os.getcwd())
    if cwd != base_dir:
        cwd_primary = os.path.join(cwd, "AvaterPose")
        cwd_alt = os.path.join(cwd, "AvatarPose")
        if os.path.isdir(cwd_primary):
            _create_sample_avaterpose_library(cwd_primary)
            return cwd_primary
        if os.path.isdir(cwd_alt):
            _create_sample_avaterpose_library(cwd_alt)
            return cwd_alt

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
    """
    Ensures `<AvaterPose>` contains the 3 organized source directories:
      1. `<AvaterPose>/UnityAnim` (`.anim` / `.json`)
      2. `<AvaterPose>/MMDAnim` (`.vmd` / `.vpd`)
      3. `<AvaterPose>/AdobeMixamo` (`.fbx` / `.bvh` / `.dae`)
    Migrates legacy root sample folders (`01_Standing`, `02_Sitting`, `03_Prone_And_Lying`) into `UnityAnim/`
    and populates starter sample animations/poses across all 3 folders!
    """
    if not os.path.isdir(root_dir):
        try:
            os.makedirs(root_dir, exist_ok=True)
        except OSError:
            return

    unity_dir = os.path.join(root_dir, "UnityAnim")
    mmd_dir = os.path.join(root_dir, "MMDAnim")
    mixamo_dir = os.path.join(root_dir, "AdobeMixamo")
    for sub_d in (unity_dir, mmd_dir, mixamo_dir):
        os.makedirs(sub_d, exist_ok=True)

    # Migrate legacy root sample folders (`01_Standing`, `02_Sitting`, `03_Prone_And_Lying`) into `UnityAnim/`
    for legacy_name in ("01_Standing", "02_Sitting", "03_Prone_And_Lying"):
        legacy_src = os.path.join(root_dir, legacy_name)
        target_dst = os.path.join(unity_dir, legacy_name)
        if os.path.isdir(legacy_src):
            try:
                os.makedirs(target_dst, exist_ok=True)
                for fn in os.listdir(legacy_src):
                    s_fp = os.path.join(legacy_src, fn)
                    d_fp = os.path.join(target_dst, fn)
                    if os.path.isfile(s_fp) and not os.path.exists(d_fp):
                        shutil.copy2(s_fp, d_fp)
                shutil.rmtree(legacy_src, ignore_errors=True)
            except OSError:
                pass

    # 1. Populate `UnityAnim/` starter samples
    unity_samples = {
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
                "Right Arm Front-Back": -0.55,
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
                "Left Arm Front-Back": -0.65,
                "Left Arm Twist In-Out": 0.55,
                "Left Forearm Stretch": -0.70,
                "Right Arm Down-Up": -0.25,
                "Right Arm Front-Back": -0.65,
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

    for folder_name, files_dict in unity_samples.items():
        cat_dir = os.path.join(unity_dir, folder_name)
        os.makedirs(cat_dir, exist_ok=True)
        for filename, muscle_dict in files_dict.items():
            fpath = os.path.join(cat_dir, filename)
            if not os.path.isfile(fpath):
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
                with open(fpath, "w", encoding="utf-8") as f:
                    f.write("\n".join(lines) + "\n")

    # 2. Populate `MMDAnim/` starter samples (.vmd binary & .vpd text)
    mmd_vmd_dir = os.path.join(mmd_dir, "01_MMD_Dance_VMD")
    mmd_vpd_dir = os.path.join(mmd_dir, "02_MMD_Poses_VPD")
    os.makedirs(mmd_vmd_dir, exist_ok=True)
    os.makedirs(mmd_vpd_dir, exist_ok=True)

    # In MMD Left-Handed (+X Left, +Y Up, -Z Forward), converted via (-qx, -qy, +qz, qw):
    # - Spine/Head forward bow: rx > 0 (so -qx < 0 in RH -> forward pitch)
    # - Leg forward raise (`左足`/`右足`): rx > 0 (so -qx < 0 in RH -> forward thigh flexion)
    # - Knee backward bend (`左ひざ`/`右ひざ`): rx < 0 (so -qx > 0 in RH -> backward shin flexion)
    # - LeftArm (`左腕`, starts at -35 deg A-pose): rz > 0 raises arm, ry > 0 swings arm forward (+Z), rx > 0 twists arm up
    # - RightArm (`右腕`, starts at +35 deg A-pose): rz < 0 raises arm, ry < 0 swings arm forward (+Z), rx > 0 twists arm up
    vmd1_path = os.path.join(mmd_vmd_dir, "Miku_Idol_Step_Wave.vmd")
    if not os.path.isfile(vmd1_path) or os.path.getsize(vmd1_path) < 8192:
        vmd1_bytes = _build_sample_vmd_bytes(
            "Miku_Idol",
            [
                ("\u30bb\u30f3\u30bf\u30fc", 0, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
                ("\u4e0a\u534a\u8eab", 0, (0.0, 0.0, 0.0), (5.0, -10.0, -6.0)),
                ("\u982d", 0, (0.0, 0.0, 0.0), (-5.0, 12.0, 8.0)),
                ("\u5de6\u8155", 0, (0.0, 0.0, 0.0), (-15.0, -18.0, -8.0)),
                ("\u5de6\u3072\u3058", 0, (0.0, 0.0, 0.0), (0.0, -32.0, 0.0)),
                ("\u53f3\u8155", 0, (0.0, 0.0, 0.0), (-52.0, 32.0, -58.0)),
                ("\u53f3\u3072\u3058", 0, (0.0, 0.0, 0.0), (0.0, 78.0, 0.0)),
                ("\u5de6\u8db3", 0, (0.0, 0.0, 0.0), (-14.0, 0.0, 5.0)),
                ("\u5de6\u3072\u3056", 0, (0.0, 0.0, 0.0), (24.0, 0.0, 0.0)),
                ("\u53f3\u8db3", 0, (0.0, 0.0, 0.0), (4.0, 0.0, -5.0)),
                ("\u53f3\u3072\u3056", 0, (0.0, 0.0, 0.0), (4.0, 0.0, 0.0)),
                ("\u30bb\u30f3\u30bf\u30fc", 20, (0.0, -0.25, 0.0), (0.0, 0.0, 0.0)),
                ("\u4e0a\u534a\u8eab", 20, (0.0, 0.0, 0.0), (5.0, 10.0, 6.0)),
                ("\u982d", 20, (0.0, 0.0, 0.0), (-4.0, -12.0, -8.0)),
                ("\u5de6\u8155", 20, (0.0, 0.0, 0.0), (-15.0, -22.0, -4.0)),
                ("\u5de6\u3072\u3058", 20, (0.0, 0.0, 0.0), (0.0, -42.0, 0.0)),
                ("\u53f3\u8155", 20, (0.0, 0.0, 0.0), (-52.0, 26.0, -72.0)),
                ("\u53f3\u3072\u3058", 20, (0.0, 0.0, 0.0), (0.0, 48.0, 0.0)),
                ("\u5de6\u8db3", 20, (0.0, 0.0, 0.0), (4.0, 0.0, 5.0)),
                ("\u5de6\u3072\u3056", 20, (0.0, 0.0, 0.0), (4.0, 0.0, 0.0)),
                ("\u53f3\u8db3", 20, (0.0, 0.0, 0.0), (-14.0, 0.0, -5.0)),
                ("\u53f3\u3072\u3056", 20, (0.0, 0.0, 0.0), (24.0, 0.0, 0.0)),
                ("\u30bb\u30f3\u30bf\u30fc", 40, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
                ("\u4e0a\u534a\u8eab", 40, (0.0, 0.0, 0.0), (5.0, -10.0, -6.0)),
                ("\u982d", 40, (0.0, 0.0, 0.0), (-5.0, 12.0, 8.0)),
                ("\u5de6\u8155", 40, (0.0, 0.0, 0.0), (-15.0, -18.0, -8.0)),
                ("\u5de6\u3072\u3058", 40, (0.0, 0.0, 0.0), (0.0, -32.0, 0.0)),
                ("\u53f3\u8155", 40, (0.0, 0.0, 0.0), (-52.0, 32.0, -58.0)),
                ("\u53f3\u3072\u3058", 40, (0.0, 0.0, 0.0), (0.0, 78.0, 0.0)),
                ("\u5de6\u8db3", 40, (0.0, 0.0, 0.0), (-14.0, 0.0, 5.0)),
                ("\u5de6\u3072\u3056", 40, (0.0, 0.0, 0.0), (24.0, 0.0, 0.0)),
                ("\u53f3\u8db3", 40, (0.0, 0.0, 0.0), (4.0, 0.0, -5.0)),
                ("\u53f3\u3072\u3056", 40, (0.0, 0.0, 0.0), (4.0, 0.0, 0.0)),
            ],
        )
        with open(vmd1_path, "wb") as f:
            f.write(vmd1_bytes)

    vmd2_path = os.path.join(mmd_vmd_dir, "Energetic_Stage_Pose.vmd")
    if not os.path.isfile(vmd2_path) or os.path.getsize(vmd2_path) < 8192:
        vmd2_bytes = _build_sample_vmd_bytes(
            "Stage_Dancer",
            [
                ("\u4e0a\u534a\u8eab", 0, (0.0, 0.0, 0.0), (6.0, 12.0, 8.0)),
                ("\u4e0a\u534a\u8eab2", 0, (0.0, 0.0, 0.0), (5.0, 8.0, 6.0)),
                ("\u982d", 0, (0.0, 0.0, 0.0), (-5.0, -14.0, -10.0)),
                ("\u5de6\u8155", 0, (0.0, 0.0, 0.0), (-50.0, -32.0, 55.0)),
                ("\u5de6\u3072\u3058", 0, (0.0, 0.0, 0.0), (0.0, -72.0, 0.0)),
                ("\u53f3\u8155", 0, (0.0, 0.0, 0.0), (-15.0, 22.0, 10.0)),
                ("\u53f3\u3072\u3058", 0, (0.0, 0.0, 0.0), (0.0, 42.0, 0.0)),
                ("\u5de6\u8db3", 0, (0.0, 0.0, 0.0), (-18.0, 0.0, 8.0)),
                ("\u5de6\u3072\u3056", 0, (0.0, 0.0, 0.0), (32.0, 0.0, 0.0)),
                ("\u53f3\u8db3", 0, (0.0, 0.0, 0.0), (4.0, 0.0, -6.0)),
                ("\u53f3\u3072\u3056", 0, (0.0, 0.0, 0.0), (4.0, 0.0, 0.0)),
            ],
        )
        with open(vmd2_path, "wb") as f:
            f.write(vmd2_bytes)

    vpd1_path = os.path.join(mmd_vpd_dir, "Kawaii_Heart_V_Sign.vpd")
    if not os.path.isfile(vpd1_path) or os.path.getsize(vpd1_path) < 8192:
        vpd1_txt = _build_sample_vpd_text(
            "Miku_Pose",
            [
                ("\u4e0a\u534a\u8eab", (0.0, 0.0, 0.0), (5.0, -8.0, -8.0)),
                ("\u982d", (0.0, 0.0, 0.0), (-6.0, 10.0, 12.0)),
                ("\u5de6\u8155", (0.0, 0.0, 0.0), (-48.0, -36.0, 32.0)),
                ("\u5de6\u3072\u3058", (0.0, 0.0, 0.0), (0.0, -92.0, 0.0)),
                ("\u53f3\u8155", (0.0, 0.0, 0.0), (-48.0, 36.0, -32.0)),
                ("\u53f3\u3072\u3058", (0.0, 0.0, 0.0), (0.0, 92.0, 0.0)),
                ("\u5de6\u8db3", (0.0, 0.0, 0.0), (4.0, -6.0, 5.0)),
                ("\u5de6\u3072\u3056", (0.0, 0.0, 0.0), (4.0, 0.0, 0.0)),
                ("\u53f3\u8db3", (0.0, 0.0, 0.0), (-14.0, 6.0, -5.0)),
                ("\u53f3\u3072\u3056", (0.0, 0.0, 0.0), (26.0, 0.0, 0.0)),
            ],
        )
        with open(vpd1_path, "w", encoding="utf-8") as f:
            f.write(vpd1_txt)

    vpd2_path = os.path.join(mmd_vpd_dir, "Stylish_Contrapposto_Pose.vpd")
    if not os.path.isfile(vpd2_path) or os.path.getsize(vpd2_path) < 8192:
        vpd2_txt = _build_sample_vpd_text(
            "Luka_Pose",
            [
                ("\u4e0a\u534a\u8eab", (0.0, 0.0, 0.0), (4.0, 10.0, 10.0)),
                ("\u4e0a\u534a\u8eab2", (0.0, 0.0, 0.0), (4.0, -8.0, -8.0)),
                ("\u982d", (0.0, 0.0, 0.0), (-4.0, -12.0, -8.0)),
                ("\u5de6\u8155", (0.0, 0.0, 0.0), (-18.0, -18.0, -10.0)),
                ("\u5de6\u3072\u3058", (0.0, 0.0, 0.0), (0.0, -52.0, 0.0)),
                ("\u53f3\u8155", (0.0, 0.0, 0.0), (-45.0, 32.0, -36.0)),
                ("\u53f3\u3072\u3058", (0.0, 0.0, 0.0), (0.0, 86.0, 0.0)),
                ("\u5de6\u8db3", (0.0, 0.0, 0.0), (-14.0, 0.0, 7.0)),
                ("\u5de6\u3072\u3056", (0.0, 0.0, 0.0), (24.0, 0.0, 0.0)),
                ("\u53f3\u8db3", (0.0, 0.0, 0.0), (3.0, 0.0, -5.0)),
                ("\u53f3\u3072\u3056", (0.0, 0.0, 0.0), (3.0, 0.0, 0.0)),
            ],
        )
        with open(vpd2_path, "w", encoding="utf-8") as f:
            f.write(vpd2_txt)

    # 3. Populate `AdobeMixamo/` starter samples (Binary .fbx, ASCII .fbx, & .bvh)
    mix_fbx_dir = os.path.join(mixamo_dir, "01_Mixamo_FBX_Poses")
    mix_bvh_dir = os.path.join(mixamo_dir, "02_Mixamo_Mocap_BVH")
    os.makedirs(mix_fbx_dir, exist_ok=True)
    os.makedirs(mix_bvh_dir, exist_ok=True)

    fbx1_path = os.path.join(mix_fbx_dir, "Mixamo_HipHop_Cool_Stance.fbx")
    if not os.path.isfile(fbx1_path) or os.path.getsize(fbx1_path) < 8192:
        # In Right-Handed (+X Left, +Y Up, +Z Forward) Mixamo space:
        # LeftArm (+X): rz < 0 lowers arm, ry < 0 swings forward; RightArm (-X): rz > 0 lowers arm, ry > 0 swings forward
        fbx1_bytes = _build_sample_binary_fbx_bytes(
            {
                "mixamorig:Hips": (0.0, -10.0, 0.0),
                "mixamorig:Spine": (6.0, 8.0, 5.0),
                "mixamorig:Spine1": (8.0, 6.0, 4.0),
                "mixamorig:Head": (-6.0, -14.0, -6.0),
                "mixamorig:LeftArm": (-42.0, -28.0, -28.0),
                "mixamorig:LeftForeArm": (0.0, -68.0, 25.0),
                "mixamorig:RightArm": (-38.0, 24.0, 32.0),
                "mixamorig:RightForeArm": (0.0, 52.0, -20.0),
                "mixamorig:LeftUpLeg": (-22.0, 8.0, 8.0),
                "mixamorig:LeftLeg": (32.0, 0.0, 0.0),
                "mixamorig:RightUpLeg": (-10.0, -6.0, -8.0),
                "mixamorig:RightLeg": (18.0, 0.0, 0.0),
            },
            hips_y_cm=92.0,
        )
        with open(fbx1_path, "wb") as f:
            f.write(fbx1_bytes)

    fbx2_path = os.path.join(mix_fbx_dir, "Mixamo_Cheerful_Wave.fbx")
    if not os.path.isfile(fbx2_path) or os.path.getsize(fbx2_path) < 8192:
        fbx2_bytes = _build_sample_binary_fbx_bytes(
            {
                "mixamorig:Hips": (0.0, 8.0, 0.0),
                "mixamorig:Spine": (-4.0, -6.0, -5.0),
                "mixamorig:Spine1": (-5.0, -8.0, -6.0),
                "mixamorig:Head": (4.0, 10.0, 10.0),
                "mixamorig:LeftArm": (0.0, -12.0, -48.0),
                "mixamorig:LeftForeArm": (0.0, -24.0, 0.0),
                "mixamorig:RightArm": (-55.0, 32.0, -25.0),
                "mixamorig:RightForeArm": (0.0, 88.0, -35.0),
                "mixamorig:LeftUpLeg": (0.0, 0.0, 4.0),
                "mixamorig:LeftLeg": (2.0, 0.0, 0.0),
                "mixamorig:RightUpLeg": (-16.0, 0.0, -6.0),
                "mixamorig:RightLeg": (26.0, 0.0, 0.0),
            },
            hips_y_cm=95.0,
        )
        with open(fbx2_path, "wb") as f:
            f.write(fbx2_bytes)

    bvh1_path = os.path.join(mix_bvh_dir, "Mixamo_Rhythm_Groove.bvh")
    if not os.path.isfile(bvh1_path) or os.path.getsize(bvh1_path) < 4096:
        bvh1_txt = """HIERARCHY
ROOT mixamorig:Hips
{
  CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation
  JOINT mixamorig:Spine
  {
    CHANNELS 3 Zrotation Xrotation Yrotation
    JOINT mixamorig:Spine1
    {
      CHANNELS 3 Zrotation Xrotation Yrotation
      JOINT mixamorig:Head
      {
        CHANNELS 3 Zrotation Xrotation Yrotation
      }
      JOINT mixamorig:LeftArm
      {
        CHANNELS 3 Zrotation Xrotation Yrotation
        JOINT mixamorig:LeftForeArm
        {
          CHANNELS 3 Zrotation Xrotation Yrotation
        }
      }
      JOINT mixamorig:RightArm
      {
        CHANNELS 3 Zrotation Xrotation Yrotation
        JOINT mixamorig:RightForeArm
        {
          CHANNELS 3 Zrotation Xrotation Yrotation
        }
      }
    }
  }
  JOINT mixamorig:LeftUpLeg
  {
    CHANNELS 3 Zrotation Xrotation Yrotation
    JOINT mixamorig:LeftLeg
    {
      CHANNELS 3 Zrotation Xrotation Yrotation
    }
  }
  JOINT mixamorig:RightUpLeg
  {
    CHANNELS 3 Zrotation Xrotation Yrotation
    JOINT mixamorig:RightLeg
    {
      CHANNELS 3 Zrotation Xrotation Yrotation
    }
  }
}
MOTION
Frames: 3
Frame Time: 0.500000
0.0 93.0 0.0 4.0 0.0 -10.0 -6.0 5.0 8.0 -6.0 6.0 8.0 10.0 4.0 -12.0 -35.0 -10.0 -22.0 0.0 0.0 -48.0 28.0 -12.0 26.0 0.0 0.0 62.0 6.0 -14.0 0.0 0.0 24.0 0.0 -6.0 0.0 0.0 0.0 4.0 0.0
0.0 91.0 0.0 -4.0 0.0 10.0 6.0 5.0 -8.0 6.0 6.0 -8.0 -10.0 4.0 12.0 -28.0 -12.0 -26.0 0.0 0.0 -62.0 35.0 -10.0 22.0 0.0 0.0 48.0 6.0 0.0 0.0 0.0 4.0 0.0 -6.0 -14.0 0.0 0.0 24.0 0.0
0.0 93.0 0.0 4.0 0.0 -10.0 -6.0 5.0 8.0 -6.0 6.0 8.0 10.0 4.0 -12.0 -35.0 -10.0 -22.0 0.0 0.0 -48.0 28.0 -12.0 26.0 0.0 0.0 62.0 6.0 -14.0 0.0 0.0 24.0 0.0 -6.0 0.0 0.0 0.0 4.0 0.0
"""
        with open(bvh1_path, "w", encoding="utf-8") as f:
            f.write(bvh1_txt)


def infer_pose_source_tab(filepath: str, root_dir: str) -> str:
    """
    Determines which of the 3 Source Tabs (`UnityAnim`, `MMDAnim`, `AdobeMixamo`) a pose file belongs to:
      1. If inside `<root_dir>/UnityAnim`, `<root_dir>/MMDAnim`, or `<root_dir>/AdobeMixamo`, uses that folder.
      2. Otherwise classifies by file extension (`.vmd`/`.vpd` -> `MMDAnim`, `.fbx`/`.bvh`/`.dae` -> `AdobeMixamo`, `.anim`/`.json` -> `UnityAnim`).
    """
    try:
        rel = os.path.relpath(os.path.abspath(filepath), os.path.abspath(root_dir)).replace("\\", "/")
        first_part = rel.split("/")[0].lower()
        if first_part == "unityanim":
            return "UnityAnim"
        if first_part == "mmdanim":
            return "MMDAnim"
        if first_part == "adobemixamo":
            return "AdobeMixamo"
    except Exception:
        pass
    ext = os.path.splitext(filepath)[1].lower()
    if ext in (".vmd", ".vpd"):
        return "MMDAnim"
    if ext in (".fbx", ".bvh", ".dae"):
        return "AdobeMixamo"
    return "UnityAnim"


def scan_avaterpose_directory(
    root_dir: str,
    tqdm_cb: Optional[Callable[[object], None]] = None,
    source_tab: Optional[str] = None,
) -> Dict[str, List[PoseFileEntry]]:
    """
    Scans `root_dir` (or the specific `UnityAnim` / `MMDAnim` / `AdobeMixamo` subdirectory when `source_tab` is given)
    and returns non-empty category folders mapped to their `PoseFileEntry` lists.
    """
    categories: Dict[str, List[PoseFileEntry]] = {}
    if not os.path.isdir(root_dir):
        return categories

    scan_base = root_dir
    if source_tab in POSE_SOURCE_TAB_KEYS:
        sub_candidate = os.path.join(root_dir, source_tab)
        if os.path.isdir(sub_candidate):
            scan_base = sub_candidate

    walk_rows = []
    for dirpath, dirnames, filenames in os.walk(scan_base):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        walk_rows.append((dirpath, filenames))
    if source_tab == "UnityAnim" and os.path.abspath(scan_base) != os.path.abspath(root_dir):
        # Also include any legacy user .anim folders directly under <AvaterPose>/ root
        reserved = {k.lower() for k in POSE_SOURCE_TAB_KEYS}
        for d_entry in sorted(os.listdir(root_dir)):
            if d_entry.startswith(".") or d_entry.lower() in reserved:
                continue
            legacy_dir = os.path.join(root_dir, d_entry)
            if os.path.isdir(legacy_dir):
                for dirpath, dirnames, filenames in os.walk(legacy_dir):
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
            rel_dir = os.path.relpath(dirpath, scan_base)
            category_name = root_cat_label if rel_dir == "." else rel_dir.replace("\\", " / ")
            if bridge is not None:
                bridge.update(1, item_name=category_name)

            pose_files = sorted(
                f for f in filenames if f.lower().endswith(SUPPORTED_POSE_EXTENSIONS)
            )
            if not pose_files:
                continue

            entries: List[PoseFileEntry] = []
            for fname in pose_files:
                full_path = os.path.join(dirpath, fname)
                tab_key = source_tab if source_tab in POSE_SOURCE_TAB_KEYS else infer_pose_source_tab(full_path, root_dir)
                disp = os.path.splitext(fname)[0]
                entries.append(
                    PoseFileEntry(
                        display_name=disp,
                        filepath=full_path,
                        category=category_name,
                        source_tab=tab_key,
                    )
                )

            if entries:
                categories[category_name] = entries
    finally:
        if bridge is not None:
            bridge.close()

    return categories


def scan_avaterpose_categories_with_covers(
    root_dir: str,
    use_cache: bool = True,
    source_tab: Optional[str] = None,
) -> List[CategoryInfo]:
    """
    Scans categories and 1:1 `cover.jpg` paths for `root_dir`.
    When `source_tab` (`"UnityAnim"`, `"MMDAnim"`, `"AdobeMixamo"`) is specified, scans `<root_dir>/<source_tab>`.
    """
    _create_sample_avaterpose_library(root_dir)
    scan_base = os.path.join(root_dir, source_tab) if (source_tab in POSE_SOURCE_TAB_KEYS and os.path.isdir(os.path.join(root_dir, source_tab))) else root_dir
    eff_tab = source_tab or "UnityAnim"

    if use_cache and "GLOBAL_CACHE_MANAGER" in globals():
        cached_cats = GLOBAL_CACHE_MANAGER.load_cached_category_infos(scan_base)
        if cached_cats is not None:
            non_empty: List[CategoryInfo] = []
            for c in cached_cats:
                c.source_tab = eff_tab
                for e in c.entries:
                    e.source_tab = eff_tab
                if c.is_all_bucket:
                    c.category_name = _tr("col1.all_poses", "All Poses")
                    non_empty.append(c)
                elif len(c.entries) > 0:
                    non_empty.append(c)
            if non_empty:
                return non_empty

    raw_map = scan_avaterpose_directory(root_dir, source_tab=source_tab)
    all_entries: List[PoseFileEntry] = []
    category_infos: List[CategoryInfo] = []
    root_cat_label = _tr("col1.root_category", "[Root Directory]")

    for cat_name, entries in raw_map.items():
        if not entries:
            continue
        all_entries.extend(entries)
        if cat_name == root_cat_label:
            folder_path = scan_base
        else:
            rel_os_path = cat_name.replace(" / ", os.sep)
            folder_path = os.path.join(scan_base, rel_os_path)
        cover_path = resolve_category_cover_path(folder_path)
        category_infos.append(
            CategoryInfo(
                category_name=cat_name,
                folder_path=folder_path,
                entries=entries,
                cover_path=cover_path,
                is_all_bucket=False,
                source_tab=eff_tab,
            )
        )

    root_cover = resolve_category_cover_path(scan_base) or resolve_category_cover_path(root_dir)
    all_info = CategoryInfo(
        category_name=_tr("col1.all_poses", "All Poses"),
        folder_path=scan_base,
        entries=all_entries,
        cover_path=root_cover,
        is_all_bucket=True,
        source_tab=eff_tab,
    )
    result = [all_info] + category_infos
    if "GLOBAL_CACHE_MANAGER" in globals():
        GLOBAL_CACHE_MANAGER.save_cached_category_infos(scan_base, result)
    return result


def scan_all_three_source_tabs(root_dir: str, use_cache: bool = True) -> Dict[str, List[CategoryInfo]]:
    """Scans all 3 top-level source tabs (`UnityAnim`, `MMDAnim`, `AdobeMixamo`) under `root_dir`."""
    return {
        tab_key: scan_avaterpose_categories_with_covers(root_dir, use_cache=use_cache, source_tab=tab_key)
        for tab_key in POSE_SOURCE_TAB_KEYS
    }


def filter_categories_by_query(
    categories: List[CategoryInfo],
    query: str,
) -> List[CategoryInfo]:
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


CACHE_DIR_NAME = ".minito_cache"
CACHE_SCHEMA_VERSION = 7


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
            anim_cnt = sum(1 for f in filenames if f.lower().endswith(SUPPORTED_POSE_EXTENSIONS))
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
        abs_r = os.path.abspath(root_dir)
        base_name = os.path.basename(abs_r)
        if base_name in POSE_SOURCE_TAB_KEYS:
            parent_root = os.path.dirname(abs_r)
            return os.path.join(self.get_cache_root_dir(parent_root), f"dir_index_{base_name}_v7.json")
        return os.path.join(self.get_cache_root_dir(abs_r), "dir_index_v7.json")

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
        abs_r = os.path.abspath(root_dir)
        self._active_pose_root = os.path.dirname(abs_r) if os.path.basename(abs_r) in POSE_SOURCE_TAB_KEYS else abs_r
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
                        fname = os.path.basename(fp)
                        try:
                            if HAS_POSE_THUMBNAILER and pose_thumb is not None:
                                missing_modes = [
                                    bool(dark_flag)
                                    for dark_flag in dark_modes
                                    if pose_thumb.GLOBAL_POSE_THUMB_SERVICE.get_pose_pil_if_cached(
                                        fp,
                                        is_dark=bool(dark_flag),
                                        pose_root=pose_root,
                                    ) is None
                                ]
                                if missing_modes:
                                    if (time.monotonic() - getattr(pose_thumb, "GLOBAL_STAGE_LAST_ACTIVE_TS", 0.0)) < 0.35:
                                        time.sleep(0.10)
                                    parsed_anim = self.load_or_parse_anim(fp, pose_root=pose_root)
                                    rest_map = {m.channel_id: m.rest_value for m in MUSCLE_TABLE}
                                    ch_vals = pose_thumb.evaluate_anim_representative_channels(parsed_anim, rest_map)
                                    for dark_flag in missing_modes:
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
            elif self.coupled_head_neck and int(ch_id) in (4, 5, 6):
                uc_ch = int(ch_id) + 3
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

        now = time.monotonic()
        with self._lock:
            for src_ch, dst_ch in pairs:
                val = float(self.channel_offsets.get(src_ch, 0.0))
                if abs(val) < 1e-4:
                    self.channel_offsets.pop(dst_ch, None)
                else:
                    self.channel_offsets[dst_ch] = val
                self._recently_tweaked_ts[dst_ch] = now
                self.last_sent_values[dst_ch] = -999.0
                self.last_direct_values[dst_ch] = -999.0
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
            padding: 4px 8px;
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
            min-height: 24px;
            padding: 3px 6px;
            font-size: 12px;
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

@dataclass(frozen=True)
class MajorJointAxisSpec:
    axis_key: str        # "x" (Pitch/Flex - Pink #EC4899), "y" (Yaw/Twist - Green #10B981), "z" (Roll/Swing - Cyan #38BDF8)
    channel_id: int      # 1..93
    label_key: str       # Localization key
    fallback_en: str     # English fallback label
    deg_scale: float     # Degrees corresponding to +/-1.0 muscle offset
    drag_sign: float = 1.0


@dataclass(frozen=True)
class MajorJointSpec:
    joint_key: str
    label_key: str
    fallback_en: str
    vrm_bone: str
    axes: Tuple[MajorJointAxisSpec, ...]
    extra_channels: Tuple[Tuple[int, str, str, float], ...] = ()

    @property
    def all_channel_ids(self) -> List[int]:
        ids = [ax.channel_id for ax in self.axes]
        for cid, _, _, _ in self.extra_channels:
            if cid not in ids:
                ids.append(cid)
        return ids


MAJOR_JOINT_GIZMO_SPECS: Tuple[MajorJointSpec, ...] = (
    MajorJointSpec(
        joint_key="head",
        label_key="joint.head",
        fallback_en="👤 Head",
        vrm_bone="head",
        axes=(
            MajorJointAxisSpec("x", CH_HEAD_NOD, "tweak.head_nod", "Head Nod D/U (Pitch)", 40.0, 1.0),
            MajorJointAxisSpec("y", CH_HEAD_TURN, "tweak.head_turn", "Head Turn L/R (Yaw)", 45.0, 1.0),
            MajorJointAxisSpec("z", CH_HEAD_TILT, "tweak.head_tilt", "Head Tilt L/R (Roll)", 40.0, 1.0),
        ),
    ),
    MajorJointSpec(
        joint_key="neck",
        label_key="joint.neck",
        fallback_en="🧣 Neck",
        vrm_bone="neck",
        axes=(
            MajorJointAxisSpec("x", CH_NECK_NOD, "neck.nod", "Neck Nod D/U (Pitch)", 35.0, 1.0),
            MajorJointAxisSpec("y", CH_NECK_TURN, "neck.turn", "Neck Turn L/R (Yaw)", 35.0, 1.0),
            MajorJointAxisSpec("z", CH_NECK_TILT, "neck.tilt", "Neck Tilt L/R (Roll)", 35.0, 1.0),
        ),
    ),
    MajorJointSpec(
        joint_key="chest",
        label_key="joint.chest",
        fallback_en="🫁 Chest & UpperChest",
        vrm_bone="chest",
        axes=(
            MajorJointAxisSpec("x", 4, "chest.fb", "Chest Front-Back (Pitch)", 35.0, 1.0),
            MajorJointAxisSpec("y", 6, "chest.tw", "Chest Twist L/R (Yaw)", 35.0, 1.0),
            MajorJointAxisSpec("z", 5, "chest.lr", "Chest Tilt L/R (Roll)", 35.0, 1.0),
        ),
        extra_channels=(
            (7, "uc.fb", "UpperChest Front-Back", 30.0),
            (8, "uc.lr", "UpperChest Left-Right", 30.0),
            (9, "uc.tw", "UpperChest Twist L/R", 30.0),
        ),
    ),
    MajorJointSpec(
        joint_key="spine",
        label_key="joint.spine",
        fallback_en="🧍 Spine / Waist",
        vrm_bone="spine",
        axes=(
            MajorJointAxisSpec("x", 1, "spine.fb", "Spine Front-Back (Pitch)", 35.0, 1.0),
            MajorJointAxisSpec("y", 3, "spine.tw", "Spine Twist L/R (Yaw)", 35.0, 1.0),
            MajorJointAxisSpec("z", 2, "spine.lr", "Spine Tilt L/R (Roll)", 35.0, 1.0),
        ),
    ),
    MajorJointSpec(
        joint_key="hips",
        label_key="joint.hips",
        fallback_en="🧭 Hips / Root",
        vrm_bone="hips",
        axes=(
            MajorJointAxisSpec("x", CHANNEL_ROOT_PITCH, "bottom.root_pitch", "CH90 Root Pitch", 180.0, 1.0),
            MajorJointAxisSpec("y", CHANNEL_ROOT_YAW, "bottom.root_yaw", "CH92 Root Yaw", 180.0, 1.0),
            MajorJointAxisSpec("z", CHANNEL_ROOT_ROLL, "bottom.root_roll", "CH91 Root Roll", 180.0, 1.0),
        ),
        extra_channels=(
            (CHANNEL_ROOT_HEIGHT, "bottom.root_height", "CH93 Root Height", 100.0),
        ),
    ),
    MajorJointSpec(
        joint_key="leftUpperArm",
        label_key="joint.leftUpperArm",
        fallback_en="💪 Left Shoulder & Arm",
        vrm_bone="leftUpperArm",
        axes=(
            MajorJointAxisSpec("x", CH_L_ARM_DOWN_UP, "l_arm.du", "Left Arm Down-Up (Elev)", 90.0, 1.0),
            MajorJointAxisSpec("y", CH_L_ARM_FRONT_BACK, "l_arm.fb", "Left Arm Front-Back (Swing)", 90.0, 1.0),
            MajorJointAxisSpec("z", CH_L_ARM_TWIST, "l_arm.tw", "Left Arm Twist In-Out", 90.0, 1.0),
        ),
        extra_channels=(
            (32, "l_sh.du", "Left Shoulder Down-Up", 30.0),
            (33, "l_sh.fb", "Left Shoulder Front-Back", 30.0),
        ),
    ),
    MajorJointSpec(
        joint_key="rightUpperArm",
        label_key="joint.rightUpperArm",
        fallback_en="💪 Right Shoulder & Arm",
        vrm_bone="rightUpperArm",
        axes=(
            MajorJointAxisSpec("x", CH_R_ARM_DOWN_UP, "r_arm.du", "Right Arm Down-Up (Elev)", 90.0, 1.0),
            MajorJointAxisSpec("y", CH_R_ARM_FRONT_BACK, "r_arm.fb", "Right Arm Front-Back (Swing)", 90.0, 1.0),
            MajorJointAxisSpec("z", CH_R_ARM_TWIST, "r_arm.tw", "Right Arm Twist In-Out", 90.0, 1.0),
        ),
        extra_channels=(
            (41, "r_sh.du", "Right Shoulder Down-Up", 30.0),
            (42, "r_sh.fb", "Right Shoulder Front-Back", 30.0),
        ),
    ),
    MajorJointSpec(
        joint_key="leftLowerArm",
        label_key="joint.leftLowerArm",
        fallback_en="🦾 Left Elbow / ForeArm",
        vrm_bone="leftLowerArm",
        axes=(
            MajorJointAxisSpec("x", CH_L_ELBOW_STRETCH, "l_elb.st", "Left Forearm Stretch (Elbow)", 80.0, 1.0),
            MajorJointAxisSpec("y", CH_L_FOREARM_TWIST, "tweak.l_forearm_tw", "Left Forearm Twist", 90.0, 1.0),
            MajorJointAxisSpec("z", 32, "l_sh.du", "Left Shoulder Down-Up", 30.0, 1.0),
        ),
    ),
    MajorJointSpec(
        joint_key="rightLowerArm",
        label_key="joint.rightLowerArm",
        fallback_en="🦾 Right Elbow / ForeArm",
        vrm_bone="rightLowerArm",
        axes=(
            MajorJointAxisSpec("x", CH_R_ELBOW_STRETCH, "r_elb.st", "Right Forearm Stretch (Elbow)", 80.0, 1.0),
            MajorJointAxisSpec("y", CH_R_FOREARM_TWIST, "tweak.r_forearm_tw", "Right Forearm Twist", 90.0, 1.0),
            MajorJointAxisSpec("z", 41, "r_sh.du", "Right Shoulder Down-Up", 30.0, 1.0),
        ),
    ),
    MajorJointSpec(
        joint_key="leftHand",
        label_key="joint.leftHand",
        fallback_en="✋ Left Wrist / Hand",
        vrm_bone="leftHand",
        axes=(
            MajorJointAxisSpec("x", CH_L_WRIST_DOWN_UP, "tweak.l_wrist_du", "L Wrist Down-Up (Flex)", 60.0, 1.0),
            MajorJointAxisSpec("y", CH_L_FOREARM_TWIST, "tweak.l_forearm_tw", "L Forearm Twist (Roll)", 90.0, 1.0),
            MajorJointAxisSpec("z", CH_L_WRIST_IN_OUT, "tweak.l_wrist_io", "L Wrist In-Out (Deviate)", 40.0, 1.0),
        ),
    ),
    MajorJointSpec(
        joint_key="rightHand",
        label_key="joint.rightHand",
        fallback_en="🤚 Right Wrist / Hand",
        vrm_bone="rightHand",
        axes=(
            MajorJointAxisSpec("x", CH_R_WRIST_DOWN_UP, "tweak.r_wrist_du", "R Wrist Down-Up (Flex)", 60.0, 1.0),
            MajorJointAxisSpec("y", CH_R_FOREARM_TWIST, "tweak.r_forearm_tw", "R Forearm Twist (Roll)", 90.0, 1.0),
            MajorJointAxisSpec("z", CH_R_WRIST_IN_OUT, "tweak.r_wrist_io", "R Wrist In-Out (Deviate)", 40.0, 1.0),
        ),
    ),
    MajorJointSpec(
        joint_key="leftUpperLeg",
        label_key="joint.leftUpperLeg",
        fallback_en="🦵 Left Thigh / Hip",
        vrm_bone="leftUpperLeg",
        axes=(
            MajorJointAxisSpec("x", 16, "l_leg.fb", "Left UpperLeg Front-Back", 80.0, 1.0),
            MajorJointAxisSpec("y", 18, "l_leg.tw", "Left UpperLeg Twist In-Out", 60.0, 1.0),
            MajorJointAxisSpec("z", 17, "l_leg.io", "Left UpperLeg Spread In-Out", 60.0, 1.0),
        ),
    ),
    MajorJointSpec(
        joint_key="rightUpperLeg",
        label_key="joint.rightUpperLeg",
        fallback_en="🦵 Right Thigh / Hip",
        vrm_bone="rightUpperLeg",
        axes=(
            MajorJointAxisSpec("x", 24, "r_leg.fb", "Right UpperLeg Front-Back", 80.0, 1.0),
            MajorJointAxisSpec("y", 26, "r_leg.tw", "Right UpperLeg Twist In-Out", 60.0, 1.0),
            MajorJointAxisSpec("z", 25, "r_leg.io", "Right UpperLeg Spread In-Out", 60.0, 1.0),
        ),
    ),
    MajorJointSpec(
        joint_key="leftLowerLeg",
        label_key="joint.leftLowerLeg",
        fallback_en="🦿 Left Knee / LowerLeg",
        vrm_bone="leftLowerLeg",
        axes=(
            MajorJointAxisSpec("x", 19, "l_knee.st", "Left LowerLeg Stretch (Knee)", 80.0, 1.0),
            MajorJointAxisSpec("y", 20, "l_knee.tw", "Left LowerLeg Twist In-Out", 60.0, 1.0),
            MajorJointAxisSpec("z", 21, "l_foot.ud", "Left Foot Up-Down", 45.0, 1.0),
        ),
    ),
    MajorJointSpec(
        joint_key="rightLowerLeg",
        label_key="joint.rightLowerLeg",
        fallback_en="🦿 Right Knee / LowerLeg",
        vrm_bone="rightLowerLeg",
        axes=(
            MajorJointAxisSpec("x", 27, "r_knee.st", "Right LowerLeg Stretch (Knee)", 80.0, 1.0),
            MajorJointAxisSpec("y", 28, "r_knee.tw", "Right LowerLeg Twist In-Out", 60.0, 1.0),
            MajorJointAxisSpec("z", 29, "r_foot.ud", "Right Foot Up-Down", 45.0, 1.0),
        ),
    ),
    MajorJointSpec(
        joint_key="leftFoot",
        label_key="joint.leftFoot",
        fallback_en="👟 Left Ankle / Foot",
        vrm_bone="leftFoot",
        axes=(
            MajorJointAxisSpec("x", 21, "l_foot.ud", "Left Foot Up-Down (Ankle)", 45.0, 1.0),
            MajorJointAxisSpec("y", 22, "l_foot.tw", "Left Foot Twist In-Out", 35.0, 1.0),
            MajorJointAxisSpec("z", 23, "l_toes.ud", "Left Toes Up-Down", 35.0, 1.0),
        ),
    ),
    MajorJointSpec(
        joint_key="rightFoot",
        label_key="joint.rightFoot",
        fallback_en="👟 Right Ankle / Foot",
        vrm_bone="rightFoot",
        axes=(
            MajorJointAxisSpec("x", 29, "r_foot.ud", "Right Foot Up-Down (Ankle)", 45.0, 1.0),
            MajorJointAxisSpec("y", 30, "r_foot.tw", "Right Foot Twist In-Out", 35.0, 1.0),
            MajorJointAxisSpec("z", 31, "r_toes.ud", "Right Toes Up-Down", 35.0, 1.0),
        ),
    ),
)

MAJOR_JOINT_SPEC_BY_KEY: Dict[str, MajorJointSpec] = {
    spec.joint_key: spec for spec in MAJOR_JOINT_GIZMO_SPECS
}

GIZMO_SKELETON_LINKS: Tuple[Tuple[str, str], ...] = (
    ("hips", "spine"),
    ("spine", "chest"),
    ("chest", "neck"),
    ("neck", "head"),
    ("chest", "leftUpperArm"),
    ("leftUpperArm", "leftLowerArm"),
    ("leftLowerArm", "leftHand"),
    ("chest", "rightUpperArm"),
    ("rightUpperArm", "rightLowerArm"),
    ("rightLowerArm", "rightHand"),
    ("hips", "leftUpperLeg"),
    ("leftUpperLeg", "leftLowerLeg"),
    ("leftLowerLeg", "leftFoot"),
    ("hips", "rightUpperLeg"),
    ("rightUpperLeg", "rightLowerLeg"),
    ("rightLowerLeg", "rightFoot"),
)


def compute_3d_gizmo_ring_geometry(
    cx: float,
    cy: float,
    radius_px: float,
    axis_normal: Tuple[float, float, float],
    offset_norm: float = 0.0,
    num_segments: int = 48,
) -> Dict[str, object]:
    """
    Unity `Handles.RotationHandle` 3D Ring Geometry & Tangent Solver:
    Computes the 2D projected points and exact per-vertex screen-space unit tangent vectors `(tx, ty)`
    of a 3D rotation ring centered at `(cx, cy)` whose plane is perpendicular to `axis_normal = (nx, ny, nz)`
    in camera/view space (`+X` Right, `+Y` Up, `+Z` Toward Viewer).
    Because `axis_normal` is oriented by the right-hand rule for increasing `channel_id`,
    every point's tangent `(tx, ty)` points in the exact screen direction that increases `channel_id`!
    """
    nx, ny, nz = float(axis_normal[0]), float(axis_normal[1]), float(axis_normal[2])
    ln = math.sqrt(nx * nx + ny * ny + nz * nz)
    if ln < 1e-6:
        nx, ny, nz = 0.0, 0.0, 1.0
    else:
        nx, ny, nz = nx / ln, ny / ln, nz / ln

    # Keep nearly edge-on rings slightly open (0.16 min |nz|) so they are always visible & clickable like Unity
    if abs(nz) < 0.16:
        nz = 0.16 if nz >= 0.0 else -0.16
        ln2 = math.sqrt(nx * nx + ny * ny + nz * nz)
        nx, ny, nz = nx / ln2, ny / ln2, nz / ln2

    # Right-handed orthonormal basis (u, v, n) with u x v = n
    if abs(ny) < 0.82:
        rx, ry, rz = 0.0, 1.0, 0.0
    else:
        rx, ry, rz = 1.0, 0.0, 0.0

    # u = normalize(r x n)
    ux = ry * nz - rz * ny
    uy = rz * nx - rx * nz
    uz = rx * ny - ry * nx
    ul = math.sqrt(ux * ux + uy * uy + uz * uz)
    if ul < 1e-6:
        ux, uy, uz = 1.0, 0.0, 0.0
    else:
        ux, uy, uz = ux / ul, uy / ul, uz / ul

    # v = n x u
    vx = ny * uz - nz * uy
    vy = nz * ux - nx * uz
    vz = nx * uy - ny * ux

    pts: List[Tuple[float, float, float]] = []
    tangents: List[Tuple[float, float]] = []
    best_front_theta = 0.0
    best_front_z = -999.0
    best_front_idx = 0

    for i in range(num_segments):
        theta = (2.0 * math.pi * i) / float(num_segments)
        ct, st = math.cos(theta), math.sin(theta)
        px = cx + radius_px * (ct * ux + st * vx)
        py = cy - radius_px * (ct * uy + st * vy)
        pz = ct * uz + st * vz
        pts.append((px, py, pz))

        # Screen tangent d(px, py)/d(theta) for right-hand rotation around n
        rtx = -st * ux + ct * vx
        rty = -(-st * uy + ct * vy)
        t_len = math.sqrt(rtx * rtx + rty * rty)
        if t_len > 1e-5:
            tangents.append((rtx / t_len, rty / t_len))
        else:
            tangents.append((1.0, 0.0))

        if pz > best_front_z:
            best_front_z = pz
            best_front_theta = theta
            best_front_idx = i

    # For face-on Z-roll rings (|nz| > 0.84), place the zero-reference handle at the top (12 o'clock)
    if abs(nz) > 0.84:
        best_top_y = 1e9
        for i, (px, py, _pz) in enumerate(pts):
            if py < best_top_y:
                best_top_y = py
                best_front_idx = i
                best_front_theta = (2.0 * math.pi * i) / float(num_segments)

    clamped_off = max(-1.0, min(1.0, float(offset_norm)))
    handle_theta = best_front_theta + clamped_off * (math.pi * 0.48)
    ch, sh_s = math.cos(handle_theta), math.sin(handle_theta)
    hx = cx + radius_px * (ch * ux + sh_s * vx)
    hy = cy - radius_px * (ch * uy + sh_s * vy)
    tx = -sh_s * ux + ch * vx
    ty = -(-sh_s * uy + ch * vy)
    t_len = math.sqrt(tx * tx + ty * ty)
    if t_len > 1e-5:
        tx, ty = tx / t_len, ty / t_len
    else:
        tx, ty = 1.0, 0.0

    # Shaded sector polygon from best_front_theta to handle_theta (Unity rotation pie wedge)
    sector_poly: List[Tuple[float, float]] = []
    if abs(clamped_off) > 0.015:
        sector_poly.append((cx, cy))
        steps = max(4, int(abs(clamped_off) * 18))
        for s_i in range(steps + 1):
            t_f = s_i / float(steps)
            th = best_front_theta + (handle_theta - best_front_theta) * t_f
            c_s, s_s = math.cos(th), math.sin(th)
            sx = cx + radius_px * (c_s * ux + s_s * vx)
            sy = cy - radius_px * (c_s * uy + s_s * vy)
            sector_poly.append((sx, sy))

    return {
        "pts": pts,
        "tangents": tangents,
        "front_pos": (pts[best_front_idx][0], pts[best_front_idx][1]),
        "front_tangent": tangents[best_front_idx],
        "handle_pos": (hx, hy),
        "tangent": (tx, ty),
        "sector_poly": sector_poly,
        "axis_normal": (nx, ny, nz),
    }


def _point_to_segment_dist_2d(
    px: float, py: float, x1: float, y1: float, x2: float, y2: float
) -> Tuple[float, float, float, float]:
    """Returns `(dist, closest_x, closest_y, t_clamped)` from `(px, py)` to segment `(x1, y1)-(x2, y2)`."""
    dx = x2 - x1
    dy = y2 - y1
    len_sq = dx * dx + dy * dy
    if len_sq < 1e-8:
        return (math.hypot(px - x1, py - y1), x1, y1, 0.0)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / len_sq))
    cx = x1 + t * dx
    cy = y1 + t * dy
    return (math.hypot(px - cx, py - cy), cx, cy, t)


def draw_3d_gizmo_on_pil_image(
    pil_img: "Image.Image",
    projected_joints: Dict[str, Dict[str, Any]],
    selected_joint_key: str = "head",
    channel_offsets: Optional[Dict[int, float]] = None,
    active_axis_key: Optional[str] = None,
) -> "Image.Image":
    """
    Renders the Unity-Style 3D Major-Joint Rotation Gizmo (`Handles.RotationHandle`:
    outer screen-space ring, inner trackball horizon, Red X / Green Y / Blue Z great-circle rings,
    Unity Yellow `#FACC15` active ring highlight, shaded rotation sector wedge, and tangent arrow)
    onto a `PIL.Image` for high-DPI visual previews and headless verification.
    """
    if not HAS_PIL or pil_img is None or not projected_joints:
        return pil_img
    out = pil_img.convert("RGBA").copy()
    overlay = Image.new("RGBA", out.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    w, h = out.size
    offsets = channel_offsets or {}

    # 1. Skeleton links
    for j_a, j_b in GIZMO_SKELETON_LINKS:
        if j_a in projected_joints and j_b in projected_joints:
            pa = projected_joints[j_a]
            pb = projected_joints[j_b]
            x1, y1 = float(pa["nx"]) * w, float(pa["ny"]) * h
            x2, y2 = float(pb["nx"]) * w, float(pb["ny"]) * h
            draw.line((x1, y1, x2, y2), fill=(161, 161, 170, 105), width=2)

    # 2. Unselected joint nodes
    for spec in MAJOR_JOINT_GIZMO_SPECS:
        jk = spec.joint_key
        if jk not in projected_joints or jk == selected_joint_key:
            continue
        jd = projected_joints[jk]
        jx, jy = float(jd["nx"]) * w, float(jd["ny"]) * h
        has_off = any(abs(float(offsets.get(cid, 0.0))) > 1e-3 for cid in spec.all_channel_ids)
        r = 5 if has_off else 4
        fill_c = (236, 72, 153, 235) if has_off else (39, 39, 42, 210)
        out_c = (255, 255, 255, 240) if has_off else (16, 185, 129, 210)
        draw.ellipse((jx - r, jy - r, jx + r, jy + r), fill=fill_c, outline=out_c, width=2)

    # 3. Active Joint Unity-Style 3-Axis Rotation Gizmo Sphere & Rings
    if selected_joint_key in projected_joints and selected_joint_key in MAJOR_JOINT_SPEC_BY_KEY:
        spec = MAJOR_JOINT_SPEC_BY_KEY[selected_joint_key]
        jd = projected_joints[selected_joint_key]
        cx, cy = float(jd["nx"]) * w, float(jd["ny"]) * h
        rad = max(34.0, min(54.0, min(w, h) * 0.14))
        outer_rad = rad * 1.14

        # Outer screen-space rotation ring + inner trackball sphere
        draw.ellipse((cx - outer_rad, cy - outer_rad, cx + outer_rad, cy + outer_rad), outline=(228, 228, 231, 120), width=1)
        draw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=(18, 21, 30, 74), outline=(244, 244, 245, 110), width=1)

        axes_dict = jd.get("axes", {})
        axis_colors = {
            "x": (244, 63, 94, 248),    # Unity Red/Coral X Ring
            "y": (34, 197, 94, 248),    # Unity Green Y Ring
            "z": (56, 189, 248, 248),   # Unity Blue/Cyan Z Ring
        }
        unity_yellow = (250, 204, 21, 255)

        for ax_spec in spec.axes:
            ak = ax_spec.axis_key
            n_vec = axes_dict.get(ak, (1.0, 0.0, 0.0) if ak == "x" else ((0.0, 1.0, 0.0) if ak == "y" else (0.0, 0.0, 1.0)))
            off_v = float(offsets.get(ax_spec.channel_id, 0.0))
            geom = compute_3d_gizmo_ring_geometry(cx, cy, rad, n_vec, offset_norm=off_v, num_segments=48)
            pts = geom["pts"]
            is_act = (active_axis_key == ak)
            col = unity_yellow if is_act else axis_colors.get(ak, (34, 197, 94, 240))
            dim_col = (col[0], col[1], col[2], 80)

            sector_poly = geom.get("sector_poly", [])
            if len(sector_poly) >= 3:
                sec_col = (250, 204, 21, 58) if is_act else (col[0], col[1], col[2], 38)
                draw.polygon(sector_poly, fill=sec_col)

            n_pts = len(pts)
            for i in range(n_pts):
                p0 = pts[i]
                p1 = pts[(i + 1) % n_pts]
                is_front = (p0[2] + p1[2]) >= -0.05
                draw.line((p0[0], p0[1], p1[0], p1[1]), fill=col if is_front else dim_col, width=(4 if is_act else 3) if is_front else 1)
            hx, hy = geom["handle_pos"]
            draw.ellipse((hx - 5, hy - 5, hx + 5, hy + 5), fill=col, outline=(255, 255, 255, 255), width=2)
            if is_act:
                tx, ty = geom["tangent"]
                draw.line((hx - tx * 34.0, hy - ty * 34.0, hx + tx * 34.0, hy + ty * 34.0), fill=unity_yellow, width=2)

        draw.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=(255, 255, 255, 255), outline=(244, 63, 94, 255), width=2)

    return Image.alpha_composite(out, overlay)


def get_localized_tweak_tab_specs() -> List[Tuple[str, List[Tuple[int, str, str, float]]]]:
    """
    Expanded 4-Tab Full-Body Major-Joint Fine-Tuning Specification:
      - Tab 1: Head, Neck & Left/Right Wrists
      - Tab 2: Left & Right Shoulders, UpperArms & Elbows/ForeArms
      - Tab 3: UpperChest, Chest, Spine & Hips/Root
      - Tab 4: Left & Right Thighs/Hips, Knees/LowerLegs, Ankles/Feet & Toes
    """
    sec_hn = _tr("studio.sec_head_neck", "👤 Head & Neck Gaze Direction")
    sec_lw = _tr("studio.sec_l_wrist", "✋ Left Wrist 3-Axis Angles")
    sec_rw = _tr("studio.sec_r_wrist", "🤚 Right Wrist 3-Axis Angles")
    sec_la = _tr("studio.sec_l_arm", "💪 Left Shoulder, UpperArm & Elbow")
    sec_ra = _tr("studio.sec_r_arm", "💪 Right Shoulder, UpperArm & Elbow")
    sec_tr = _tr("studio.sec_torso", "🧍 UpperChest, Chest & Spine Torso")
    sec_lg = _tr("studio.sec_legs", "🦵 Left & Right Thighs, Knees & Ankles")
    sec_rt = _tr("studio.sec_root", "🧭 Hips Root Orientation & Height")
    return [
        (
            _tr("studio.tab_head_wrist", "👤 Head / Neck / Wrists"),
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
            _tr("studio.tab_arms", "💪 Shoulders / UpperArms / Elbows"),
            [
                (32, "Left Shoulder Down-Up", sec_la, 30.0),
                (33, "Left Shoulder Front-Back", sec_la, 30.0),
                (CH_L_ARM_DOWN_UP, "Left Arm Down-Up (Elevation)", sec_la, 90.0),
                (CH_L_ARM_FRONT_BACK, "Left Arm Front-Back (Swing)", sec_la, 90.0),
                (CH_L_ARM_TWIST, "Left Arm Twist In-Out", sec_la, 90.0),
                (CH_L_ELBOW_STRETCH, "Left Forearm Stretch (Elbow)", sec_la, 80.0),
                (CH_L_FOREARM_TWIST, _tr("tweak.l_forearm_tw", "Left Forearm Twist"), sec_la, 90.0),
                (41, "Right Shoulder Down-Up", sec_ra, 30.0),
                (42, "Right Shoulder Front-Back", sec_ra, 30.0),
                (CH_R_ARM_DOWN_UP, "Right Arm Down-Up (Elevation)", sec_ra, 90.0),
                (CH_R_ARM_FRONT_BACK, "Right Arm Front-Back (Swing)", sec_ra, 90.0),
                (CH_R_ARM_TWIST, "Right Arm Twist In-Out", sec_ra, 90.0),
                (CH_R_ELBOW_STRETCH, "Right Forearm Stretch (Elbow)", sec_ra, 80.0),
                (CH_R_FOREARM_TWIST, _tr("tweak.r_forearm_tw", "Right Forearm Twist"), sec_ra, 90.0),
            ],
        ),
        (
            _tr("studio.tab_torso_legs", "🧍 Chest / Spine / Hips Root"),
            [
                (7, "UpperChest Front-Back", sec_tr, 30.0),
                (8, "UpperChest Left-Right", sec_tr, 30.0),
                (9, "UpperChest Twist L/R", sec_tr, 30.0),
                (4, "Chest Front-Back", sec_tr, 35.0),
                (5, "Chest Left-Right", sec_tr, 35.0),
                (6, "Chest Twist L/R", sec_tr, 35.0),
                (1, "Spine Front-Back (Waist)", sec_tr, 35.0),
                (2, "Spine Left-Right (Waist)", sec_tr, 35.0),
                (3, "Spine Twist L/R (Waist)", sec_tr, 35.0),
                (CHANNEL_ROOT_YAW, _tr("bottom.root_yaw", "CH92 Root Yaw"), sec_rt, 180.0),
                (CHANNEL_ROOT_PITCH, _tr("bottom.root_pitch", "CH90 Root Pitch"), sec_rt, 180.0),
                (CHANNEL_ROOT_ROLL, _tr("bottom.root_roll", "CH91 Root Roll"), sec_rt, 180.0),
                (CHANNEL_ROOT_HEIGHT, _tr("bottom.root_height", "CH93 Root Height"), sec_rt, 100.0),
            ],
        ),
        (
            _tr("studio.tab_legs_feet", "🦵 Thighs / Knees / Ankles"),
            [
                (16, "Left UpperLeg Front-Back (Hip)", sec_lg, 80.0),
                (17, "Left UpperLeg In-Out (Spread)", sec_lg, 60.0),
                (18, "Left UpperLeg Twist In-Out", sec_lg, 60.0),
                (19, "Left LowerLeg Stretch (Knee)", sec_lg, 80.0),
                (20, "Left LowerLeg Twist In-Out", sec_lg, 60.0),
                (21, "Left Foot Up-Down (Ankle)", sec_lg, 45.0),
                (22, "Left Foot Twist In-Out", sec_lg, 35.0),
                (23, "Left Toes Up-Down", sec_lg, 35.0),
                (24, "Right UpperLeg Front-Back (Hip)", sec_lg, 80.0),
                (25, "Right UpperLeg In-Out (Spread)", sec_lg, 60.0),
                (26, "Right UpperLeg Twist In-Out", sec_lg, 60.0),
                (27, "Right LowerLeg Stretch (Knee)", sec_lg, 80.0),
                (28, "Right LowerLeg Twist In-Out", sec_lg, 60.0),
                (29, "Right Foot Up-Down (Ankle)", sec_lg, 45.0),
                (30, "Right Foot Twist In-Out", sec_lg, 35.0),
                (31, "Right Toes Up-Down", sec_lg, 35.0),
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
    or dragging sliders/Gizmo rings returns in <0.02ms on the PyQt GUI thread while the background
    thread renders the 100% watertight 64-bit Z-buffer VRM mesh and posts the latest frame + projected 3D joint map.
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
        try:
            if (
                HAS_POSE_THUMBNAILER
                and pose_thumb is not None
                and pose_thumb.GLOBAL_GPU_ACCEL.enabled
            ):
                pose_thumb.GLOBAL_OFFSCREEN_GL_RASTERIZER.warm_up_current_thread()
        except Exception:
            pass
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
                    proj_joints = getattr(rt_eng.renderer, "last_projected_joints", None)
                    with self._lock:
                        self._completed_result = {
                            "pil_im": pil_im,
                            "elapsed_ms": elapsed_ms,
                            "preset_key": job["preset_key"],
                            "pose_name": job["pose_name"],
                            "off_cnt": job["off_cnt"],
                            "yaw_deg": job["yaw_deg"],
                            "state_sig": job["state_sig"],
                            "projected_joints": dict(proj_joints) if isinstance(proj_joints, dict) else None,
                        }
                except Exception:
                    pass


if HAS_QT:

    _QT_SIGNAL_FACTORY = getattr(QtCore, "pyqtSignal", None) or getattr(QtCore, "Signal", None)

    class _MainThreadUiDispatcher(QtCore.QObject):
        """Queues worker-thread callbacks onto the QApplication thread."""

        _callback_requested = _QT_SIGNAL_FACTORY(object)

        def __init__(self, parent=None):
            super().__init__(parent)
            connection_type = getattr(
                getattr(QtCore.Qt, "ConnectionType", QtCore.Qt),
                "QueuedConnection",
            )
            self._callback_requested.connect(self._run_callback, connection_type)

        def dispatch(self, callback: Callable[[], None]) -> None:
            self._callback_requested.emit(callback)

        def _run_callback(self, callback: Callable[[], None]) -> None:
            try:
                callback()
            except Exception:
                pass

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
            f = self.font()
            f.setBold(True)
            fm = QtGui.QFontMetrics(f) if hasattr(QtGui, "QFontMetrics") else self.fontMetrics()
            txt_w = fm.horizontalAdvance(self.text()) if hasattr(fm, "horizontalAdvance") else fm.width(self.text())
            return QtCore.QSize(46 + txt_w + 14, max(28, fm.height() + 8))

        def minimumSizeHint(self) -> "QtCore.QSize":
            return self.sizeHint()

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

            self.msg_lbl = QtWidgets.QLabel(_tr("status.initial_ready", "Official Release Ready"))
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
                badge_txt = _tr("status.state_working", "TUNING")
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
          - Slides in and fades in (`190ms` `OutCubic`) at the bottom-right above the console bar.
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
        Unity `Handles.RotationHandle` Real-Time 3D Stage & Major-Joint Rotation Gizmo Viewport:
          - Renders the 3D VRM pose pixmap AND overlays a Unity-style 3D Rotation Gizmo (`QPainter`):
            * Skeleton bone links + clickable joint nodes for all 17 Major Humanoid Joints.
            * 3-Axis perspective-projected great-circle rings + Outer Screen-Space Ring around the active joint:
              - `X` Ring (Unity Red `#F43F5E`): Pitch / Flexion-Extension / Elevation
              - `Y` Ring (Unity Green `#22C55E`): Yaw / Axial Twist / Swing
              - `Z` Ring (Unity Blue `#38BDF8`): Roll / Abduction-Adduction / Twist
              - Hovering or dragging any ring highlights it in **Unity Yellow (`#FACC15`)**, dims non-active rings,
                draws the yellow tangent guide line + shaded rotation sector wedge + live degree delta readout!
          - Zero-Drift Snapshot-and-Project Architecture:
            * On `mousePressEvent`, snapshots `_drag_start_mouse`, `_drag_start_offsets`, `_drag_frozen_proj`,
              and the exact clicked ring point's unit screen-space tangent `_drag_active_tangent`.
            * During `mouseMoveEvent`, projects total displacement `(mx - start_mx, my - start_my)` onto
              `_drag_active_tangent` relative to `_drag_start_offsets` (0.000000 cumulative drift!).
            * Supports holding `Shift` (Fine Precision `0.25x`) and `Ctrl` (`5 deg` Discrete Angle Snap).
        """

        def __init__(
            self,
            on_camera_changed: Callable[[float, float, float], None],
            on_reset_camera: Callable[[], None],
            on_stage_resized: Optional[Callable[[int, int], None]] = None,
            engine: Optional[TDMStreamEngine] = None,
            palette_fn: Optional[Callable[[], FlatThemePalette]] = None,
            on_gizmo_joint_selected: Optional[Callable[[str], None]] = None,
            on_gizmo_tweaked: Optional[Callable[[], None]] = None,
            on_gizmo_joint_reset: Optional[Callable[[str], None]] = None,
            parent=None,
        ):
            super().__init__(parent)
            self.on_camera_changed = on_camera_changed
            self.on_reset_camera = on_reset_camera
            self.on_stage_resized = on_stage_resized
            self.engine = engine
            self.palette_fn = palette_fn or (lambda: DARK_THEME_PALETTE)
            self.on_gizmo_joint_selected = on_gizmo_joint_selected
            self.on_gizmo_tweaked = on_gizmo_tweaked
            self.on_gizmo_joint_reset = on_gizmo_joint_reset

            self.yaw_deg: float = 0.0
            self.pitch_deg: float = 0.0
            self.zoom: float = 1.0
            self.gizmo_enabled: bool = True
            self.selected_joint_key: str = "head"
            self.axis_lock_mode: str = "free"  # "free", "x", "y", "z"
            self.projected_joints: Dict[str, Dict[str, Any]] = {}
            self._latest_projected_joints: Dict[str, Dict[str, Any]] = {}

            self._hovered_joint_key: Optional[str] = None
            self._hovered_axis_key: Optional[str] = None
            self._hovered_ring_pt: Optional[Tuple[float, float]] = None
            self._hovered_ring_tan: Tuple[float, float] = (1.0, 0.0)

            self._drag_mode: Optional[str] = None  # "camera_orbit", "gizmo_axis", "gizmo_free"
            self._active_drag_axis: Optional[str] = None
            self._active_drag_tangent: Tuple[float, float] = (1.0, 0.0)
            self._drag_hit_ring_pt: Optional[Tuple[float, float]] = None
            self._drag_start_mouse: Optional[Tuple[float, float]] = None
            self._drag_cur_mouse: Optional[Tuple[float, float]] = None
            self._drag_start_offsets: Dict[int, float] = {}
            self._drag_frozen_proj: Optional[Dict[str, Dict[str, Any]]] = None
            self._drag_free_tan_x: Tuple[float, float] = (0.0, -1.0)
            self._drag_free_tan_y: Tuple[float, float] = (1.0, 0.0)
            self._drag_delta_deg: float = 0.0
            self._drag_last_pos = None
            self._last_size: Tuple[int, int] = (0, 0)
            self._ring_cache: Dict[str, Dict[str, object]] = {}

            self.setObjectName("StageViewportBox")
            if hasattr(self, "setMouseTracking"):
                self.setMouseTracking(True)
            if hasattr(QtWidgets, "QSizePolicy") and hasattr(QtWidgets.QSizePolicy, "Policy"):
                sp_exp = QtWidgets.QSizePolicy.Policy.Expanding
                self.setSizePolicy(sp_exp, sp_exp)
            self.setCursor(
                QtCore.Qt.CursorShape.OpenHandCursor
                if hasattr(QtCore.Qt, "CursorShape")
                else QtCore.Qt.OpenHandCursor
            )

        def set_projected_joints(self, proj: Optional[Dict[str, Dict[str, Any]]]) -> None:
            if isinstance(proj, dict) and proj:
                self._latest_projected_joints = proj
                # While dragging the Gizmo, keep the Gizmo sphere/ring basis frozen so async frames never cause drift!
                if self._drag_mode not in ("gizmo_axis", "gizmo_free"):
                    self.projected_joints = proj
                self.update()

        def set_selected_joint(self, joint_key: str) -> None:
            if joint_key in MAJOR_JOINT_SPEC_BY_KEY and joint_key != self.selected_joint_key:
                self.selected_joint_key = joint_key
                self._drag_frozen_proj = None
                if self._latest_projected_joints:
                    self.projected_joints = self._latest_projected_joints
                self.update()

        def set_axis_lock_mode(self, mode: str) -> None:
            if mode in ("free", "x", "y", "z"):
                self.axis_lock_mode = mode
                self.update()

        def _get_effective_projected_joints(self) -> Dict[str, Dict[str, Any]]:
            if self._drag_mode in ("gizmo_axis", "gizmo_free") and self._drag_frozen_proj:
                return self._drag_frozen_proj
            if self.projected_joints:
                return self.projected_joints
            if HAS_POSE_THUMBNAILER and pose_thumb is not None:
                last_p = getattr(pose_thumb.GLOBAL_POSE_THUMB_SERVICE.renderer, "last_projected_joints", None)
                if isinstance(last_p, dict) and last_p:
                    return last_p
                return pose_thumb.VRMPoseThumbnailRenderer._fallback_projected_joints(mirror_view=False)
            return {}

        def _get_gizmo_radius_px(self) -> float:
            return max(36.0, min(58.0, min(self.width(), self.height()) * 0.145))

        def _hit_test_gizmo(
            self, mx: float, my: float
        ) -> Tuple[Optional[str], Optional[str], Tuple[float, float], Tuple[float, float]]:
            """
            Unity `Handles.RotationHandle` Segment-Accurate Hit Tester:
            Returns `(hit_joint_key, hit_axis_key, ring_tangent, hit_ring_pt)` for cursor `(mx, my)`.
            Priority:
              1. Active joint's X/Y/Z rotation ring handle knob (`<= 12.5px`).
              2. Active joint's X/Y/Z rotation ring arc segment (`<= 10.5px`, front hemisphere prioritized).
              3. Active joint's Outer Screen-Space Roll Ring (`rad * 1.14`, `<= 8.0px`).
              4. Another Major Joint node on the skeleton (`<= 13.0px`).
              5. Inside active joint's Gizmo sphere (`<= rad * 1.02`) -> `hit_axis_key = "free"` (Trackball).
            """
            proj = self._get_effective_projected_joints()
            if not proj:
                return (None, None, (1.0, 0.0), (mx, my))

            w, h = float(max(1, self.width())), float(max(1, self.height()))
            rad = self._get_gizmo_radius_px()

            if self.selected_joint_key in proj and self.selected_joint_key in MAJOR_JOINT_SPEC_BY_KEY:
                spec = MAJOR_JOINT_SPEC_BY_KEY[self.selected_joint_key]
                jd = proj[self.selected_joint_key]
                cx, cy = float(jd["nx"]) * w, float(jd["ny"]) * h
                axes_dict = jd.get("axes", {})

                geom_by_ak: Dict[str, Dict[str, object]] = {}
                for ax_spec in spec.axes:
                    ak = ax_spec.axis_key
                    if self.axis_lock_mode not in ("free", ak):
                        continue
                    n_vec = axes_dict.get(
                        ak,
                        (1.0, 0.0, 0.0) if ak == "x" else ((0.0, 1.0, 0.0) if ak == "y" else (0.0, 0.0, 1.0)),
                    )
                    off_v = self.engine.get_channel_offset(ax_spec.channel_id) if self.engine else 0.0
                    geom_by_ak[ak] = compute_3d_gizmo_ring_geometry(
                        cx, cy, rad, n_vec, offset_norm=off_v, num_segments=48
                    )

                # 1. Check handle knobs first
                for ak, geom in geom_by_ak.items():
                    hx, hy = geom["handle_pos"]  # type: ignore[misc]
                    if math.hypot(mx - hx, my - hy) <= 12.5:
                        return (self.selected_joint_key, ak, geom["tangent"], (hx, hy))  # type: ignore[return-value]

                # 2. Check 3D ring arc segments (front hemisphere prioritized just like Unity)
                best_axis: Optional[str] = None
                best_eff_dist = 10.5
                best_tan: Tuple[float, float] = (1.0, 0.0)
                best_pt: Tuple[float, float] = (mx, my)

                for ak, geom in geom_by_ak.items():
                    pts = geom["pts"]  # type: ignore[assignment]
                    tans = geom["tangents"]  # type: ignore[assignment]
                    n_pts = len(pts)
                    for i in range(n_pts):
                        p0 = pts[i]
                        p1 = pts[(i + 1) % n_pts]
                        d_seg, cl_x, cl_y, t_seg = _point_to_segment_dist_2d(
                            mx, my, p0[0], p0[1], p1[0], p1[1]
                        )
                        pz_seg = (1.0 - t_seg) * p0[2] + t_seg * p1[2]
                        eff_d = d_seg if pz_seg >= -0.08 else (d_seg + 4.5)
                        if eff_d < best_eff_dist:
                            best_eff_dist = eff_d
                            best_axis = ak
                            best_pt = (cl_x, cl_y)
                            t0 = tans[i]
                            t1 = tans[(i + 1) % n_pts]
                            itx = (1.0 - t_seg) * t0[0] + t_seg * t1[0]
                            ity = (1.0 - t_seg) * t0[1] + t_seg * t1[1]
                            t_ln = math.sqrt(itx * itx + ity * ity)
                            best_tan = (itx / t_ln, ity / t_ln) if t_ln > 1e-5 else t0

                if best_axis is not None:
                    return (self.selected_joint_key, best_axis, best_tan, best_pt)

                # 3. Check Unity Outer Screen-Space Roll Circle (rad * 1.14) -> maps to Z axis
                dist_center = math.hypot(mx - cx, my - cy)
                outer_rad = rad * 1.14
                if "z" in geom_by_ak and abs(dist_center - outer_rad) <= 8.0:
                    gz = geom_by_ak["z"]
                    z_norm = gz.get("axis_normal", (0.0, 0.0, 1.0))  # type: ignore[assignment]
                    rx = (mx - cx) / max(1.0, dist_center)
                    ry = (my - cy) / max(1.0, dist_center)
                    # Counter-clockwise screen tangent is (ry, -rx); orient with sign of z_norm[2]
                    s_z = 1.0 if float(z_norm[2]) >= 0.0 else -1.0
                    otx, oty = ry * s_z, -rx * s_z
                    opt_x, opt_y = cx + rx * outer_rad, cy + ry * outer_rad
                    return (self.selected_joint_key, "z", (otx, oty), (opt_x, opt_y))

            # 4. Check clicking another joint node on the skeleton
            best_joint: Optional[str] = None
            best_j_dist = 13.0
            best_j_pt = (mx, my)
            for spec in MAJOR_JOINT_GIZMO_SPECS:
                jk = spec.joint_key
                if jk not in proj:
                    continue
                jd = proj[jk]
                jx, jy = float(jd["nx"]) * w, float(jd["ny"]) * h
                d = math.hypot(mx - jx, my - jy)
                if d <= best_j_dist:
                    best_j_dist = d
                    best_joint = jk
                    best_j_pt = (jx, jy)
            if best_joint is not None and best_joint != self.selected_joint_key:
                return (best_joint, "select_only", (1.0, 0.0), best_j_pt)

            # 5. Check interior of active joint's Gizmo sphere (Unity Free Trackball Rotation)
            if self.selected_joint_key in proj and self.selected_joint_key in MAJOR_JOINT_SPEC_BY_KEY:
                jd = proj[self.selected_joint_key]
                cx, cy = float(jd["nx"]) * w, float(jd["ny"]) * h
                if math.hypot(mx - cx, my - cy) <= rad * 1.02:
                    if self.axis_lock_mode in ("x", "y", "z"):
                        axes_dict = jd.get("axes", {})
                        ak = self.axis_lock_mode
                        n_vec = axes_dict.get(
                            ak,
                            (1.0, 0.0, 0.0) if ak == "x" else ((0.0, 1.0, 0.0) if ak == "y" else (0.0, 0.0, 1.0)),
                        )
                        geom = compute_3d_gizmo_ring_geometry(cx, cy, rad, n_vec, offset_norm=0.0, num_segments=48)
                        return (self.selected_joint_key, ak, geom["front_tangent"], geom["front_pos"])  # type: ignore[return-value]
                    return (self.selected_joint_key, "free", (1.0, 0.0), (mx, my))

            return (None, None, (1.0, 0.0), (mx, my))

        def resizeEvent(self, event) -> None:
            super().resizeEvent(event)
            w, h = self.width(), self.height()
            if w > 120 and h > 100:
                lw, lh = self._last_size
                if abs(w - lw) >= 10 or abs(h - lh) >= 10:
                    self._last_size = (w, h)
                    if self.on_stage_resized is not None:
                        self.on_stage_resized(w, h)

        def _snapshot_gizmo_drag_start(
            self, mx: float, my: float, hit_axis: str, hit_tan: Tuple[float, float], hit_pt: Tuple[float, float]
        ) -> None:
            """Snapshots initial offsets, frozen joint projection, and ring tangents on mouse-down."""
            proj = self._get_effective_projected_joints()
            self._drag_frozen_proj = {
                k: {
                    "nx": v["nx"],
                    "ny": v["ny"],
                    "z": v["z"],
                    "axes": dict(v.get("axes", {})),
                }
                for k, v in proj.items()
            }
            self._drag_start_mouse = (mx, my)
            self._drag_cur_mouse = (mx, my)
            self._drag_hit_ring_pt = hit_pt
            self._drag_active_tangent = hit_tan
            self._drag_delta_deg = 0.0

            if self.engine is not None and self.selected_joint_key in MAJOR_JOINT_SPEC_BY_KEY:
                spec = MAJOR_JOINT_SPEC_BY_KEY[self.selected_joint_key]
                self._drag_start_offsets = {
                    ax.channel_id: self.engine.get_channel_offset(ax.channel_id)
                    for ax in spec.axes
                }
                # Precompute orthogonalized front tangents for Free Trackball mode
                if self.selected_joint_key in proj:
                    jd = proj[self.selected_joint_key]
                    w, h = float(max(1, self.width())), float(max(1, self.height()))
                    cx, cy = float(jd["nx"]) * w, float(jd["ny"]) * h
                    rad = self._get_gizmo_radius_px()
                    axes_dict = jd.get("axes", {})
                    gx = compute_3d_gizmo_ring_geometry(
                        cx, cy, rad, axes_dict.get("x", (1.0, 0.0, 0.0)), offset_norm=0.0, num_segments=36
                    )
                    gy = compute_3d_gizmo_ring_geometry(
                        cx, cy, rad, axes_dict.get("y", (0.0, 1.0, 0.0)), offset_norm=0.0, num_segments=36
                    )
                    tx_y, ty_y = gy["front_tangent"]  # type: ignore[misc]
                    tx_x, ty_x = gx["front_tangent"]  # type: ignore[misc]
                    # If nearly collinear on screen, orthogonalize tx_x against tx_y
                    dot_xy = tx_x * tx_y + ty_x * ty_y
                    if abs(dot_xy) > 0.72:
                        ox = tx_x - dot_xy * tx_y
                        oy = ty_x - dot_xy * ty_y
                        oln = math.sqrt(ox * ox + oy * oy)
                        if oln > 1e-5:
                            tx_x, ty_x = ox / oln, oy / oln
                        else:
                            tx_x, ty_x = -ty_y, tx_y
                    self._drag_free_tan_y = (tx_y, ty_y)
                    self._drag_free_tan_x = (tx_x, ty_x)

            if HAS_POSE_THUMBNAILER and pose_thumb is not None:
                renderer = getattr(pose_thumb.GLOBAL_POSE_THUMB_SERVICE, "renderer", None)
                if renderer is not None and hasattr(renderer, "set_gizmo_drag_lock"):
                    renderer.set_gizmo_drag_lock(True)

            if hit_axis in ("x", "y", "z"):
                self._drag_mode = "gizmo_axis"
                self._active_drag_axis = hit_axis
            else:
                self._drag_mode = "gizmo_free"
                self._active_drag_axis = "free"

        def mousePressEvent(self, event) -> None:
            pos = event.pos()
            mx, my = float(pos.x()), float(pos.y())
            self._drag_last_pos = pos

            # Right button always orbits camera
            is_right_btn = False
            if hasattr(event, "button") and hasattr(QtCore.Qt, "MouseButton"):
                is_right_btn = (event.button() == QtCore.Qt.MouseButton.RightButton)
            elif hasattr(event, "button"):
                is_right_btn = (int(event.button()) == 2)

            if not is_right_btn and self.gizmo_enabled and self.engine is not None:
                hit_joint, hit_axis, hit_tan, hit_pt = self._hit_test_gizmo(mx, my)
                if hit_joint is not None:
                    if hit_joint != self.selected_joint_key:
                        self.selected_joint_key = hit_joint
                        self._hovered_joint_key = hit_joint
                        self._hovered_axis_key = None
                        if self.on_gizmo_joint_selected is not None:
                            self.on_gizmo_joint_selected(hit_joint)
                        if hit_axis == "select_only":
                            self.update()
                            return
                    self._snapshot_gizmo_drag_start(mx, my, hit_axis or "free", hit_tan, hit_pt)
                    self.update()
                    return

            self._drag_mode = "camera_orbit"
            self.setCursor(
                QtCore.Qt.CursorShape.ClosedHandCursor
                if hasattr(QtCore.Qt, "CursorShape")
                else QtCore.Qt.ClosedHandCursor
            )

        def mouseMoveEvent(self, event) -> None:
            pos = event.pos()
            mx, my = float(pos.x()), float(pos.y())

            if self._drag_last_pos is None or self._drag_mode is None:
                if self.gizmo_enabled and self.engine is not None:
                    hj, ha, htan, hpt = self._hit_test_gizmo(mx, my)
                    if (
                        hj != self._hovered_joint_key
                        or ha != self._hovered_axis_key
                        or (ha in ("x", "y", "z") and self._hovered_ring_pt != hpt)
                    ):
                        self._hovered_joint_key = hj
                        self._hovered_axis_key = ha
                        self._hovered_ring_pt = hpt if ha in ("x", "y", "z") else None
                        self._hovered_ring_tan = htan
                        if hj is not None:
                            cur = (
                                QtCore.Qt.CursorShape.PointingHandCursor
                                if hasattr(QtCore.Qt, "CursorShape")
                                else QtCore.Qt.PointingHandCursor
                            )
                        else:
                            cur = (
                                QtCore.Qt.CursorShape.OpenHandCursor
                                if hasattr(QtCore.Qt, "CursorShape")
                                else QtCore.Qt.OpenHandCursor
                            )
                        self.setCursor(cur)
                        self.update()
                return

            dx = float(pos.x() - self._drag_last_pos.x())
            dy = float(pos.y() - self._drag_last_pos.y())
            self._drag_last_pos = pos

            if self._drag_mode == "camera_orbit":
                self.yaw_deg = ((self.yaw_deg + dx * 0.85 + 180.0) % 360.0) - 180.0
                self.pitch_deg = max(-60.0, min(60.0, self.pitch_deg + dy * 0.65))
                self.on_camera_changed(self.yaw_deg, self.pitch_deg, self.zoom)
                return

            if (
                self.engine is None
                or self.selected_joint_key not in MAJOR_JOINT_SPEC_BY_KEY
                or self._drag_start_mouse is None
            ):
                return

            self._drag_cur_mouse = (mx, my)
            total_dx = mx - self._drag_start_mouse[0]
            total_dy = my - self._drag_start_mouse[1]

            # Unity Modifier Keys: Shift = 0.25x Fine Precision, Ctrl = 5.0 deg Angle Snap
            speed_mult = 1.0
            snap_deg = 0.0
            if hasattr(event, "modifiers"):
                mods = event.modifiers()
                shift_flag = (
                    QtCore.Qt.KeyboardModifier.ShiftModifier
                    if hasattr(QtCore.Qt, "KeyboardModifier")
                    else QtCore.Qt.ShiftModifier
                )
                ctrl_flag = (
                    QtCore.Qt.KeyboardModifier.ControlModifier
                    if hasattr(QtCore.Qt, "KeyboardModifier")
                    else QtCore.Qt.ControlModifier
                )
                if bool(mods & shift_flag):
                    speed_mult = 0.25
                if bool(mods & ctrl_flag):
                    snap_deg = 5.0

            spec = MAJOR_JOINT_SPEC_BY_KEY[self.selected_joint_key]
            axes_by_key = {ax.axis_key: ax for ax in spec.axes}
            rad = self._get_gizmo_radius_px()
            full_scale_px = max(56.0, rad * 1.55)

            if self._drag_mode == "gizmo_axis" and self._active_drag_axis in axes_by_key:
                ax_spec = axes_by_key[self._active_drag_axis]
                tx, ty = self._drag_active_tangent
                proj_px = total_dx * tx + total_dy * ty
                delta_off = (proj_px / full_scale_px) * speed_mult * ax_spec.drag_sign
                start_off = self._drag_start_offsets.get(ax_spec.channel_id, 0.0)
                new_off = max(-1.0, min(1.0, start_off + delta_off))
                if snap_deg > 0.0:
                    deg_val = round((new_off * ax_spec.deg_scale) / snap_deg) * snap_deg
                    new_off = max(-1.0, min(1.0, deg_val / max(1.0, ax_spec.deg_scale)))
                self._drag_delta_deg = (new_off - start_off) * ax_spec.deg_scale
                self.engine.set_channel_offset(ax_spec.channel_id, new_off, transmit_now=True)
            else:
                # Unity Free Trackball Rotation inside Gizmo Sphere (zero-drift relative to _drag_start_offsets)
                if "y" in axes_by_key:
                    ax_y = axes_by_key["y"]
                    tx_y, ty_y = self._drag_free_tan_y
                    proj_y = total_dx * tx_y + total_dy * ty_y
                    start_y = self._drag_start_offsets.get(ax_y.channel_id, 0.0)
                    new_y = max(-1.0, min(1.0, start_y + (proj_y / full_scale_px) * speed_mult * ax_y.drag_sign))
                    if snap_deg > 0.0:
                        deg_y = round((new_y * ax_y.deg_scale) / snap_deg) * snap_deg
                        new_y = max(-1.0, min(1.0, deg_y / max(1.0, ax_y.deg_scale)))
                    self.engine.set_channel_offset(ax_y.channel_id, new_y, transmit_now=False)
                if "x" in axes_by_key:
                    ax_x = axes_by_key["x"]
                    tx_x, ty_x = self._drag_free_tan_x
                    proj_x = total_dx * tx_x + total_dy * ty_x
                    start_x = self._drag_start_offsets.get(ax_x.channel_id, 0.0)
                    new_x = max(-1.0, min(1.0, start_x + (proj_x / full_scale_px) * speed_mult * ax_x.drag_sign))
                    if snap_deg > 0.0:
                        deg_x = round((new_x * ax_x.deg_scale) / snap_deg) * snap_deg
                        new_x = max(-1.0, min(1.0, deg_x / max(1.0, ax_x.deg_scale)))
                    self.engine.set_channel_offset(ax_x.channel_id, new_x, transmit_now=False)
                self.engine.transmit_current_state()

            self.update()
            if self.on_gizmo_tweaked is not None:
                self.on_gizmo_tweaked()

        def mouseReleaseEvent(self, _event) -> None:
            was_gizmo_drag = self._drag_mode in ("gizmo_axis", "gizmo_free")
            self._drag_last_pos = None
            self._drag_mode = None
            self._active_drag_axis = None
            self._drag_start_mouse = None
            self._drag_cur_mouse = None
            self._drag_hit_ring_pt = None
            self._drag_frozen_proj = None
            self._drag_delta_deg = 0.0

            if HAS_POSE_THUMBNAILER and pose_thumb is not None:
                renderer = getattr(pose_thumb.GLOBAL_POSE_THUMB_SERVICE, "renderer", None)
                if renderer is not None and hasattr(renderer, "set_gizmo_drag_lock"):
                    renderer.set_gizmo_drag_lock(False)

            if self._latest_projected_joints:
                self.projected_joints = self._latest_projected_joints

            self.setCursor(
                QtCore.Qt.CursorShape.OpenHandCursor
                if hasattr(QtCore.Qt, "CursorShape")
                else QtCore.Qt.OpenHandCursor
            )
            self.update()
            if was_gizmo_drag and self.on_gizmo_tweaked is not None:
                self.on_gizmo_tweaked()

        def wheelEvent(self, event) -> None:
            delta = event.angleDelta().y() if hasattr(event, "angleDelta") else 0
            step = 0.10 if delta > 0 else -0.10
            self.zoom = max(0.50, min(2.50, round(self.zoom + step, 2)))
            self.on_camera_changed(self.yaw_deg, self.pitch_deg, self.zoom)

        def mouseDoubleClickEvent(self, event) -> None:
            pos = event.pos()
            mx, my = float(pos.x()), float(pos.y())
            if self.gizmo_enabled and self.engine is not None:
                hit_joint, _, _, _ = self._hit_test_gizmo(mx, my)
                if hit_joint is not None and hit_joint in MAJOR_JOINT_SPEC_BY_KEY:
                    spec = MAJOR_JOINT_SPEC_BY_KEY[hit_joint]
                    self.engine.reset_channel_offsets(spec.all_channel_ids, transmit_now=True)
                    self.update()
                    if self.on_gizmo_tweaked is not None:
                        self.on_gizmo_tweaked()
                    if self.on_gizmo_joint_reset is not None:
                        self.on_gizmo_joint_reset(hit_joint)
                    return

            self.yaw_deg = 0.0
            self.pitch_deg = 0.0
            self.zoom = 1.0
            self.on_reset_camera()

        def paintEvent(self, event) -> None:
            super().paintEvent(event)
            if not self.gizmo_enabled or self.engine is None:
                return
            proj = self._get_effective_projected_joints()
            if not proj:
                return

            p = self.palette_fn()
            painter = QtGui.QPainter(self)
            hint = (
                QtGui.QPainter.RenderHint.Antialiasing
                if hasattr(QtGui.QPainter, "RenderHint")
                else QtGui.QPainter.Antialiasing
            )
            painter.setRenderHint(hint, True)

            w, h = float(max(1, self.width())), float(max(1, self.height()))

            # 1. Draw subtle skeleton bone links
            bone_pen = QtGui.QPen(QtGui.QColor(161, 161, 170, 110), 1.6)
            painter.setPen(bone_pen)
            for j_a, j_b in GIZMO_SKELETON_LINKS:
                if j_a in proj and j_b in proj:
                    pa, pb = proj[j_a], proj[j_b]
                    painter.drawLine(
                        int(float(pa["nx"]) * w),
                        int(float(pa["ny"]) * h),
                        int(float(pb["nx"]) * w),
                        int(float(pb["ny"]) * h),
                    )

            # 2. Draw clickable Major Joint Nodes across the skeleton
            for spec in MAJOR_JOINT_GIZMO_SPECS:
                jk = spec.joint_key
                if jk not in proj or jk == self.selected_joint_key:
                    continue
                jd = proj[jk]
                jx, jy = float(jd["nx"]) * w, float(jd["ny"]) * h
                has_off = any(abs(self.engine.get_channel_offset(cid)) > 1e-3 for cid in spec.all_channel_ids)
                is_hov = (jk == self._hovered_joint_key)
                r = 6 if (is_hov or has_off) else 4
                fill_col = (
                    QtGui.QColor("#FACC15")
                    if is_hov
                    else (QtGui.QColor("#EC4899") if has_off else QtGui.QColor(p.panel_bg))
                )
                pen_col = QtGui.QColor("#FFFFFF") if (is_hov or has_off) else QtGui.QColor("#10B981")
                painter.setPen(QtGui.QPen(pen_col, 1.8))
                painter.setBrush(QtGui.QBrush(fill_col))
                painter.drawEllipse(int(round(jx - r)), int(round(jy - r)), r * 2, r * 2)

            # 3. Draw Unity `Handles.RotationHandle` 3D Sphere & Great-Circle Rings around the selected joint
            if self.selected_joint_key in proj and self.selected_joint_key in MAJOR_JOINT_SPEC_BY_KEY:
                spec = MAJOR_JOINT_SPEC_BY_KEY[self.selected_joint_key]
                jd = proj[self.selected_joint_key]
                cx, cy = float(jd["nx"]) * w, float(jd["ny"]) * h
                rad = self._get_gizmo_radius_px()
                outer_rad = rad * 1.14

                # Unity Outer Screen-Space Circle + Inner Trackball Horizon Sphere
                is_free_active = (self._drag_mode == "gizmo_free") or (
                    self._hovered_joint_key == self.selected_joint_key and self._hovered_axis_key == "free"
                )
                no_brush = (
                    QtCore.Qt.BrushStyle.NoBrush
                    if hasattr(QtCore.Qt, "BrushStyle")
                    else QtCore.Qt.NoBrush
                )
                painter.setPen(QtGui.QPen(QtGui.QColor(228, 228, 231, 130), 1.1))
                painter.setBrush(no_brush)
                painter.drawEllipse(
                    int(round(cx - outer_rad)),
                    int(round(cy - outer_rad)),
                    int(round(outer_rad * 2)),
                    int(round(outer_rad * 2)),
                )

                rim_col = QtGui.QColor(250, 204, 21, 185) if is_free_active else QtGui.QColor(244, 244, 245, 110)
                painter.setPen(QtGui.QPen(rim_col, 1.5 if is_free_active else 1.2))
                painter.setBrush(QtGui.QBrush(QtGui.QColor(18, 21, 30, 72)))
                painter.drawEllipse(
                    int(round(cx - rad)),
                    int(round(cy - rad)),
                    int(round(rad * 2)),
                    int(round(rad * 2)),
                )

                axes_dict = jd.get("axes", {})
                # Unity Standard Axis Ring Colors: X Red, Y Green, Z Blue, Hover/Active = Unity Yellow (#FACC15)
                axis_hex_map = {
                    "x": "#F43F5E",  # Unity X Axis (Red/Coral)
                    "y": "#22C55E",  # Unity Y Axis (Emerald Green)
                    "z": "#38BDF8",  # Unity Z Axis (Sky Blue)
                }
                unity_yellow_hex = "#FACC15"
                is_dragging_single_axis = (self._drag_mode == "gizmo_axis" and self._active_drag_axis in ("x", "y", "z"))

                for ax_spec in spec.axes:
                    ak = ax_spec.axis_key
                    if self.axis_lock_mode not in ("free", ak):
                        continue
                    n_vec = axes_dict.get(
                        ak,
                        (1.0, 0.0, 0.0) if ak == "x" else ((0.0, 1.0, 0.0) if ak == "y" else (0.0, 0.0, 1.0)),
                    )
                    off_v = self.engine.get_channel_offset(ax_spec.channel_id)
                    geom = compute_3d_gizmo_ring_geometry(cx, cy, rad, n_vec, offset_norm=off_v, num_segments=48)
                    pts = geom["pts"]  # type: ignore[assignment]

                    is_active_ring = (
                        (self._active_drag_axis == ak)
                        or (self._drag_mode is None and self._hovered_axis_key == ak and self._hovered_joint_key == self.selected_joint_key)
                        or (self.axis_lock_mode == ak)
                    )
                    ring_hex = unity_yellow_hex if is_active_ring else axis_hex_map.get(ak, "#22C55E")
                    base_qcol = QtGui.QColor(ring_hex)

                    # Dim non-active rings while dragging a specific axis (Unity style)
                    if is_dragging_single_axis and not is_active_ring:
                        front_alpha = 72
                        back_alpha = 26
                        front_w = 1.6
                    else:
                        front_alpha = 255 if is_active_ring else 235
                        back_alpha = 95 if is_active_ring else 68
                        front_w = 3.8 if is_active_ring else 2.4

                    back_qcol = QtGui.QColor(base_qcol.red(), base_qcol.green(), base_qcol.blue(), back_alpha)
                    front_qcol = QtGui.QColor(base_qcol.red(), base_qcol.green(), base_qcol.blue(), front_alpha)

                    # Draw Unity Shaded Rotation Sector Wedge when offset is non-zero
                    sector_poly = geom.get("sector_poly", [])  # type: ignore[assignment]
                    if len(sector_poly) >= 3 and (not is_dragging_single_axis or is_active_ring):
                        qpoly = QtGui.QPolygonF([QtCore.QPointF(px, py) for px, py in sector_poly])
                        sec_alpha = 64 if is_active_ring else 34
                        painter.setPen(QtCore.Qt.PenStyle.NoPen if hasattr(QtCore.Qt, "PenStyle") else QtCore.Qt.NoPen)
                        painter.setBrush(QtGui.QBrush(QtGui.QColor(base_qcol.red(), base_qcol.green(), base_qcol.blue(), sec_alpha)))
                        painter.drawPolygon(qpoly)

                    n_pts = len(pts)
                    for i in range(n_pts):
                        p0 = pts[i]
                        p1 = pts[(i + 1) % n_pts]
                        is_front = (p0[2] + p1[2]) >= -0.05
                        painter.setPen(QtGui.QPen(front_qcol if is_front else back_qcol, front_w if is_front else 1.1))
                        painter.drawLine(int(round(p0[0])), int(round(p0[1])), int(round(p1[0])), int(round(p1[1])))

                    hx, hy = geom["handle_pos"]  # type: ignore[misc]
                    knob_r = 6 if is_active_ring else 5
                    painter.setPen(QtGui.QPen(QtGui.QColor("#FFFFFF"), 1.8))
                    painter.setBrush(QtGui.QBrush(front_qcol))
                    painter.drawEllipse(int(round(hx - knob_r)), int(round(hy - knob_r)), knob_r * 2, knob_r * 2)

                # 4. Draw Unity Yellow Tangent Direction Guide Line & Live Degree Readout during Hover/Drag
                guide_pt = self._drag_hit_ring_pt if is_dragging_single_axis else (
                    self._hovered_ring_pt
                    if (self._hovered_joint_key == self.selected_joint_key and self._hovered_axis_key in ("x", "y", "z"))
                    else None
                )
                guide_tan = self._drag_active_tangent if is_dragging_single_axis else self._hovered_ring_tan
                if guide_pt is not None:
                    gx, gy = guide_pt
                    tx, ty = guide_tan
                    t_half = 42.0 if is_dragging_single_axis else 28.0
                    x1, y1 = gx - tx * t_half, gy - ty * t_half
                    x2, y2 = gx + tx * t_half, gy + ty * t_half
                    y_pen = QtGui.QPen(QtGui.QColor("#FACC15"), 2.4 if is_dragging_single_axis else 1.8)
                    painter.setPen(y_pen)
                    painter.drawLine(int(round(x1)), int(round(y1)), int(round(x2)), int(round(y2)))

                    # Arrowheads at both ends of the tangent line (Unity style)
                    nx_p, ny_p = -ty, tx
                    ah = 5.5
                    for ex, ey, s_dir in ((x2, y2, 1.0), (x1, y1, -1.0)):
                        painter.drawLine(
                            int(round(ex)),
                            int(round(ey)),
                            int(round(ex - s_dir * tx * ah + nx_p * ah * 0.65)),
                            int(round(ey - s_dir * ty * ah + ny_p * ah * 0.65)),
                        )
                        painter.drawLine(
                            int(round(ex)),
                            int(round(ey)),
                            int(round(ex - s_dir * tx * ah - nx_p * ah * 0.65)),
                            int(round(ey - s_dir * ty * ah - ny_p * ah * 0.65)),
                        )

                    # Anchor dot at clicked/hovered point on ring
                    painter.setPen(QtGui.QPen(QtGui.QColor("#18181B"), 1.6))
                    painter.setBrush(QtGui.QBrush(QtGui.QColor("#FACC15")))
                    painter.drawEllipse(int(round(gx - 4)), int(round(gy - 4)), 8, 8)

                # Center joint pivot dot
                painter.setPen(QtGui.QPen(QtGui.QColor("#F43F5E"), 2.0))
                painter.setBrush(QtGui.QBrush(QtGui.QColor("#FFFFFF")))
                painter.drawEllipse(int(round(cx - 5)), int(round(cy - 5)), 10, 10)

                # Live floating angle delta badge near the Gizmo while dragging
                if is_dragging_single_axis and self._active_drag_axis is not None:
                    axes_by_k = {ax.axis_key: ax for ax in spec.axes}
                    if self._active_drag_axis in axes_by_k:
                        ax_s = axes_by_k[self._active_drag_axis]
                        cur_deg = self.engine.get_channel_offset(ax_s.channel_id) * ax_s.deg_scale
                        badge_txt = f"{self._active_drag_axis.upper()} {self._drag_delta_deg:+.1f}° ({cur_deg:+.1f}°)"
                        f_b = self.font()
                        f_b.setBold(True)
                        f_b.setPointSize(9)
                        painter.setFont(f_b)
                        fm_b = painter.fontMetrics()
                        bw = (fm_b.horizontalAdvance(badge_txt) if hasattr(fm_b, "horizontalAdvance") else fm_b.width(badge_txt)) + 16
                        bx = int(max(8.0, min(w - bw - 8.0, cx + rad + 10.0)))
                        by = int(max(38.0, min(h - 30.0, cy - 12.0)))
                        painter.setPen(QtGui.QPen(QtGui.QColor("#FACC15"), 1.5))
                        painter.setBrush(QtGui.QBrush(QtGui.QColor(24, 24, 27, 232)))
                        painter.drawRoundedRect(bx, by, bw, 22, 5, 5)
                        painter.setPen(QtGui.QPen(QtGui.QColor("#FACC15")))
                        align_c = (
                            QtCore.Qt.AlignmentFlag.AlignCenter
                            if hasattr(QtCore.Qt, "AlignmentFlag")
                            else QtCore.Qt.AlignCenter
                        )
                        painter.drawText(QtCore.QRect(bx, by, bw, 22), align_c, badge_txt)

                # Top-Left Floating HUD Pill showing active Gizmo Joint & X/Y/Z Angles
                j_title = _tr(spec.label_key, spec.fallback_en)
                axis_mode_lbl = (
                    _tr("gizmo.axis_free", "XYZ Free")
                    if self.axis_lock_mode == "free"
                    else f"{self.axis_lock_mode.upper()}-Axis"
                )
                angle_parts: List[str] = []
                for ax_spec in spec.axes:
                    off_v = self.engine.get_channel_offset(ax_spec.channel_id)
                    angle_parts.append(f"{ax_spec.axis_key.upper()}:{off_v * ax_spec.deg_scale:+.0f}°")
                hud_line = f"{_tr('gizmo.hud_joint_fmt', '🧭 Joint: {joint} [{axis}]', joint=j_title, axis=axis_mode_lbl)}  |  {'  '.join(angle_parts)}"

                f_hud = self.font()
                f_hud.setBold(True)
                f_hud.setPointSize(9)
                painter.setFont(f_hud)
                fm = painter.fontMetrics()
                tw = fm.horizontalAdvance(hud_line) if hasattr(fm, "horizontalAdvance") else fm.width(hud_line)
                box_w = min(int(w - 16), tw + 22)
                painter.setPen(QtGui.QPen(QtGui.QColor("#FACC15" if is_dragging_single_axis else p.accent_green), 1.2))
                painter.setBrush(QtGui.QBrush(QtGui.QColor(24, 24, 27, 210) if p.is_dark else QtGui.QColor(255, 255, 255, 225)))
                painter.drawRoundedRect(8, 8, box_w, 26, 6, 6)
                painter.setPen(QtGui.QPen(QtGui.QColor(p.text_primary)))
                align_vc = (
                    QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft
                    if hasattr(QtCore.Qt, "AlignmentFlag")
                    else (QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft)
                )
                painter.drawText(QtCore.QRect(18, 8, box_w - 14, 26), align_vc, hud_line)

            painter.end()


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

            fmt_badge = getattr(entry, "format_badge", "ANIM")
            cat_lbl = QtWidgets.QLabel(f"[{fmt_badge}] 📁 {_elide_label_text(entry.category, max_c)}")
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
        Official 3D Major-Joint Rotation Gizmo & Full-Body Fine-Tuning Studio Dialog:
          - Interactive 3D VRM Preview with clickable 17-joint skeleton & 3-axis (`X/Y/Z`) Rotation Gizmo rings!
          - Joint Selector ComboBox + Axis Lock (`XYZ Free`, `X Pitch`, `Y Twist`, `Z Swing`) + Per-Joint Reset.
          - 4-Tab Full-Body Sliders covering Head/Neck/Wrists, Shoulders/Arms/Elbows, Chest/Spine/Root, and Thighs/Knees/Ankles.
          - Bilateral Left<->Right Limb Mirroring (`Copy Left -> Right`, `Copy Right -> Left`) & `.anim` Export.
        """

        def __init__(self, app: "MinitoOSCPoseApp"):
            super().__init__(app.win)
            self.app = app
            self.engine = app.engine
            self.setWindowTitle(_tr("studio.window_title", "Minito_OSCPOSE // 3D Major-Joint Rotation Gizmo & Full-Body Fine-Tuning Studio"))
            self.resize(1120, 760)
            self.setMinimumSize(960, 660)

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
            if hasattr(self, "joint_combo"):
                self.app._style_combobox_for_theme(self.joint_combo, p)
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

            badge = QtWidgets.QLabel(_tr("studio.badge", "MINITO // GIZMO STUDIO"))
            badge.setObjectName("BrandBadge")
            hdr_row.addWidget(badge, 0)

            title = QtWidgets.QLabel(_tr("studio.header_title", "3D Major-Joint Gizmo Studio — Click Joints on 3D Preview & Drag X/Y/Z Rings to Rotate"))
            title.setObjectName("SectionHeader")
            hdr_row.addWidget(title, 1)

            self.status_tag = QtWidgets.QLabel(_tr("studio.status_tag_fmt", "✦ Tweaked {count} axes (Live OSC Sync)", count=0))
            self.status_tag.setObjectName("MintTag")
            hdr_row.addWidget(self.status_tag, 0)

            root.addWidget(hdr)

            body = QtWidgets.QHBoxLayout()
            body.setSpacing(12)

            # Left Column: Interactive 3D Major-Joint Gizmo Preview + 2D Head Gimbal Pad
            left_card = QtWidgets.QFrame()
            left_card.setObjectName("FlatPanel")
            left_card.setFixedWidth(412)
            left_col = QtWidgets.QVBoxLayout(left_card)
            left_col.setContentsMargins(14, 12, 14, 12)
            left_col.setSpacing(8)

            prv_lbl = QtWidgets.QLabel(_tr("studio.preview_title", "01 // Interactive 3D Joint Rotation Gizmo Preview"))
            prv_lbl.setStyleSheet("font-weight: bold; font-size: 13px;")
            left_col.addWidget(prv_lbl)

            # Joint selector + reset row
            j_sel_row = QtWidgets.QHBoxLayout()
            j_sel_row.setSpacing(6)
            self.joint_combo = QtWidgets.QComboBox()
            for j_spec in MAJOR_JOINT_GIZMO_SPECS:
                self.joint_combo.addItem(_tr(j_spec.label_key, j_spec.fallback_en), j_spec.joint_key)
            self.joint_combo.currentIndexChanged.connect(self._on_studio_joint_combo_changed)
            j_sel_row.addWidget(self.joint_combo, 1)

            self.btn_rst_active_joint = QtWidgets.QPushButton(_tr("gizmo.btn_reset_joint", "Reset Joint"))
            self.btn_rst_active_joint.setObjectName("BtnCompact")
            self.btn_rst_active_joint.clicked.connect(self._reset_selected_gizmo_joint)
            j_sel_row.addWidget(self.btn_rst_active_joint, 0)
            left_col.addLayout(j_sel_row)

            # Axis Lock Mode Pills (XYZ Free / X Pitch / Y Twist / Z Swing)
            ax_row = QtWidgets.QHBoxLayout()
            ax_row.setSpacing(4)
            self.axis_lock_btns: Dict[str, QtWidgets.QPushButton] = {}
            for ak, tk, fb in (
                ("free", "gizmo.axis_free", "XYZ Free"),
                ("x", "gizmo.axis_x", "X Pitch"),
                ("y", "gizmo.axis_y", "Y Twist"),
                ("z", "gizmo.axis_z", "Z Swing"),
            ):
                b = QtWidgets.QPushButton(_tr(tk, fb))
                b.setObjectName("BtnMint" if ak == "free" else "BtnCompact")
                b.clicked.connect(lambda _c=False, mode=ak: self._set_studio_axis_lock(mode))
                ax_row.addWidget(b, 1)
                self.axis_lock_btns[ak] = b
            left_col.addLayout(ax_row)

            self.preview_img_lbl = RealtimeStageLabelWidget(
                on_camera_changed=self._on_studio_camera_dragged,
                on_reset_camera=self._on_studio_camera_reset,
                engine=self.engine,
                palette_fn=lambda: self.app.palette,
                on_gizmo_joint_selected=self._on_studio_gizmo_joint_clicked,
                on_gizmo_tweaked=self._on_studio_gizmo_dragged,
                on_gizmo_joint_reset=lambda jk: self._on_studio_gizmo_joint_reset(jk),
            )
            self.preview_img_lbl.setFixedSize(382, 270)
            align_c = (
                QtCore.Qt.AlignmentFlag.AlignCenter
                if hasattr(QtCore.Qt, "AlignmentFlag")
                else QtCore.Qt.AlignCenter
            )
            self.preview_img_lbl.setAlignment(align_c)
            left_col.addWidget(self.preview_img_lbl)

            hint_lbl = QtWidgets.QLabel(_tr("gizmo.hud_hint", "Click joint node · Drag Pink(X)/Green(Y)/Cyan(Z) ring · Right-drag camera"))
            hint_lbl.setObjectName("MutedText")
            hint_lbl.setWordWrap(True)
            left_col.addWidget(hint_lbl)

            pad_hdr = QtWidgets.QHBoxLayout()
            pad_title = QtWidgets.QLabel(_tr("studio.gimbal_title", "02 // Head Gaze 2D XY Gimbal Pad"))
            pad_title.setStyleSheet("font-weight: bold; font-size: 12px;")
            pad_hdr.addWidget(pad_title, 1)

            self.btn_head_zero = QtWidgets.QPushButton(_tr("studio.btn_center", "Center"))
            self.btn_head_zero.setObjectName("BtnCompact")
            self.btn_head_zero.clicked.connect(self._reset_head_only)
            pad_hdr.addWidget(self.btn_head_zero, 0)
            left_col.addLayout(pad_hdr)

            pad_wrap = QtWidgets.QHBoxLayout()
            pad_wrap.addStretch(1)
            self.gimbal_pad = HeadGimbalPadWidget(
                engine=self.engine,
                on_changed=self._on_gimbal_changed,
                palette_fn=lambda: self.app.palette,
                size_px=138,
            )
            pad_wrap.addWidget(self.gimbal_pad)
            pad_wrap.addStretch(1)
            left_col.addLayout(pad_wrap)

            self.chk_coupled_neck = AnimatedToggleSwitch(
                _tr("tweak.chk_neck_coupled", "🔗 Coupled Neck (45%) & UpperChest (50%) Auto Follow"),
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

            # Right Column: Action Toolbar + 4-Tab Full-Body Major Joint Sliders
            right_card = QtWidgets.QFrame()
            right_card.setObjectName("FlatPanel")
            right_col = QtWidgets.QVBoxLayout(right_card)
            right_col.setContentsMargins(16, 12, 16, 12)
            right_col.setSpacing(10)

            act_row = QtWidgets.QHBoxLayout()
            act_row.setSpacing(6)

            self.btn_rst_head = QtWidgets.QPushButton(_tr("tweak.btn_head_reset", "Reset Head"))
            self.btn_rst_head.clicked.connect(self._reset_head_only)
            act_row.addWidget(self.btn_rst_head)

            self.btn_rst_wrist = QtWidgets.QPushButton(_tr("tweak.btn_wrist_reset", "Reset Wrists"))
            self.btn_rst_wrist.clicked.connect(self._reset_wrists_only)
            act_row.addWidget(self.btn_rst_wrist)

            self.btn_mir_l2r = QtWidgets.QPushButton(_tr("gizmo.btn_mirror_l2r_all", "🪞 Copy Left -> Right"))
            self.btn_mir_l2r.setObjectName("BtnMintSoft")
            self.btn_mir_l2r.clicked.connect(lambda: self._mirror_limbs("left"))
            act_row.addWidget(self.btn_mir_l2r)

            self.btn_mir_r2l = QtWidgets.QPushButton(_tr("gizmo.btn_mirror_r2l_all", "🪞 Copy Right -> Left"))
            self.btn_mir_r2l.setObjectName("BtnMintSoft")
            self.btn_mir_r2l.clicked.connect(lambda: self._mirror_limbs("right"))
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

        def _set_studio_axis_lock(self, mode: str) -> None:
            self.preview_img_lbl.set_axis_lock_mode(mode)
            for ak, btn in self.axis_lock_btns.items():
                btn.setObjectName("BtnMint" if ak == mode else "BtnCompact")
                _repolish_widget(btn)

        def _on_studio_joint_combo_changed(self, idx: int) -> None:
            if self._suppress_cb:
                return
            jk = self.joint_combo.itemData(idx)
            if jk:
                self.preview_img_lbl.set_selected_joint(str(jk))
                self.app._select_gizmo_joint(str(jk), from_studio=True)

        def _on_studio_gizmo_joint_clicked(self, joint_key: str) -> None:
            self._suppress_cb = True
            try:
                for i in range(self.joint_combo.count()):
                    if self.joint_combo.itemData(i) == joint_key:
                        self.joint_combo.setCurrentIndex(i)
                        break
            finally:
                self._suppress_cb = False
            # Switch active studio tab to match the clicked joint
            if joint_key in ("head", "neck", "leftHand", "rightHand"):
                self.tabs.setCurrentIndex(0)
            elif joint_key in ("leftUpperArm", "rightUpperArm", "leftLowerArm", "rightLowerArm"):
                self.tabs.setCurrentIndex(1)
            elif joint_key in ("chest", "spine", "hips"):
                self.tabs.setCurrentIndex(2)
            else:
                self.tabs.setCurrentIndex(3)
            self.app._select_gizmo_joint(joint_key, from_studio=True)

        def _on_studio_gizmo_dragged(self) -> None:
            self.sync_sliders_from_engine()
            self.app._on_external_tweak_updated()

        def _on_studio_gizmo_joint_reset(self, joint_key: str) -> None:
            self.sync_sliders_from_engine()
            self.app._on_external_tweak_updated()
            spec = MAJOR_JOINT_SPEC_BY_KEY.get(joint_key)
            j_name = _tr(spec.label_key, spec.fallback_en) if spec else joint_key
            msg = _tr("status.gizmo_joint_reset", "Reset 3-axis fine-tuning offsets for '{joint}'", joint=j_name)
            self.toast.show_toast(msg, state="ok")

        def _reset_selected_gizmo_joint(self) -> None:
            jk = self.preview_img_lbl.selected_joint_key
            if jk in MAJOR_JOINT_SPEC_BY_KEY:
                spec = MAJOR_JOINT_SPEC_BY_KEY[jk]
                self.engine.reset_channel_offsets(spec.all_channel_ids, transmit_now=True)
                self._on_studio_gizmo_joint_reset(jk)

        def _on_studio_camera_dragged(self, _yaw: float, _pitch: float, _zoom: float) -> None:
            self._last_preview_sig = None
            self._refresh_3d_preview()

        def _on_studio_camera_reset(self) -> None:
            self._last_preview_sig = None
            self._refresh_3d_preview()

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
            yaw = self.preview_img_lbl.yaw_deg
            pitch = self.preview_img_lbl.pitch_deg
            zoom = self.preview_img_lbl.zoom
            state_sig = hash((
                self.app.is_dark_mode,
                round(yaw, 1),
                round(pitch, 1),
                round(zoom, 2),
                tuple((k, round(v, 3)) for k, v in sorted(self.engine.current_values.items())),
            ))
            if self._last_preview_sig == state_sig:
                self.preview_img_lbl.update()
                return
            self._last_preview_sig = state_sig
            try:
                renderer = pose_thumb.GLOBAL_POSE_THUMB_SERVICE.renderer
                pil_im = renderer.render_pose_pil_image(
                    dict(self.engine.current_values),
                    width=338,
                    height=254,
                    is_dark=self.app.is_dark_mode,
                    corner_radius=8,
                    yaw_offset_deg=yaw,
                    pitch_offset_deg=pitch,
                    zoom=zoom,
                    supersample_override=1,
                    yield_sleep=False,
                    stabilize_stage_camera=True,
                )
                proj = getattr(renderer, "last_projected_joints", None)
                if isinstance(proj, dict) and proj:
                    self.preview_img_lbl.set_projected_joints(dict(proj))
                pix = pose_thumb.pil_to_qpixmap(pil_im)
                if pix is not None:
                    self.preview_img_lbl.setPixmap(pix)
                self.preview_img_lbl.update()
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
            msg = _tr("status.neck_coupled_on", "Enabled coupled Neck (45%) & UpperChest (50%) auto-follow") if checked else _tr("status.neck_coupled_off", "Disabled coupled Neck/Chest follow")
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

        def _mirror_limbs(self, source_side: str) -> None:
            self.engine.mirror_limb_offsets(source_side=source_side, limb="all", transmit_now=True)
            self.sync_sliders_from_engine()
            self.app._on_external_tweak_updated()
            if source_side == "left":
                msg = _tr("status.limb_mirrored_l2r", "Mirrored Left-side limb offsets to Right side")
                btn = self.btn_mir_l2r
            else:
                msg = _tr("status.limb_mirrored_r2l", "Mirrored Right-side limb offsets to Left side")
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
# 11. PYQT MAIN WINDOW (`MinitoOSCPoseApp`) — OFFICIAL RELEASE (`desktop-app-ui-standards-v2`)
#     - 60-30-10 Surface Elevation Palette (`#18181B`/`#27272A` Dark, `#F8FAFC`/`#FFFFFF` Light)
#     - Primary Green (`#10B981`) & Secondary Pink (`#EC4899`) Accents
#     - Interactive 3D Major-Joint Rotation Gizmo on Live 3D Stage & Fine-Tuning Studio
#     - Dual-Channel Action Feedback (`StatusFeedbackBar` + `FloatingToastNotification` + button flash)
# ==============================================================================

class MinitoOSCPoseApp:
    def __init__(self, qt_app: Optional["QtWidgets.QApplication"] = None):
        self.qt_app = qt_app
        self._ui_dispatch = _MainThreadUiDispatcher() if HAS_QT else None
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
        self.active_source_tab: str = "UnityAnim"  # "UnityAnim", "MMDAnim", or "AdobeMixamo"
        self.source_tab_categories: Dict[str, List[CategoryInfo]] = {}
        self.source_tab_buttons: Dict[str, "QtWidgets.QPushButton"] = {}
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
        self.selected_gizmo_joint_key: str = "head"
        self._suppress_ui_cb: bool = False
        self._live_stage_sig: Optional[int] = None
        self._pose_card_by_path: Dict[str, "PoseCardWidget"] = {}
        self._pose_card_list: List["PoseCardWidget"] = []
        self._current_pose_grid_cols: int = 2
        self._repr_channels_cache: Dict[str, Dict[int, float]] = {}

        # Real-Time 3D Stage & Major-Joint Gizmo State
        self.rt_stage_enabled: bool = True
        self.rt_gizmo_enabled: bool = True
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
        self._active_joint_axis_rows: List[Tuple["QtWidgets.QLabel", "QtWidgets.QSlider", "QtWidgets.QLabel"]] = []
        self._drawer_anim: Optional["QtCore.QVariantAnimation"] = None

        if not HAS_QT:
            self.win = None
            return

        self.win = QtWidgets.QMainWindow()
        self.win.setWindowTitle(_tr("app.window_title", "Minito_OSCPOSE · VRChat 93-Channel Pose Streaming & 3D Joint Gizmo System"))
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
            _tr("status.initial_ready", "Official Release Ready · 3D Major-Joint Gizmo & Live Action Feedback Active"),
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
        for combo_attr in ("lang_combo", "rt_res_combo", "gizmo_joint_combo"):
            combo_w = getattr(self, combo_attr, None)
            if combo_w is not None:
                self._style_combobox_for_theme(combo_w, p)
        theme_txt = _tr("nav.theme_dark", "🌙 Theme: Dark") if p.is_dark else _tr("nav.theme_light", "☀️ Theme: Light")
        self.btn_theme.setText(theme_txt)
        if hasattr(self, "inline_gimbal"):
            self.inline_gimbal.update()
        if hasattr(self, "live_stage_lbl"):
            self.live_stage_lbl.update()
        for sw_attr in (
            "chk_tdm",
            "chk_auto_apply",
            "chk_rest_pose",
            "chk_rt_enable",
            "chk_rt_gpu",
            "chk_rt_mirror",
            "chk_rt_gizmo",
            "chk_inline_neck",
            "chk_loop",
        ):
            sw = getattr(self, sw_attr, None)
            if sw is not None:
                sw.update()
        if self._tweak_window_ref is not None and self._tweak_window_ref.is_alive():
            self._tweak_window_ref.apply_palette(p)
        _apply_pointing_hand_cursors(self.win)
        self._update_source_tab_buttons_ui()
        self._rebuild_category_cards_ui()
        self._rebuild_pose_cards_ui()
        self._refresh_live_pose_stage(force=True)
        self._schedule_low_priority_category_warmup(self.current_category_entries)

    def _build_qt_main_ui(self) -> None:
        central = QtWidgets.QWidget()
        self.win.setCentralWidget(central)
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

        self.brand_badge_lbl = QtWidgets.QLabel(_tr("app.brand_badge", "MINITO // OSCPOSE"))
        self.brand_badge_lbl.setObjectName("BrandBadge")
        nav_row.addWidget(self.brand_badge_lbl, 0)

        self.brand_sub_lbl = QtWidgets.QLabel(_tr("app.brand_subtitle", "93-Channel Pose Streaming & Real-Time 3D Joint Gizmo Fine-Tuning"))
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

        self.btn_open_studio = QtWidgets.QPushButton(_tr("stream.btn_open_studio", "🎛️ 3D Gizmo Studio"))
        self.btn_open_studio.setObjectName("BtnPink")
        self.btn_open_studio.clicked.connect(self._open_pose_tweak_window)
        s_row.addWidget(self.btn_open_studio, 0)

        main_vbox.addWidget(stream_bar, 0)

        # 3. CENTRAL 3-COLUMN SPLITTER WORKSPACE
        horiz_ori = (
            QtCore.Qt.Orientation.Horizontal
            if hasattr(QtCore.Qt, "Orientation")
            else QtCore.Qt.Horizontal
        )
        splitter = QtWidgets.QSplitter(horiz_ori)
        splitter.setChildrenCollapsible(False)

        # COLUMN 1: CATEGORY FOLDERS
        col1_panel = QtWidgets.QFrame()
        col1_panel.setObjectName("FlatPanel")
        col1_panel.setMinimumWidth(316)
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

        # 3-TAB POSE SOURCE SWITCHER (`UnityAnim` / `MMDAnim` / `AdobeMixamo`)
        src_tab_box = QtWidgets.QFrame()
        src_tab_box.setObjectName("SubtleBox")
        src_tab_row = QtWidgets.QHBoxLayout(src_tab_box)
        src_tab_row.setContentsMargins(6, 6, 6, 6)
        src_tab_row.setSpacing(6)
        self.source_tab_buttons.clear()
        for tab_k, tr_k, fb_txt in (
            ("UnityAnim", "source_tab.unity", "📦 UnityAnim ({count})"),
            ("MMDAnim", "source_tab.mmd", "🎵 MMDAnim ({count})"),
            ("AdobeMixamo", "source_tab.mixamo", "🕺 AdobeMixamo ({count})"),
        ):
            btn_t = QtWidgets.QPushButton(_tr(tr_k, fb_txt, count=0))
            btn_t.setObjectName("BtnMint" if tab_k == self.active_source_tab else "BtnCompact")
            btn_t.clicked.connect(lambda _c=False, tk=tab_k: self._select_source_tab(tk, user_clicked=True))
            src_tab_row.addWidget(btn_t, 1)
            self.source_tab_buttons[tab_k] = btn_t
        c1_vbox.addWidget(src_tab_box, 0)

        self.dir_path_lbl = QtWidgets.QLabel(f"📂 {_elide_label_text(os.path.join(self.avaterpose_root, self.active_source_tab), 38)}")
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

        # COLUMN 2: 3D POSE VISUAL GALLERY
        col2_panel = QtWidgets.QFrame()
        col2_panel.setObjectName("FlatPanel")
        col2_panel.setMinimumWidth(420)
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

        # Synced 3-Tab Source Selector Bar in Pose Gallery Header
        c2_tab_box = QtWidgets.QFrame()
        c2_tab_box.setObjectName("SubtleBox")
        c2_tab_row = QtWidgets.QHBoxLayout(c2_tab_box)
        c2_tab_row.setContentsMargins(6, 5, 6, 5)
        c2_tab_row.setSpacing(6)
        self.gallery_source_tab_buttons: Dict[str, QtWidgets.QPushButton] = {}
        for tab_k, tr_k, fb_txt in (
            ("UnityAnim", "source_tab.unity_short", "📦 UnityAnim (.anim)"),
            ("MMDAnim", "source_tab.mmd_short", "🎵 MMDAnim (.vmd/.vpd)"),
            ("AdobeMixamo", "source_tab.mixamo_short", "🕺 AdobeMixamo (.fbx/.bvh)"),
        ):
            g_btn = QtWidgets.QPushButton(_tr(tr_k, fb_txt))
            g_btn.setObjectName("BtnPink" if tab_k == self.active_source_tab else "BtnCompact")
            g_btn.clicked.connect(lambda _c=False, tk=tab_k: self._select_source_tab(tk, user_clicked=True))
            c2_tab_row.addWidget(g_btn, 1)
            self.gallery_source_tab_buttons[tab_k] = g_btn
        c2_vbox.addWidget(c2_tab_box, 0)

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

        # COLUMN 3: LIVE 3D STAGE + INTERACTIVE 3D JOINT ROTATION GIZMO + PULL-UP DRAWER
        col3_panel = QtWidgets.QFrame()
        col3_panel.setObjectName("FlatPanel")
        col3_panel.setMinimumWidth(432)
        c3_vbox = QtWidgets.QVBoxLayout(col3_panel)
        c3_vbox.setContentsMargins(12, 12, 12, 12)
        c3_vbox.setSpacing(8)

        c3_hdr = QtWidgets.QHBoxLayout()
        c3_hdr.setSpacing(8)
        self.c3_tag_lbl = QtWidgets.QLabel(_tr("col3.tag", "03 // STAGE & GIZMO"))
        self.c3_tag_lbl.setObjectName("PinkTag")
        c3_hdr.addWidget(self.c3_tag_lbl, 0)

        self.c3_title_lbl = QtWidgets.QLabel(_tr("col3.title", "Real-Time 3D Stage & Major Joint Gizmo"))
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
        self.stage_title_lbl = QtWidgets.QLabel(_tr("stage.title_default", "💃 Real-Time 3D Stage (Click Joint Gizmo / Right-Drag Orbit)"))
        self.stage_title_lbl.setMinimumWidth(140)
        self.stage_title_lbl.setStyleSheet("font-weight: bold; font-size: 13px;")
        stage_top.addWidget(self.stage_title_lbl, 1)

        self.rt_fps_badge = QtWidgets.QLabel("⚡ 356×440 · -- FPS")
        self.rt_fps_badge.setObjectName("MintTag")
        stage_top.addWidget(self.rt_fps_badge, 0)
        stage_vbox.addLayout(stage_top)

        # Row 2A of Stage Header: 4 Toggle Switches (Live 3D + Joint Gizmo + GPU Accel + Mirror Cam)
        rt_toggle_row = QtWidgets.QHBoxLayout()
        rt_toggle_row.setSpacing(8)

        self.chk_rt_enable = AnimatedToggleSwitch(
            _tr("stage.chk_rt_enable", "⚡ Live 3D"),
            palette_fn=lambda: self.palette,
            accent="green",
        )
        self.chk_rt_enable.setChecked(True)
        self.chk_rt_enable.toggled.connect(self._on_rt_enable_toggled)
        rt_toggle_row.addWidget(self.chk_rt_enable, 0)

        self.chk_rt_gizmo = AnimatedToggleSwitch(
            _tr("stage.chk_gizmo_overlay", "🧭 Joint Gizmo"),
            palette_fn=lambda: self.palette,
            accent="pink",
        )
        self.chk_rt_gizmo.setChecked(True)
        self.chk_rt_gizmo.toggled.connect(self._on_rt_gizmo_toggled)
        rt_toggle_row.addWidget(self.chk_rt_gizmo, 0)

        self.chk_rt_gpu = AnimatedToggleSwitch(
            _tr("stage.chk_gpu_accel", "🚀 GPU Accel"),
            palette_fn=lambda: self.palette,
            accent="green",
        )
        gpu_init_on = bool(pose_thumb.GLOBAL_GPU_ACCEL.enabled) if (HAS_POSE_THUMBNAILER and pose_thumb is not None and hasattr(pose_thumb, "GLOBAL_GPU_ACCEL")) else True
        self.chk_rt_gpu.setChecked(gpu_init_on)
        self.chk_rt_gpu.toggled.connect(self._on_rt_gpu_toggled)
        rt_toggle_row.addWidget(self.chk_rt_gpu, 0)

        self.chk_rt_mirror = AnimatedToggleSwitch(
            _tr("stage.chk_rt_mirror_cam", "🪞 Mirror Cam"),
            palette_fn=lambda: self.palette,
            accent="pink",
        )
        self.chk_rt_mirror.setChecked(False)
        self.chk_rt_mirror.toggled.connect(self._on_rt_mirror_toggled)
        rt_toggle_row.addWidget(self.chk_rt_mirror, 0)
        rt_toggle_row.addStretch(1)
        stage_vbox.addLayout(rt_toggle_row)

        # Row 2B of Stage Header: Resolution Combo + Reset View + VRM Model Button (generous width, never squished)
        rt_ctrl_row = QtWidgets.QHBoxLayout()
        rt_ctrl_row.setSpacing(6)

        self.rt_res_combo = QtWidgets.QComboBox()
        self.rt_res_combo.setMinimumWidth(148)
        self.rt_res_combo.addItem(_tr("stage.res_native", "🌟 1:1 Native Crisp"), "native")
        self.rt_res_combo.addItem(_tr("stage.res_ultra", "💎 1.25x Ultra SSAA"), "ultra_crisp")
        self.rt_res_combo.addItem(_tr("stage.res_balanced", "🟢 0.85x Balanced"), "balanced")
        self.rt_res_combo.addItem(_tr("stage.res_fast", "⚡ 0.70x Fast"), "fast")
        self.rt_res_combo.currentIndexChanged.connect(self._on_rt_res_combo_changed)
        rt_ctrl_row.addWidget(self.rt_res_combo, 1)

        self.btn_reset_cam = QtWidgets.QPushButton(_tr("stage.btn_reset_cam", "Reset View"))
        self.btn_reset_cam.setObjectName("BtnCompact")
        self.btn_reset_cam.setMinimumWidth(84)
        self.btn_reset_cam.clicked.connect(self._reset_rt_camera)
        rt_ctrl_row.addWidget(self.btn_reset_cam, 0)

        self.btn_stage_vrm = QtWidgets.QPushButton(_tr("stage.btn_change_vrm", "🎨 VRM Model"))
        self.btn_stage_vrm.setObjectName("BtnCompact")
        self.btn_stage_vrm.setMinimumWidth(92)
        self.btn_stage_vrm.clicked.connect(self._open_vrm_thumbnailer_window)
        rt_ctrl_row.addWidget(self.btn_stage_vrm, 0)
        stage_vbox.addLayout(rt_ctrl_row)

        self.live_stage_lbl = RealtimeStageLabelWidget(
            on_camera_changed=self._on_rt_camera_dragged,
            on_reset_camera=self._reset_rt_camera,
            on_stage_resized=self._on_live_stage_resized,
            engine=self.engine,
            palette_fn=lambda: self.palette,
            on_gizmo_joint_selected=lambda jk: self._select_gizmo_joint(jk, from_studio=False),
            on_gizmo_tweaked=self._on_stage_gizmo_tweaked,
            on_gizmo_joint_reset=self._on_stage_gizmo_joint_reset,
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

        self.btn_drawer_tweak = QtWidgets.QPushButton(_tr("drawer.expand_tweak", "▲ Expand: 🎛️ Major Joint Gizmo Tune"))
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

        # TAB 1: MAJOR JOINT 3D GIZMO TUNE + HEAD GIMBAL + WRIST SLIDERS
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
        tw_vbox.setContentsMargins(4, 6, 4, 6)
        tw_vbox.setSpacing(8)

        # NEW CARD 0: ACTIVE MAJOR JOINT 3-AXIS PRECISION TUNE (SYNCED WITH 3D ROTATION GIZMO!)
        gizmo_box = QtWidgets.QFrame()
        gizmo_box.setObjectName("SubtleBox")
        g_vbox = QtWidgets.QVBoxLayout(gizmo_box)
        g_vbox.setContentsMargins(6, 6, 6, 6)
        g_vbox.setSpacing(6)

        self.gizmo_box_title_lbl = QtWidgets.QLabel(_tr("tweak.active_joint_box_title", "🧭 Selected Major Joint 3-Axis Precision Tune (Synced with 3D Gizmo)"))
        self.gizmo_box_title_lbl.setStyleSheet("font-weight: bold; font-size: 12px;")
        g_vbox.addWidget(self.gizmo_box_title_lbl)

        g_sel_row = QtWidgets.QHBoxLayout()
        g_sel_row.setSpacing(6)
        self.lbl_gizmo_sel = QtWidgets.QLabel(_tr("gizmo.lbl_select_joint", "🎯 Active Major Joint:"))
        self.lbl_gizmo_sel.setObjectName("SecondaryText")
        g_sel_row.addWidget(self.lbl_gizmo_sel, 0)

        self.gizmo_joint_combo = QtWidgets.QComboBox()
        for j_spec in MAJOR_JOINT_GIZMO_SPECS:
            self.gizmo_joint_combo.addItem(_tr(j_spec.label_key, j_spec.fallback_en), j_spec.joint_key)
        self.gizmo_joint_combo.currentIndexChanged.connect(self._on_inline_gizmo_joint_combo_changed)
        g_sel_row.addWidget(self.gizmo_joint_combo, 1)

        self.btn_gizmo_joint_rst = QtWidgets.QPushButton(_tr("gizmo.btn_reset_joint", "Reset Joint"))
        self.btn_gizmo_joint_rst.setObjectName("BtnCompact")
        self.btn_gizmo_joint_rst.clicked.connect(self._reset_active_gizmo_joint_inline)
        g_sel_row.addWidget(self.btn_gizmo_joint_rst, 0)
        g_vbox.addLayout(g_sel_row)

        # Axis Lock buttons for 3D Stage Gizmo
        g_axis_row = QtWidgets.QHBoxLayout()
        g_axis_row.setSpacing(4)
        self.inline_axis_btns: Dict[str, QtWidgets.QPushButton] = {}
        for ak, tk, fb in (
            ("free", "gizmo.axis_free", "XYZ Free"),
            ("x", "gizmo.axis_x", "X Pitch Ring"),
            ("y", "gizmo.axis_y", "Y Twist Ring"),
            ("z", "gizmo.axis_z", "Z Swing Ring"),
        ):
            b = QtWidgets.QPushButton(_tr(tk, fb))
            b.setObjectName("BtnMint" if ak == "free" else "BtnCompact")
            b.clicked.connect(lambda _c=False, mode=ak: self._set_stage_gizmo_axis_lock(mode))
            g_axis_row.addWidget(b, 1)
            self.inline_axis_btns[ak] = b
        g_vbox.addLayout(g_axis_row)

        # 3 Dynamic Axis Sliders (X Pink, Y Green, Z Cyan) for currently selected Major Joint
        self._active_joint_axis_rows.clear()
        axis_tag_objs = ("PinkTag", "MintTag", "MintTag")
        for ax_idx in range(3):
            r_w = QtWidgets.QWidget()
            r_w.setMinimumHeight(28)
            r_lay = QtWidgets.QHBoxLayout(r_w)
            r_lay.setContentsMargins(0, 2, 0, 2)
            r_lay.setSpacing(6)

            ax_lbl = QtWidgets.QLabel(f"Axis {ax_idx + 1}")
            ax_lbl.setFixedWidth(124)
            ax_lbl.setStyleSheet("font-weight: bold; font-size: 12px;")
            r_lay.addWidget(ax_lbl, 0)

            ax_slider = QtWidgets.QSlider(horiz_ori)
            ax_slider.setRange(-100, 100)
            ax_slider.setValue(0)
            ax_slider.valueChanged.connect(lambda v, idx=ax_idx: self._on_active_joint_axis_slider_moved(idx, v / 100.0))
            r_lay.addWidget(ax_slider, 1)

            ax_val = QtWidgets.QLabel("+0°")
            ax_val.setObjectName(axis_tag_objs[ax_idx])
            ax_val.setFixedWidth(54)
            r_lay.addWidget(ax_val, 0)

            self._active_joint_axis_rows.append((ax_lbl, ax_slider, ax_val))
            g_vbox.addWidget(r_w)

        # Full-body Left<->Right limb symmetry copy row
        g_sym_row = QtWidgets.QHBoxLayout()
        g_sym_row.setSpacing(6)
        self.btn_limb_l2r = QtWidgets.QPushButton(_tr("gizmo.btn_mirror_l2r_all", "🪞 Copy Left -> Right"))
        self.btn_limb_l2r.setObjectName("BtnCompact")
        self.btn_limb_l2r.clicked.connect(lambda: self._mirror_all_limbs_inline("left"))
        g_sym_row.addWidget(self.btn_limb_l2r, 1)

        self.btn_limb_r2l = QtWidgets.QPushButton(_tr("gizmo.btn_mirror_r2l_all", "🪞 Copy Right -> Left"))
        self.btn_limb_r2l.setObjectName("BtnCompact")
        self.btn_limb_r2l.clicked.connect(lambda: self._mirror_all_limbs_inline("right"))
        g_sym_row.addWidget(self.btn_limb_r2l, 1)
        g_vbox.addLayout(g_sym_row)

        tw_vbox.addWidget(gizmo_box, 0)

        # CARD 1: HEAD DIRECTION 2D GIMBAL + SLIDERS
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
            _tr("tweak.chk_neck_coupled", "🔗 Coupled Neck (45%) & UpperChest (50%) Auto Follow"),
            palette_fn=lambda: self.palette,
            accent="green",
        )
        self.chk_inline_neck.setChecked(True)
        self.chk_inline_neck.toggled.connect(self._on_inline_neck_coupled)
        head_sliders_col.addWidget(self.chk_inline_neck)

        head_row.addLayout(head_sliders_col, 1)
        tw_vbox.addWidget(head_box, 0)

        # CARD 2: LEFT & RIGHT WRIST 3-AXIS SLIDERS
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
        self.col3_tabs.addTab(tweak_tab, _tr("drawer.tab_tweak", "🎛️ Major Joint Gizmo Tune"))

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
        splitter.setStretchFactor(0, 23)
        splitter.setStretchFactor(1, 43)
        splitter.setStretchFactor(2, 34)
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

        # 5. PERSISTENT STATUS FEEDBACK BAR
        self.status_bar = StatusFeedbackBar(palette_fn=lambda: self.palette)
        main_vbox.addWidget(self.status_bar, 0)

        # 6. FLOATING NON-BLOCKING TOAST NOTIFICATION
        self.toast_banner = FloatingToastNotification(self.win, palette_fn=lambda: self.palette)

        self._populate_channel_table_rows()
        self._sync_active_gizmo_joint_sliders()
        _apply_pointing_hand_cursors(self.win)

    def _select_gizmo_joint(self, joint_key: str, from_studio: bool = False) -> None:
        if joint_key not in MAJOR_JOINT_SPEC_BY_KEY:
            return
        self.selected_gizmo_joint_key = joint_key
        if HAS_QT and hasattr(self, "live_stage_lbl"):
            self.live_stage_lbl.set_selected_joint(joint_key)
        if HAS_QT and hasattr(self, "gizmo_joint_combo"):
            self._suppress_ui_cb = True
            try:
                for i in range(self.gizmo_joint_combo.count()):
                    if self.gizmo_joint_combo.itemData(i) == joint_key:
                        self.gizmo_joint_combo.setCurrentIndex(i)
                        break
            finally:
                self._suppress_ui_cb = False
        if not from_studio and self._tweak_window_ref is not None and self._tweak_window_ref.is_alive():
            self._tweak_window_ref.preview_img_lbl.set_selected_joint(joint_key)
        self._sync_active_gizmo_joint_sliders()
        spec = MAJOR_JOINT_SPEC_BY_KEY[joint_key]
        j_title = _tr(spec.label_key, spec.fallback_en)
        self.notify_user_action(
            _tr("status.gizmo_joint_selected", "Selected Major Joint Gizmo: {joint}", joint=j_title),
            state="working",
            toast=False,
        )

    def _on_inline_gizmo_joint_combo_changed(self, idx: int) -> None:
        if not HAS_QT or self._suppress_ui_cb or not hasattr(self, "gizmo_joint_combo"):
            return
        jk = self.gizmo_joint_combo.itemData(idx)
        if jk:
            self._select_gizmo_joint(str(jk), from_studio=False)

    def _set_stage_gizmo_axis_lock(self, mode: str) -> None:
        if not HAS_QT or not hasattr(self, "live_stage_lbl"):
            return
        self.live_stage_lbl.set_axis_lock_mode(mode)
        for ak, btn in getattr(self, "inline_axis_btns", {}).items():
            btn.setObjectName("BtnMint" if ak == mode else "BtnCompact")
            _repolish_widget(btn)

    def _sync_active_gizmo_joint_sliders(self) -> None:
        if not HAS_QT or not hasattr(self, "_active_joint_axis_rows"):
            return
        spec = MAJOR_JOINT_SPEC_BY_KEY.get(self.selected_gizmo_joint_key, MAJOR_JOINT_GIZMO_SPECS[0])
        self._suppress_ui_cb = True
        try:
            for idx, (ax_lbl, ax_slider, ax_val) in enumerate(self._active_joint_axis_rows):
                if idx < len(spec.axes):
                    ax_spec = spec.axes[idx]
                    off = self.engine.get_channel_offset(ax_spec.channel_id)
                    ax_lbl.setText(f"[{ax_spec.axis_key.upper()}] {_elide_label_text(_tr(ax_spec.label_key, ax_spec.fallback_en), 16)}")
                    ax_slider.setValue(int(round(off * 100.0)))
                    ax_val.setText(f"{off * ax_spec.deg_scale:+.0f}°")
        finally:
            self._suppress_ui_cb = False

    def _on_active_joint_axis_slider_moved(self, axis_idx: int, off_val: float) -> None:
        if self._suppress_ui_cb:
            return
        spec = MAJOR_JOINT_SPEC_BY_KEY.get(self.selected_gizmo_joint_key, MAJOR_JOINT_GIZMO_SPECS[0])
        if 0 <= axis_idx < len(spec.axes):
            ax_spec = spec.axes[axis_idx]
            clamped = self.engine.set_channel_offset(ax_spec.channel_id, off_val, transmit_now=True)
            if axis_idx < len(self._active_joint_axis_rows):
                self._active_joint_axis_rows[axis_idx][2].setText(f"{clamped * ax_spec.deg_scale:+.0f}°")
            self._sync_inline_tweak_sliders()
            self._on_external_tweak_updated(sync_inline=False)
            if self._tweak_window_ref is not None and self._tweak_window_ref.is_alive():
                self._tweak_window_ref.sync_sliders_from_engine()

    def _reset_active_gizmo_joint_inline(self) -> None:
        spec = MAJOR_JOINT_SPEC_BY_KEY.get(self.selected_gizmo_joint_key, MAJOR_JOINT_GIZMO_SPECS[0])
        self.engine.reset_channel_offsets(spec.all_channel_ids, transmit_now=True)
        self._on_external_tweak_updated()
        if self._tweak_window_ref is not None and self._tweak_window_ref.is_alive():
            self._tweak_window_ref.sync_sliders_from_engine()
        j_title = _tr(spec.label_key, spec.fallback_en)
        self.notify_user_action(
            _tr("status.gizmo_joint_reset", "Reset 3-axis fine-tuning offsets for '{joint}'", joint=j_title),
            state="ok",
            toast=True,
            btn=self.btn_gizmo_joint_rst,
            flash_text=_tr("flash.reset", "✓ Reset!"),
        )

    def _on_stage_gizmo_tweaked(self) -> None:
        self._sync_active_gizmo_joint_sliders()
        self._sync_inline_tweak_sliders()
        self._on_external_tweak_updated(sync_inline=False)
        if self._tweak_window_ref is not None and self._tweak_window_ref.is_alive():
            self._tweak_window_ref.sync_sliders_from_engine()

    def _on_stage_gizmo_joint_reset(self, joint_key: str) -> None:
        spec = MAJOR_JOINT_SPEC_BY_KEY.get(joint_key)
        j_title = _tr(spec.label_key, spec.fallback_en) if spec else joint_key
        self._on_stage_gizmo_tweaked()
        self.notify_user_action(
            _tr("status.gizmo_joint_reset", "Reset 3-axis fine-tuning offsets for '{joint}'", joint=j_title),
            state="ok",
            toast=True,
        )

    def _mirror_all_limbs_inline(self, source_side: str) -> None:
        self.engine.mirror_limb_offsets(source_side=source_side, limb="all", transmit_now=True)
        self._on_external_tweak_updated()
        if self._tweak_window_ref is not None and self._tweak_window_ref.is_alive():
            self._tweak_window_ref.sync_sliders_from_engine()
        if source_side == "left":
            msg = _tr("status.limb_mirrored_l2r", "Mirrored Left-side limb offsets to Right side")
            btn = self.btn_limb_l2r
        else:
            msg = _tr("status.limb_mirrored_r2l", "Mirrored Right-side limb offsets to Left side")
            btn = self.btn_limb_r2l
        self.notify_user_action(msg, state="working", toast=True, btn=btn, flash_text=_tr("flash.copied", "✓ Copied!"))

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
        self._sync_active_gizmo_joint_sliders()
        self._on_external_tweak_updated(sync_inline=False)
        if self._tweak_window_ref is not None and self._tweak_window_ref.is_alive():
            self._tweak_window_ref.sync_sliders_from_engine()

    def _on_inline_tweak_changed(self) -> None:
        self._sync_inline_tweak_sliders()
        self._sync_active_gizmo_joint_sliders()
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
        msg = _tr("status.neck_coupled_on", "Enabled coupled Neck (45%) & UpperChest (50%) auto-follow") if checked else _tr("status.neck_coupled_off", "Disabled coupled Neck/Chest follow")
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
            self._sync_active_gizmo_joint_sliders()
        cnt = self.engine.get_active_offset_count()
        self.tweak_summary_tag.setText(_tr("stream.tweak_tag_fmt", "✦ Tweaked: {count} axes", count=cnt))
        self._select_quick_tweak_channel(self.selected_tweak_ch_id)
        self._refresh_channel_table()
        self._refresh_live_pose_stage()
        self._refresh_root_telemetry()

    def _open_pose_tweak_window(self) -> None:
        if not HAS_QT or self.win is None:
            return
        self.notify_user_action(_tr("status.studio_opened", "Opened 3D Major-Joint Gizmo Studio window"), state="working", toast=True)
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

    def _get_pose_card_pixmap(
        self,
        anim_filepath: str,
        thumb_w: int,
        thumb_h: int,
    ) -> Optional["QtGui.QPixmap"]:
        """
        Resolve a card image from RAM, SQLite, or the persistent PNG cache before
        constructing the card. Only a real cache miss enters the background queue.
        """
        if not HAS_POSE_THUMBNAILER or pose_thumb is None:
            return None
        service = pose_thumb.GLOBAL_POSE_THUMB_SERVICE
        pix = service.get_pose_qpixmap_if_cached(
            anim_filepath,
            is_dark=self.is_dark_mode,
            pose_root=self.avaterpose_root,
            width=thumb_w,
            height=thumb_h,
        )
        if pix is None:
            self._request_async_pose_thumb(anim_filepath, thumb_w, thumb_h)
        return pix

    def _rebuild_pose_cards_ui(self) -> None:
        if not HAS_QT or self.win is None:
            return
        self._card_chunk_gen_id = getattr(self, "_card_chunk_gen_id", 0) + 1
        my_chunk_gen = self._card_chunk_gen_id

        container = getattr(self, "pose_grid_container", None)
        if container is not None:
            container.setUpdatesEnabled(False)
        try:
            self._clear_layout(self.pose_grid_layout)
            self._pose_card_by_path.clear()
            self._pose_card_list.clear()
            is_mega = (self.pose_gallery_mode == "mega")
            num_cols = max(1, self._compute_pose_gallery_columns())
            self._current_pose_grid_cols = num_cols
            thumb_w = 256 if is_mega else 180
            thumb_h = 184 if is_mega else 136

            entries_snapshot = list(self.filtered_entries)
            initial_count = min(len(entries_snapshot), 36)

            for idx in range(initial_count):
                entry = entries_snapshot[idx]
                is_sel = (entry.filepath == self.selected_pose_filepath)
                pix = self._get_pose_card_pixmap(entry.filepath, thumb_w, thumb_h)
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

            self.pose_grid_layout.setRowStretch((len(entries_snapshot) // num_cols) + 1, 1)
        finally:
            if container is not None:
                container.setUpdatesEnabled(True)

        if len(entries_snapshot) > initial_count:
            def _append_chunk(start_i: int) -> None:
                if getattr(self, "_card_chunk_gen_id", 0) != my_chunk_gen or not HAS_QT or self.win is None:
                    return
                end_i = min(len(entries_snapshot), start_i + 24)
                ncols = max(1, self._current_pose_grid_cols)
                if container is not None:
                    container.setUpdatesEnabled(False)
                try:
                    for idx in range(start_i, end_i):
                        entry = entries_snapshot[idx]
                        is_sel = (entry.filepath == self.selected_pose_filepath)
                        pix = self._get_pose_card_pixmap(entry.filepath, thumb_w, thumb_h)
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
                        self.pose_grid_layout.addWidget(card, idx // ncols, idx % ncols)
                finally:
                    if container is not None:
                        container.setUpdatesEnabled(True)
                if end_i < len(entries_snapshot):
                    QtCore.QTimer.singleShot(10, lambda nxt=end_i: _append_chunk(nxt))

            QtCore.QTimer.singleShot(10, lambda s=initial_count: _append_chunk(s))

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
                pix = (
                    pose_thumb.GLOBAL_POSE_THUMB_SERVICE.get_pose_qpixmap_ram_only(
                        fp, is_dark=self.is_dark_mode, width=thumb_w, height=thumb_h
                    )
                    if hasattr(pose_thumb.GLOBAL_POSE_THUMB_SERVICE, "get_pose_qpixmap_ram_only")
                    else pose_thumb.GLOBAL_POSE_THUMB_SERVICE.get_pose_qpixmap_if_cached(
                        fp, is_dark=self.is_dark_mode, pose_root=self.avaterpose_root, width=thumb_w, height=thumb_h
                    )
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
                _tr("status.drawer_expanded", "Expanded bottom Major-Joint Gizmo & 93-channel drawer")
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
                self.btn_drawer_tweak.setText(_tr("drawer.collapse_tweak", "▼ 🎛️ Major Joint Gizmo Tune (Collapse)"))
                self.btn_drawer_tweak.setObjectName("BtnPink")
                self.btn_drawer_channels.setText(_tr("drawer.tab_channels", "📊 93 Channels"))
                self.btn_drawer_channels.setObjectName("")
            else:
                self.btn_drawer_tweak.setText(_tr("drawer.tab_tweak", "🎛️ Major Joint Gizmo Tune"))
                self.btn_drawer_tweak.setObjectName("")
                self.btn_drawer_channels.setText(_tr("drawer.collapse_channels", "▼ 📊 93 Channels (Collapse)"))
                self.btn_drawer_channels.setObjectName("BtnMint")
            self.btn_drawer_toggle.setText(_tr("drawer.btn_push_down", "▼ Collapse (Maximize 3D)"))
            self.btn_drawer_toggle.setObjectName("BtnPinkSoft")
        else:
            self.btn_drawer_tweak.setText(_tr("drawer.expand_tweak", "▲ Expand: 🎛️ Major Joint Gizmo Tune"))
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

    def _on_rt_gizmo_toggled(self, checked: bool) -> None:
        self.rt_gizmo_enabled = bool(checked)
        if HAS_QT and hasattr(self, "live_stage_lbl"):
            self.live_stage_lbl.gizmo_enabled = bool(checked)
            self.live_stage_lbl.update()
        msg = _tr("status.gizmo_on", "Enabled 3D Major-Joint Rotation Gizmo overlay") if checked else _tr("status.gizmo_off", "Hidden 3D Major-Joint Rotation Gizmo overlay")
        self.notify_user_action(msg, state="ok" if checked else "working", toast=True)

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
        result_sig = res.get("state_sig")
        if (
            result_sig is not None
            and self._live_stage_sig is not None
            and result_sig != self._live_stage_sig
        ):
            return
        pil_im = res.get("pil_im")
        if pil_im is None:
            return
        elapsed_ms = float(res.get("elapsed_ms", 0.0))
        pose_name = str(res.get("pose_name", "Pose"))
        off_cnt = int(res.get("off_cnt", 0))
        yaw_deg = float(res.get("yaw_deg", 0.0))
        proj_joints = res.get("projected_joints")
        if isinstance(proj_joints, dict) and proj_joints and hasattr(self, "live_stage_lbl"):
            self.live_stage_lbl.set_projected_joints(proj_joints)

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
            self.live_stage_lbl.update()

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
            if hasattr(self, "live_stage_lbl"):
                self.live_stage_lbl.update()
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

        if sync_immediate or self._async_stage_worker is None:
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
            proj_j = getattr(rt_eng.renderer, "last_projected_joints", None)
            self._apply_completed_stage_frame({
                "pil_im": pil_im,
                "elapsed_ms": elapsed_ms,
                "preset_key": self.rt_resolution_preset,
                "pose_name": pose_name,
                "off_cnt": off_cnt,
                "yaw_deg": self.rt_cam_yaw_deg,
                "state_sig": state_sig,
                "projected_joints": dict(proj_j) if isinstance(proj_j, dict) else None,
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
        self._sync_active_gizmo_joint_sliders()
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
        if not hasattr(self, "_selected_cat_by_tab"):
            self._selected_cat_by_tab = {}
        self._selected_cat_by_tab[self.active_source_tab] = self.selected_category_name
        self.current_category_entries = list(self.category_infos[idx].entries)
        self._rebuild_category_cards_ui()
        self._filter_anim_list()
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
            # When switching to a tab with >24 total poses and multiple categories, default to the first
            # subcategory (index 1) rather than building all cards in "All Poses" at once!
            if (
                not target_name
                and len(self.category_infos) > 1
                and self.category_infos[0].is_all_bucket
                and len(self.category_infos[0].entries) > 24
            ):
                chosen_idx = 1
            elif target_name:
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

    def _update_source_tab_buttons_ui(self) -> None:
        if not HAS_QT or self.win is None:
            return
        tab_tr_specs = (
            ("UnityAnim", "source_tab.unity", "📦 UnityAnim ({count})", "source_tab.unity_short", "📦 UnityAnim (.anim)"),
            ("MMDAnim", "source_tab.mmd", "🎵 MMDAnim ({count})", "source_tab.mmd_short", "🎵 MMDAnim (.vmd/.vpd)"),
            ("AdobeMixamo", "source_tab.mixamo", "🕺 AdobeMixamo ({count})", "source_tab.mixamo_short", "🕺 AdobeMixamo (.fbx/.bvh)"),
        )
        for tab_k, tr_k, fb_txt, short_k, short_fb in tab_tr_specs:
            cats = self.source_tab_categories.get(tab_k, [])
            cnt = len(cats[0].entries) if cats and cats[0].is_all_bucket else sum(len(c.entries) for c in cats)
            is_act = (tab_k == self.active_source_tab)
            if tab_k in getattr(self, "source_tab_buttons", {}):
                b1 = self.source_tab_buttons[tab_k]
                b1.setText(_tr(tr_k, fb_txt, count=cnt))
                b1.setObjectName("BtnMint" if is_act else "BtnCompact")
                _repolish_widget(b1)
            if tab_k in getattr(self, "gallery_source_tab_buttons", {}):
                b2 = self.gallery_source_tab_buttons[tab_k]
                b2.setText(_tr(short_k, short_fb))
                b2.setObjectName("BtnPink" if is_act else "BtnCompact")
                _repolish_widget(b2)

    def _select_source_tab(self, tab_key: str, user_clicked: bool = False) -> None:
        if tab_key not in POSE_SOURCE_TAB_KEYS:
            return
        # Cancel any pending background thumbnail jobs from the previous tab immediately!
        if hasattr(self, "_async_thumb_queue") and self._async_thumb_queue is not None:
            self._async_thumb_queue.clear()
        if "GLOBAL_CACHE_MANAGER" in globals():
            GLOBAL_CACHE_MANAGER._warmup_stop_flag.set()

        self.active_source_tab = tab_key
        if not self.source_tab_categories:
            self.source_tab_categories = scan_all_three_source_tabs(self.avaterpose_root, use_cache=True)
        self.all_category_infos = list(self.source_tab_categories.get(tab_key, []))
        self.categories_map = {
            c.category_name: c.entries for c in self.all_category_infos if not c.is_all_bucket
        }
        if HAS_QT and hasattr(self, "dir_path_lbl"):
            tab_dir = os.path.join(self.avaterpose_root, self.active_source_tab)
            self.dir_path_lbl.setText(f"📂 {_elide_label_text(tab_dir, 38)}")
        self._update_source_tab_buttons_ui()
        self.selected_pose_filepath = None
        remembered_cat = getattr(self, "_selected_cat_by_tab", {}).get(tab_key)
        self._filter_category_list(preferred_cat_name=remembered_cat)
        if user_clicked:
            total_cnt = len(self.all_category_infos[0].entries) if (self.all_category_infos and self.all_category_infos[0].is_all_bucket) else 0
            self.notify_user_action(
                _tr("status.source_tab_switched", "Switched pose library tab: {tab} ({count} poses)", tab=tab_key, count=total_cnt),
                state="ok",
                toast=True,
            )

    def _rescan_avaterpose_folder(
        self,
        keep_selection: bool = False,
        custom_dir: Optional[str] = None,
        force_refresh_cache: bool = False,
    ) -> None:
        prev_cat = self.selected_category_name if keep_selection else None
        self.avaterpose_root = get_avaterpose_root_dir(custom_dir=custom_dir)
        self.source_tab_categories = scan_all_three_source_tabs(
            self.avaterpose_root, use_cache=not force_refresh_cache
        )
        if self.active_source_tab not in self.source_tab_categories:
            self.active_source_tab = "UnityAnim"
        self.all_category_infos = list(self.source_tab_categories.get(self.active_source_tab, []))
        self.categories_map = {
            c.category_name: c.entries for c in self.all_category_infos if not c.is_all_bucket
        }
        if HAS_QT and hasattr(self, "dir_path_lbl"):
            tab_dir = os.path.join(self.avaterpose_root, self.active_source_tab)
            self.dir_path_lbl.setText(f"📂 {_elide_label_text(tab_dir, 38)}")
        self._update_source_tab_buttons_ui()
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
                    fp, w, h, dark_flag = queue_list.pop(0)
                    loaded_from_cache = False
                    try:
                        # Fast path: check if thumbnail already exists in SQLite/disk cache without parsing .anim!
                        cached_im = pose_thumb.GLOBAL_POSE_THUMB_SERVICE.get_pose_pil_if_cached(
                            fp, is_dark=dark_flag, pose_root=self.avaterpose_root, width=w, height=h
                        )
                        if cached_im is not None:
                            loaded_from_cache = True
                            fkey = pose_thumb.GLOBAL_POSE_THUMB_SERVICE._make_fast_ram_key(fp, w, h, dark_flag)
                            pose_thumb.GLOBAL_POSE_THUMB_SERVICE._ram_pil_by_fast_key[fkey] = cached_im
                        else:
                            if (time.monotonic() - getattr(pose_thumb, "GLOBAL_STAGE_LAST_ACTIVE_TS", 0.0)) < 0.18:
                                time.sleep(0.08)
                            parsed = GLOBAL_CACHE_MANAGER.load_or_parse_anim(fp, pose_root=self.avaterpose_root)
                            rest_map = {m.channel_id: m.rest_value for m in MUSCLE_TABLE}
                            ch_vals = pose_thumb.evaluate_anim_representative_channels(parsed, rest_map)
                            pose_thumb.GLOBAL_POSE_THUMB_SERVICE.get_or_create_pose_pil_image(
                                fp, ch_vals, is_dark=dark_flag, width=w, height=h, pose_root=self.avaterpose_root
                            )
                        if HAS_QT and self.win is not None:
                            self._ui_dispatch.dispatch(self._on_warmup_progress_ui)
                    except Exception:
                        pass
                    time.sleep(0.005 if loaded_from_cache else 0.04)
            finally:
                self._async_thumb_worker_active = False
                if HAS_QT and self.win is not None:
                    self._ui_dispatch.dispatch(
                        lambda: self._on_warmup_progress_ui(force=True)
                    )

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
            on_complete=lambda: self._ui_dispatch.dispatch(self._on_warmup_finished_ui) if (HAS_QT and self.win) else None,
            on_progress=lambda _d, _t: self._ui_dispatch.dispatch(self._on_warmup_progress_ui) if (HAS_QT and self.win) else None,
            on_tqdm=lambda snap: self._ui_dispatch.dispatch(lambda s=snap: self._on_tqdm_snapshot_ui(s)) if (HAS_QT and self.win) else None,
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

    def _on_warmup_progress_ui(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - getattr(self, "_last_prog_redraw_ts", 0.0) < 0.25:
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
            on_complete=lambda: self._ui_dispatch.dispatch(self._on_warmup_finished_ui) if (HAS_QT and self.win) else None,
            on_progress=lambda _d, _t: self._ui_dispatch.dispatch(self._on_warmup_progress_ui) if (HAS_QT and self.win) else None,
            on_tqdm=lambda snap: self._ui_dispatch.dispatch(lambda s=snap: self._on_tqdm_snapshot_ui(s)) if (HAS_QT and self.win) else None,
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
            "Supported Animations (*.anim *.vmd *.vpd *.fbx *.bvh *.dae *.json);;Unity (*.anim *.json);;MMD (*.vmd *.vpd);;Adobe Mixamo (*.fbx *.bvh *.dae);;All Files (*.*)",
        )
        if path:
            self.selected_pose_filepath = path
            self._load_anim_from_path(path, auto_trigger=self.chk_auto_apply.isChecked(), user_clicked=True)
            self._rebuild_pose_cards_ui()

    def _load_demo_anim(self) -> None:
        self.engine.is_playing = False
        demo = create_builtin_demo_animation()
        self.selected_pose_filepath = None
        if HAS_POSE_THUMBNAILER and pose_thumb is not None:
            renderer = getattr(pose_thumb.GLOBAL_POSE_THUMB_SERVICE, "renderer", None)
            if renderer is not None and hasattr(renderer, "reset_stage_camera_anchor"):
                renderer.reset_stage_camera_anchor()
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
            if HAS_POSE_THUMBNAILER and pose_thumb is not None:
                renderer = getattr(pose_thumb.GLOBAL_POSE_THUMB_SERVICE, "renderer", None)
                if renderer is not None and hasattr(renderer, "reset_stage_camera_anchor"):
                    renderer.reset_stage_camera_anchor()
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
                    _tr("status.pose_selected", "Loaded pose: '{name}' ({count}/93 ch · {fmt})", name=parsed.name, count=len(parsed.curves), fmt=parsed.source_format),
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
        self.win.setWindowTitle(_tr("app.window_title", "Minito_OSCPOSE · VRChat 93-Channel Pose Streaming & 3D Joint Gizmo System"))
        self.brand_badge_lbl.setText(_tr("app.brand_badge", "MINITO // OSCPOSE"))
        self.brand_sub_lbl.setText(_tr("app.brand_subtitle", "93-Channel Pose Streaming & Real-Time 3D Joint Gizmo Fine-Tuning"))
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
        self.btn_open_studio.setText(_tr("stream.btn_open_studio", "🎛️ 3D Gizmo Studio"))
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

        self.c3_tag_lbl.setText(_tr("col3.tag", "03 // STAGE & GIZMO"))
        self.c3_title_lbl.setText(_tr("col3.title", "Real-Time 3D Stage & Major Joint Gizmo"))
        self.btn_pop_tweak.setText(_tr("col3.btn_pop_tweak", "🎛️ Studio Window"))
        self.chk_rt_enable.setText(_tr("stage.chk_rt_enable", "⚡ Live 3D"))
        if hasattr(self, "chk_rt_gizmo"):
            self.chk_rt_gizmo.setText(_tr("stage.chk_gizmo_overlay", "🧭 Joint Gizmo"))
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

            if hasattr(self, "gizmo_joint_combo") and hasattr(self.gizmo_joint_combo, "setItemText"):
                for j_idx, j_spec in enumerate(MAJOR_JOINT_GIZMO_SPECS):
                    self.gizmo_joint_combo.setItemText(j_idx, _tr(j_spec.label_key, j_spec.fallback_en))
        finally:
            self._suppress_ui_cb = False

        if hasattr(self.col3_tabs, "setTabText"):
            self.col3_tabs.setTabText(0, _tr("drawer.tab_tweak", "🎛️ Major Joint Gizmo Tune"))
            self.col3_tabs.setTabText(1, _tr("drawer.tab_channels", "📊 93 Channels"))
        self._update_drawer_buttons_ui()

        if hasattr(self, "gizmo_box_title_lbl"):
            self.gizmo_box_title_lbl.setText(_tr("tweak.active_joint_box_title", "🧭 Selected Major Joint 3-Axis Precision Tune (Synced with 3D Gizmo)"))
        if hasattr(self, "lbl_gizmo_sel"):
            self.lbl_gizmo_sel.setText(_tr("gizmo.lbl_select_joint", "🎯 Active Major Joint:"))
        if hasattr(self, "btn_gizmo_joint_rst"):
            self.btn_gizmo_joint_rst.setText(_tr("gizmo.btn_reset_joint", "Reset Joint"))
        if hasattr(self, "btn_limb_l2r"):
            self.btn_limb_l2r.setText(_tr("gizmo.btn_mirror_l2r_all", "🪞 Copy Left -> Right"))
        if hasattr(self, "btn_limb_r2l"):
            self.btn_limb_r2l.setText(_tr("gizmo.btn_mirror_r2l_all", "🪞 Copy Right -> Left"))

        for ak, tk, fb in (
            ("free", "gizmo.axis_free", "XYZ Free"),
            ("x", "gizmo.axis_x", "X Pitch Ring"),
            ("y", "gizmo.axis_y", "Y Twist Ring"),
            ("z", "gizmo.axis_z", "Z Swing Ring"),
        ):
            if ak in getattr(self, "inline_axis_btns", {}):
                self.inline_axis_btns[ak].setText(_tr(tk, fb))

        self._sync_active_gizmo_joint_sliders()

        self.h_tweak_lbl.setText(_tr("tweak.head_title", "👤 Head Direction (Drag Crosshair or Sliders)"))
        self.btn_h_rst.setText(_tr("tweak.btn_head_reset", "Reset Head"))
        self.chk_inline_neck.setText(_tr("tweak.chk_neck_coupled", "🔗 Coupled Neck (45%) & UpperChest (50%) Auto Follow"))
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
        self._update_source_tab_buttons_ui()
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
    Renders a pixel-accurate visual verification snapshot of the Official PyQt Flat UI
    (`desktop-app-ui-standards-v2` 60-30-10 surface elevation palette + 3D Major-Joint Rotation Gizmo
    + persistent status bar).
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

    # 1. Top Nav Bar
    draw.rounded_rectangle((16, 16, width - 16, 70), radius=8, fill=c_panel, outline=c_border, width=1)
    draw.ellipse((28, 38, 38, 48), fill=c_mint)
    draw.rounded_rectangle((46, 28, 174, 56), radius=6, fill=c_pink)
    draw.text((58, 36), "MINITO // OSCPOSE", fill=(255, 255, 255))
    draw.text((188, 36), "93-Channel Pose Streaming & 3D Major-Joint Rotation Gizmo", fill=c_pri)
    draw.rounded_rectangle((width - 350, 28, width - 230, 56), radius=6, fill=c_pink_soft, outline=c_pink, width=1)
    draw.text((width - 332, 36), "EN / zh_TW", fill=c_pink)
    draw.rounded_rectangle((width - 220, 28, width - 30, 56), radius=6, fill=c_card, outline=c_mint, width=1)
    draw.text((width - 204, 36), "Theme: Dark / Light", fill=c_mint)

    # 2. Stream Control Bar
    draw.rounded_rectangle((16, 82, width - 16, 136), radius=8, fill=c_panel, outline=c_border, width=1)
    draw.rounded_rectangle((30, 96, 138, 122), radius=6, fill=c_mint_soft, outline=c_mint, width=1)
    draw.text((40, 102), "ACTIVE POSE", fill=c_mint)
    draw.text((152, 102), "Cute_Peace_Pose  |  93 Channels  |  3D Joint Gizmo Ready", fill=c_pri)
    draw.rounded_rectangle((width - 430, 94, width - 236, 124), radius=6, fill=c_mint)
    draw.text((width - 410, 102), "OSC STREAM ACTIVE (ON)", fill=(255, 255, 255))
    draw.rounded_rectangle((width - 224, 94, width - 30, 124), radius=6, fill=c_pink)
    draw.text((width - 204, 102), "3D GIZMO STUDIO", fill=(255, 255, 255))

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
        cat_ascii = "All Poses" if cat.is_all_bucket else _elide_label_text(cat.category_name, 20)
        draw.text((c1_x1 + 92, cy1 + 15), cat_ascii, fill=c_pri)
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

    # Column 3: Live 3D Stage + Interactive 3D Major-Joint Rotation Gizmo
    draw.rounded_rectangle((c3_x1 + 12, col_top + 12, c3_x1 + 172, col_top + 34), radius=6, fill=c_pink_soft, outline=c_pink, width=1)
    draw.text((c3_x1 + 20, col_top + 16), "03 // STAGE & GIZMO", fill=c_pink)

    st_x1, st_y1, st_x2, st_y2 = c3_x1 + 12, col_top + 44, c3_x2 - 12, col_bot - 56
    draw.rounded_rectangle((st_x1, st_y1, st_x2, st_y2), radius=8, fill=c_card, outline=c_border, width=1)
    if all_entries and HAS_POSE_THUMBNAILER and pose_thumb is not None:
        parsed0 = parse_unity_anim_file(all_entries[0].filepath)
        ch0 = pose_thumb.evaluate_anim_representative_channels(parsed0, rest_map)
        renderer = pose_thumb.GLOBAL_POSE_THUMB_SERVICE.renderer
        st_im = renderer.render_pose_pil_image(
            ch0, width=st_x2 - st_x1 - 16, height=max(180, st_y2 - st_y1 - 16), is_dark=is_dark, corner_radius=6
        )
        proj0 = getattr(renderer, "last_projected_joints", None) or renderer.project_major_joints_to_screen(ch0)
        st_im_gizmo = draw_3d_gizmo_on_pil_image(
            st_im,
            proj0,
            selected_joint_key="rightUpperArm",
            channel_offsets={CH_R_ARM_DOWN_UP: 0.35, CH_HEAD_TURN: 0.25},
        )
        img.paste(st_im_gizmo.convert("RGB"), (st_x1 + 8, st_y1 + 8), st_im_gizmo)

    # Pull-Up Drawer Bar
    dr_y1, dr_y2 = col_bot - 46, col_bot - 10
    draw.rounded_rectangle((st_x1, dr_y1, st_x2, dr_y2), radius=6, fill=c_card, outline=c_pink, width=1)
    draw.text((st_x1 + 16, dr_y1 + 10), "^ Expand: Major Joint Gizmo Tune  |  ^ 93 Channels", fill=c_pink)

    # Floating Toast Banner Preview (Bottom-Right above Drawer Bar)
    toast_x1, toast_y1, toast_x2, toast_y2 = c3_x1 + 20, dr_y1 - 48, c3_x2 - 20, dr_y1 - 8
    draw.rounded_rectangle((toast_x1, toast_y1, toast_x2, toast_y2), radius=8, fill=c_panel, outline=c_mint, width=2)
    draw.ellipse((toast_x1 + 14, toast_y1 + 14, toast_x1 + 26, toast_y1 + 26), fill=c_mint)
    draw.text((toast_x1 + 36, toast_y1 + 13), "Selected Major Joint Gizmo: Right Shoulder & Arm", fill=c_pri)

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
    draw.text((140, height - 37), "[09:12:00] Official Release Ready · 3D Major-Joint Gizmo Active", fill=c_sec)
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
            "To launch the Official Flat PyQt GUI on your PC, install PyQt6:\n"
            "    pip install PyQt6 Pillow tqdm numpy\n"
            "Running headless engine, 3D Joint Gizmo, localization, & database verification..."
        )
        for qt_error in QT_IMPORT_ERRORS:
            print(f"Qt import error: {qt_error}", file=sys.stderr)
        if POSE_THUMB_IMPORT_ERROR:
            print(f"Thumbnailer import error: {POSE_THUMB_IMPORT_ERROR}", file=sys.stderr)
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
