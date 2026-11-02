#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Minito_OSCPOSE - Standalone VRM (.vrm / .glb) Pose Thumbnail Generator
======================================================================
File: `minito_pose_thumbnailer.py`
Placement:
  Place in the SAME folder as `minito_oscpose_sender.py`.
  - Can be imported and called directly by `minito_oscpose_sender.py` (and bundled together by PyInstaller).
  - Can also be launched as a standalone GUI or CLI batch tool (`python minito_pose_thumbnailer.py`).

Key Fixes for Watertight High-Poly VRM Rendering (e.g. Standard VRM):
  1. Zero Triangle Skipping (`tri_stride = 1`): Renders 100% of the VRM mesh's triangles — never skips
     every N-th triangle, completely eliminating the shattered/holes-in-mesh artifact!
  2. True Per-Pixel 64-Bit Z-Buffer (`_rasterize_triangles_watertight_zbuffer`): Interpolates per-pixel depth
     `z = w0*z0 + w1*z1 + w2*z2` across every triangle with watertight half-space edge coverage so adjacent
     triangles never have cracks and interior cavities never poke through the face.
  3. World-Space Bind Rotation Conjugation (`q_world_rest_inv * q_humanoid * q_world_rest`): Correctly maps
     all 93 Humanoid channels onto VRM bones even when Blender/Unity exported bones have non-identity local roll.
  4. Texture Alpha Cutout & MToon Support: Respects ` _MainTex` / `baseColorTexture` alpha channel so transparent
     hair cards, eyelashes, eyebrows, and hidden facial expression decals on Milfy render cleanly.
"""

import hashlib
import io
import json
import math
import os
import re
import ctypes
import shutil
import sqlite3
import struct
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

try:
    from tqdm import tqdm as _tqdm_cls
    HAS_TQDM = True
except ImportError:
    _tqdm_cls = None
    HAS_TQDM = False

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageOps
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

# Universal PyQt Bridge (Supports PyQt6, PyQt5, and PySide6 seamlessly)
QT_BINDING = None
HAS_QT = False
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


def pil_to_qimage(pil_img: "Image.Image") -> Optional["QtGui.QImage"]:
    """Converts an RGBA PIL.Image into a detached QtGui.QImage (safe across PyQt6 / PyQt5 / PySide6)."""
    if not HAS_QT or not HAS_PIL or pil_img is None:
        return None
    rgba = pil_img.convert("RGBA")
    w, h = rgba.size
    raw_bytes = rgba.tobytes("raw", "RGBA")
    fmt = (
        QtGui.QImage.Format.Format_RGBA8888
        if hasattr(QtGui.QImage, "Format") and hasattr(QtGui.QImage.Format, "Format_RGBA8888")
        else QtGui.QImage.Format_RGBA8888
    )
    qimg = QtGui.QImage(raw_bytes, w, h, w * 4, fmt)
    return qimg.copy()


def pil_to_qpixmap(pil_img: "Image.Image") -> Optional["QtGui.QPixmap"]:
    """Converts an RGBA PIL.Image into a QtGui.QPixmap (must be called on the main GUI thread)."""
    if not HAS_QT or pil_img is None:
        return None
    qimg = pil_to_qimage(pil_img)
    if qimg is None:
        return None
    return QtGui.QPixmap.fromImage(qimg)


# ==============================================================================
# 1. PYINSTALLER-AWARE PATHS & `fbx/` VRM MODEL DISCOVERY
# ==============================================================================

DEFAULT_PROXY_VRM_FILENAME = "Milfy_Standard_Proxy.vrm"


def get_application_base_dir() -> str:
    """
    Resolves the local directory next to the `.exe` (when packaged by PyInstaller)
    or `.py` script (when running from source).
    """
    env_base = os.environ.get("MINITO_APP_BASE_DIR", "").strip()
    if env_base:
        return os.path.abspath(env_base)

    if getattr(sys, "frozen", False) and getattr(sys, "executable", None):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        norm_exe = exe_dir.replace("\\", "/")
        if sys.platform == "darwin" and ".app/Contents/MacOS" in norm_exe:
            bundle_parent = os.path.abspath(os.path.join(exe_dir, "..", "..", ".."))
            if os.path.isdir(bundle_parent):
                return bundle_parent
        return exe_dir

    return os.path.dirname(os.path.abspath(__file__))



class _ThumbnailerI18n:
    """Loads external language packs from `<base_dir>/lang/<lang_code>.json` with pure English fallbacks."""

    def __init__(self) -> None:
        self.lang_code: str = "zh_TW"
        self.strings: Dict[str, str] = {}
        self.reload()

    def reload(self, lang_code: Optional[str] = None) -> None:
        base_dir = get_application_base_dir()
        if lang_code is None:
            cfg_path = os.path.join(base_dir, "minito_oscpose_config.json")
            if os.path.isfile(cfg_path):
                try:
                    with open(cfg_path, "r", encoding="utf-8") as f:
                        cfg = json.load(f)
                    if isinstance(cfg, dict) and cfg.get("language"):
                        lang_code = str(cfg["language"]).strip()
                except Exception:
                    pass
        if lang_code:
            self.lang_code = lang_code

        search_dirs = [os.path.join(base_dir, "lang")]
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            search_dirs.append(os.path.join(meipass, "lang"))

        loaded: Dict[str, str] = {}
        for ldir in search_dirs:
            cand = os.path.join(ldir, f"{self.lang_code}.json")
            if os.path.isfile(cand):
                try:
                    with open(cand, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if isinstance(data, dict):
                        loaded = {str(k): str(v) for k, v in data.items()}
                        break
                except Exception:
                    pass
        self.strings = loaded

    def set_language(self, lang_code: str) -> None:
        self.reload(lang_code)

    def tr(self, key: str, default_en: str, **kwargs: object) -> str:
        tmpl = self.strings.get(key, default_en)
        if kwargs:
            try:
                return tmpl.format(**kwargs)
            except Exception:
                return default_en.format(**kwargs) if kwargs else default_en
        return tmpl


GLOBAL_THUMB_I18N = _ThumbnailerI18n()


def _tr(key: str, default_en: str, **kwargs: object) -> str:
    return GLOBAL_THUMB_I18N.tr(key, default_en, **kwargs)


def get_fbx_model_dir(base_dir: Optional[str] = None, create_if_missing: bool = True) -> str:
    """
    Returns `<local_dir>/fbx` where the user places their `.vrm` base model (e.g., avatar.vrm).
    Also checks PyInstaller `_MEIPASS/fbx` if bundled with `--add-data`.
    """
    root = os.path.abspath(base_dir) if base_dir else get_application_base_dir()
    local_fbx = os.path.join(root, "fbx")
    if os.path.isdir(local_fbx):
        return local_fbx

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled_fbx = os.path.join(meipass, "fbx")
        if os.path.isdir(bundled_fbx) and not create_if_missing:
            return bundled_fbx

    if create_if_missing:
        try:
            os.makedirs(local_fbx, exist_ok=True)
        except OSError:
            pass
    return local_fbx


def discover_vrm_model_path(
    fbx_dir: Optional[str] = None,
    preferred_path: Optional[str] = None,
    auto_create_proxy: bool = True,
) -> Optional[str]:
    """
    Finds the best `.vrm` (or `.glb`) model inside `<base_dir>/fbx/`:
      1. `preferred_path` if explicitly provided and exists.
      2. Saved `"vrm_model_path"` in `minito_oscpose_config.json` if valid (unless a user VRM was newly added to `fbx/`).
      3. Any user `.vrm` / `.glb` file in `fbx/` — prioritizing filenames containing
         `milfy`, and always preferring user-supplied `.vrm` files over `Milfy_Standard_Proxy.vrm`.
      4. If no `.vrm` file exists in `fbx/` yet and `auto_create_proxy=True`, generates
         `fbx/Milfy_Standard_Proxy.vrm`.
    """
    if preferred_path and os.path.isfile(preferred_path):
        return os.path.abspath(preferred_path)

    cfg_path = os.path.join(get_application_base_dir(), "minito_oscpose_config.json")
    saved_vrm = ""
    if os.path.isfile(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            saved_vrm = str(cfg.get("vrm_model_path", "")).strip()
        except Exception:
            saved_vrm = ""

    if saved_vrm and os.path.isfile(saved_vrm) and os.path.basename(saved_vrm) != DEFAULT_PROXY_VRM_FILENAME:
        return os.path.abspath(saved_vrm)

    target_fbx_dir = get_fbx_model_dir(create_if_missing=auto_create_proxy) if not fbx_dir else os.path.abspath(fbx_dir)
    search_dirs = [target_fbx_dir]

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        mp_fbx = os.path.join(meipass, "fbx")
        if os.path.isdir(mp_fbx) and mp_fbx not in search_dirs:
            search_dirs.append(mp_fbx)

    user_candidates: List[str] = []
    proxy_candidates: List[str] = []

    for sdir in search_dirs:
        if not os.path.isdir(sdir):
            continue
        for root, _dirs, files in os.walk(sdir):
            for fn in sorted(files):
                low = fn.lower()
                if low.endswith((".vrm", ".glb")):
                    full = os.path.join(root, fn)
                    if fn == DEFAULT_PROXY_VRM_FILENAME:
                        proxy_candidates.append(full)
                    else:
                        user_candidates.append(full)

    if user_candidates:
        for cand in user_candidates:
            bn = os.path.basename(cand).lower()
            if "milfy" in bn:
                return cand
        return user_candidates[0]

    if proxy_candidates:
        p_cand = proxy_candidates[0]
        try:
            with open(p_cand, "rb") as pf:
                head_bytes = pf.read(2048)
            if b"Minito_OSCPOSE Milfy Proxy VRM Generator v5" not in head_bytes:
                build_milfy_proxy_vrm_file(p_cand)
        except Exception:
            pass
        return p_cand

    if auto_create_proxy:
        os.makedirs(target_fbx_dir, exist_ok=True)
        proxy_path = os.path.join(target_fbx_dir, DEFAULT_PROXY_VRM_FILENAME)
        try:
            build_milfy_proxy_vrm_file(proxy_path)
            if os.path.isfile(proxy_path):
                return proxy_path
        except Exception:
            pass

    return None


# ==============================================================================
# 2. VRM / HUMANOID BONE DEFINITIONS & QUATERNION / MATRIX MATH
# ==============================================================================

VRM_HUMANOID_BONE_ALIASES: Dict[str, Tuple[str, ...]] = {
    "hips": ("hips", "hip", "pelvis", "j_bip_c_hips", "root"),
    "spine": ("spine", "spine1", "spine_01", "j_bip_c_spine"),
    "chest": ("chest", "spine2", "spine_02", "j_bip_c_chest"),
    "upperChest": ("upperchest", "upper_chest", "spine3", "spine_03", "j_bip_c_upperchest"),
    "neck": ("neck", "j_bip_c_neck"),
    "head": ("head", "j_bip_c_head"),
    "leftShoulder": ("leftshoulder", "shoulder_l", "shoulder.l", "l_shoulder", "clavicle_l", "j_bip_l_shoulder"),
    "leftUpperArm": ("leftupperarm", "upper_arm_l", "upper_arm.l", "upperarm_l", "upperarm.l", "arm_l", "arm.l", "j_bip_l_upperarm"),
    "leftLowerArm": ("leftlowerarm", "lower_arm_l", "lower_arm.l", "forearm_l", "forearm.l", "elbow_l", "j_bip_l_lowerarm"),
    "leftHand": ("lefthand", "hand_l", "hand.l", "wrist_l", "wrist.l", "j_bip_l_hand"),
    "rightShoulder": ("rightshoulder", "shoulder_r", "shoulder.r", "r_shoulder", "clavicle_r", "j_bip_r_shoulder"),
    "rightUpperArm": ("rightupperarm", "upper_arm_r", "upper_arm.r", "upperarm_r", "upperarm.r", "arm_r", "arm.r", "j_bip_r_upperarm"),
    "rightLowerArm": ("rightlowerarm", "lower_arm_r", "lower_arm.r", "forearm_r", "forearm.r", "elbow_r", "j_bip_r_lowerarm"),
    "rightHand": ("righthand", "hand_r", "hand.r", "wrist_r", "wrist.r", "j_bip_r_hand"),
    "leftUpperLeg": ("leftupperleg", "upper_leg_l", "upper_leg.l", "upperleg_l", "thigh_l", "thigh.l", "leg_l", "j_bip_l_upperleg"),
    "leftLowerLeg": ("leftlowerleg", "lower_leg_l", "lower_leg.l", "lowerleg_l", "calf_l", "shin_l", "knee_l", "j_bip_l_lowerleg"),
    "leftFoot": ("leftfoot", "foot_l", "foot.l", "ankle_l", "ankle.l", "j_bip_l_foot"),
    "leftToes": ("lefttoes", "toe_l", "toe.l", "toes_l", "toebase_l", "j_bip_l_toebase"),
    "rightUpperLeg": ("rightupperleg", "upper_leg_r", "upper_leg.r", "upperleg_r", "thigh_r", "thigh.r", "leg_r", "j_bip_r_upperleg"),
    "rightLowerLeg": ("rightlowerleg", "lower_leg_r", "lower_leg.r", "lowerleg_r", "calf_r", "shin_r", "knee_r", "j_bip_r_lowerleg"),
    "rightFoot": ("rightfoot", "foot_r", "foot.r", "ankle_r", "ankle.r", "j_bip_r_foot"),
    "rightToes": ("righttoes", "toe_r", "toe.r", "toes_r", "toebase_r", "j_bip_r_toebase"),
}

_FINGER_VRM_NAMES = [
    ("Thumb", "thumb"),
    ("Index", "index"),
    ("Middle", "middle"),
    ("Ring", "ring"),
    ("Little", "little"),
]
_FINGER_SEG_NAMES = [
    ("Proximal", ("1", "proximal", "metacarpal")),
    ("Intermediate", ("2", "intermediate", "middle")),
    ("Distal", ("3", "distal")),
]
for _side_cap, _side_short in (("left", "l"), ("right", "r")):
    for _f_cap, _f_low in _FINGER_VRM_NAMES:
        for _seg_cap, _seg_toks in _FINGER_SEG_NAMES:
            _vrm_key = f"{_side_cap}{_f_cap}{_seg_cap}"
            _aliases = [
                _vrm_key.lower(),
                f"{_f_low}_{_seg_toks[0]}_{_side_short}",
                f"{_f_low}.{_seg_toks[0]}.{_side_short}",
                f"{_side_cap}_{_f_low}_{_seg_toks[1]}",
                f"j_bip_{_side_short}_{_f_low}{_seg_toks[0]}",
            ]
            if _f_cap == "Thumb" and _seg_cap == "Proximal":
                _aliases.append(f"{_side_cap}thumbmetacarpal")
            VRM_HUMANOID_BONE_ALIASES[_vrm_key] = tuple(_aliases)


def quat_mul(q1: Tuple[float, float, float, float], q2: Tuple[float, float, float, float]) -> Tuple[float, float, float, float]:
    x1, y1, z1, w1 = q1
    x2, y2, z2, w2 = q2
    return (
        w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
        w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
        w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
        w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
    )


def quat_conjugate(q: Tuple[float, float, float, float]) -> Tuple[float, float, float, float]:
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if n > 1e-8:
        x, y, z, w = x / n, y / n, z / n, w / n
    return (-x, -y, -z, w)


def quat_from_axis_angle_deg(ax: float, ay: float, az: float, deg: float) -> Tuple[float, float, float, float]:
    length = math.sqrt(ax * ax + ay * ay + az * az)
    if length < 1e-8 or abs(deg) < 1e-6:
        return (0.0, 0.0, 0.0, 1.0)
    ax, ay, az = ax / length, ay / length, az / length
    half_rad = math.radians(deg) * 0.5
    s = math.sin(half_rad)
    return (ax * s, ay * s, az * s, math.cos(half_rad))


def quat_from_euler_yxz_deg(pitch_x: float, yaw_y: float, roll_z: float) -> Tuple[float, float, float, float]:
    qy = quat_from_axis_angle_deg(0.0, 1.0, 0.0, yaw_y)
    qx = quat_from_axis_angle_deg(1.0, 0.0, 0.0, pitch_x)
    qz = quat_from_axis_angle_deg(0.0, 0.0, 1.0, roll_z)
    return quat_mul(quat_mul(qy, qx), qz)


def quat_for_vertical_bone_deg(pitch_x: float, yaw_twist_y: float, roll_z: float) -> Tuple[float, float, float, float]:
    """
    For bones aligned along ±Y in T-Pose (Spine, Chest, Neck, Head, UpperLeg, LowerLeg):
    Applies longitudinal Twist (`qy`) FIRST (innermost) around the bone's ±Y shaft,
    then Roll (`qz`), then Pitch (`qx`) so twisting never swings a bent knee/thigh sideways!
    """
    qx = quat_from_axis_angle_deg(1.0, 0.0, 0.0, pitch_x)
    qz = quat_from_axis_angle_deg(0.0, 0.0, 1.0, roll_z)
    qy = quat_from_axis_angle_deg(0.0, 1.0, 0.0, yaw_twist_y)
    return quat_mul(quat_mul(qx, qz), qy)


def quat_for_horizontal_arm_deg(twist_x: float, fb_yaw_y: float, du_roll_z: float) -> Tuple[float, float, float, float]:
    """
    For arm bones aligned along ±X in T-Pose (UpperArm, LowerArm, Hand, Fingers):
    Applies longitudinal Twist (`qx`) FIRST (innermost) around the arm's ±X shaft,
    then Down-Up (`qz` in XY plane), then Front-Back (`qy` around Y) so arm twist never dislocates the elbow!
    """
    qy = quat_from_axis_angle_deg(0.0, 1.0, 0.0, fb_yaw_y)
    qz = quat_from_axis_angle_deg(0.0, 0.0, 1.0, du_roll_z)
    qx = quat_from_axis_angle_deg(1.0, 0.0, 0.0, twist_x)
    return quat_mul(quat_mul(qy, qz), qx)


def mat3_cols_to_quat(
    c0: Tuple[float, float, float],
    c1: Tuple[float, float, float],
    c2: Tuple[float, float, float],
) -> Tuple[float, float, float, float]:
    m00, m10, m20 = c0
    m01, m11, m21 = c1
    m02, m12, m22 = c2
    tr = m00 + m11 + m22
    if tr > 0.0:
        s = math.sqrt(tr + 1.0) * 2.0
        w = 0.25 * s
        x = (m21 - m12) / s
        y = (m02 - m20) / s
        z = (m10 - m01) / s
    elif (m00 > m11) and (m00 > m22):
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2.0
        w = (m21 - m12) / s
        x = 0.25 * s
        y = (m01 + m10) / s
        z = (m02 + m20) / s
    elif m11 > m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2.0
        w = (m02 - m20) / s
        x = (m01 + m10) / s
        y = 0.25 * s
        z = (m12 + m21) / s
    else:
        s = math.sqrt(1.0 + m22 - m00 - m11) * 2.0
        w = (m10 - m01) / s
        x = (m02 + m20) / s
        y = (m12 + m21) / s
        z = 0.25 * s
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if n > 1e-8:
        return (x / n, y / n, z / n, w / n)
    return (0.0, 0.0, 0.0, 1.0)


def trs_to_mat4(
    t: Tuple[float, float, float],
    q: Tuple[float, float, float, float],
    s: Tuple[float, float, float],
) -> "np.ndarray":
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if n > 1e-8:
        x, y, z, w = x / n, y / n, z / n, w / n
    else:
        x, y, z, w = 0.0, 0.0, 0.0, 1.0

    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z

    sx, sy, sz = s
    m = np.eye(4, dtype=np.float32)
    m[0, 0] = (1.0 - 2.0 * (yy + zz)) * sx
    m[0, 1] = (2.0 * (xy - wz)) * sy
    m[0, 2] = (2.0 * (xz + wy)) * sz
    m[0, 3] = t[0]

    m[1, 0] = (2.0 * (xy + wz)) * sx
    m[1, 1] = (1.0 - 2.0 * (xx + zz)) * sy
    m[1, 2] = (2.0 * (yz - wx)) * sz
    m[1, 3] = t[1]

    m[2, 0] = (2.0 * (xz - wy)) * sx
    m[2, 1] = (2.0 * (yz + wx)) * sy
    m[2, 2] = (1.0 - 2.0 * (xx + yy)) * sz
    m[2, 3] = t[2]
    return m


# ==============================================================================
# 3. BUILT-IN MILFY-PROPORTIONED VRM 0.x GENERATOR (`fbx/Milfy_Standard_Proxy.vrm`)
#    Generates a smooth, continuous, multi-joint skinned anime mesh when `fbx/` is empty!
# ==============================================================================

def build_milfy_proxy_vrm_file(output_path: str) -> str:
    """
    Generates a standards-compliant binary `.vrm` (VRM 0.x / GLB 2.0) model inside `fbx/`
    modeled after stylized anime proportions (~1.38m height, 52 Humanoid bones,
    smoothly multi-joint-weighted continuous tubular limbs, anime head/eyes/hair, and MToon colors).
    """
    bone_specs: List[Tuple[str, Optional[str], Tuple[float, float, float]]] = [
        ("hips", None, (0.0, 0.72, 0.0)),
        ("spine", "hips", (0.0, 0.09, 0.0)),
        ("chest", "spine", (0.0, 0.10, 0.0)),
        ("upperChest", "chest", (0.0, 0.09, 0.0)),
        ("neck", "upperChest", (0.0, 0.08, 0.0)),
        ("head", "neck", (0.0, 0.06, 0.0)),

        ("leftShoulder", "upperChest", (-0.04, 0.05, 0.0)),
        ("leftUpperArm", "leftShoulder", (-0.06, 0.0, 0.0)),
        ("leftLowerArm", "leftUpperArm", (-0.18, 0.0, 0.0)),
        ("leftHand", "leftLowerArm", (-0.17, 0.0, 0.0)),

        ("rightShoulder", "upperChest", (0.04, 0.05, 0.0)),
        ("rightUpperArm", "rightShoulder", (0.06, 0.0, 0.0)),
        ("rightLowerArm", "rightUpperArm", (0.18, 0.0, 0.0)),
        ("rightHand", "rightLowerArm", (0.17, 0.0, 0.0)),

        ("leftUpperLeg", "hips", (-0.082, -0.03, 0.0)),
        ("leftLowerLeg", "leftUpperLeg", (0.0, -0.32, 0.0)),
        ("leftFoot", "leftLowerLeg", (0.0, -0.31, 0.0)),
        ("leftToes", "leftFoot", (0.0, -0.04, -0.09)),

        ("rightUpperLeg", "hips", (0.082, -0.03, 0.0)),
        ("rightLowerLeg", "rightUpperLeg", (0.0, -0.32, 0.0)),
        ("rightFoot", "rightLowerLeg", (0.0, -0.31, 0.0)),
        ("rightToes", "rightFoot", (0.0, -0.04, -0.09)),
    ]

    f_offsets_z = {"Thumb": -0.025, "Index": -0.015, "Middle": 0.0, "Ring": 0.012, "Little": 0.024}
    for side_cap, sign_x in (("left", -1.0), ("right", 1.0)):
        parent_hand = f"{side_cap}Hand"
        for f_cap in ("Thumb", "Index", "Middle", "Ring", "Little"):
            fz = f_offsets_z[f_cap]
            b1 = f"{side_cap}{f_cap}Proximal"
            b2 = f"{side_cap}{f_cap}Intermediate"
            b3 = f"{side_cap}{f_cap}Distal"
            bone_specs.append((b1, parent_hand, (sign_x * 0.045, 0.0, fz)))
            bone_specs.append((b2, b1, (sign_x * 0.022, 0.0, 0.0)))
            bone_specs.append((b3, b2, (sign_x * 0.018, 0.0, 0.0)))

    name_to_idx: Dict[str, int] = {b_name: i for i, (b_name, _, _) in enumerate(bone_specs)}
    nodes: List[Dict[str, object]] = []
    children_map: Dict[int, List[int]] = {i: [] for i in range(len(bone_specs))}

    for i, (_b_name, p_name, _t_xyz) in enumerate(bone_specs):
        if p_name is not None:
            children_map[name_to_idx[p_name]].append(i)

    world_pos: Dict[int, Tuple[float, float, float]] = {}
    for i, (_b_name, p_name, t_xyz) in enumerate(bone_specs):
        if p_name is None:
            world_pos[i] = t_xyz
        else:
            px, py, pz = world_pos[name_to_idx[p_name]]
            world_pos[i] = (px + t_xyz[0], py + t_xyz[1], pz + t_xyz[2])

    for i, (b_name, _p_name, t_xyz) in enumerate(bone_specs):
        nd: Dict[str, object] = {
            "name": b_name,
            "translation": [float(t_xyz[0]), float(t_xyz[1]), float(t_xyz[2])],
            "rotation": [0.0, 0.0, 0.0, 1.0],
            "scale": [1.0, 1.0, 1.0],
        }
        if children_map[i]:
            nd["children"] = children_map[i]
        nodes.append(nd)

    positions: List[Tuple[float, float, float]] = []
    normals: List[Tuple[float, float, float]] = []
    uvs: List[Tuple[float, float]] = []
    joints_list: List[Tuple[int, int, int, int]] = []
    weights_list: List[Tuple[float, float, float, float]] = []
    indices: List[int] = []

    def _add_smooth_skinned_tube(
        p0: Tuple[float, float, float],
        p1: Tuple[float, float, float],
        r0_xz: Tuple[float, float],
        r1_xz: Tuple[float, float],
        j0: int,
        j1: int,
        u_color: float,
        segs_radial: int = 16,
        segs_len: int = 8,
        cap_ends: bool = True,
    ) -> None:
        """Creates a watertight, smoothly-skinned tube between `p0` (joint `j0`) and `p1` (joint `j1`)."""
        dx, dy, dz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
        length = math.sqrt(dx * dx + dy * dy + dz * dz)
        if length < 1e-5:
            tx, ty, tz = 0.0, 1.0, 0.0
        else:
            tx, ty, tz = dx / length, dy / length, dz / length

        # Orthonormal basis (bx, by, bz) and (nx_b, ny_b, nz_b) perpendicular to tangent (tx, ty, tz)
        if abs(ty) < 0.9:
            up_x, up_y, up_z = 0.0, 1.0, 0.0
        else:
            up_x, up_y, up_z = 0.0, 0.0, 1.0

        b1x = ty * up_z - tz * up_y
        b1y = tz * up_x - tx * up_z
        b1z = tx * up_y - ty * up_x
        b1_len = math.sqrt(b1x * b1x + b1y * b1y + b1z * b1z)
        b1x, b1y, b1z = b1x / b1_len, b1y / b1_len, b1z / b1_len

        b2x = ty * b1z - tz * b1y
        b2y = tz * b1x - tx * b1z
        b2z = tx * b1y - ty * b1x

        base_v = len(positions)
        for il in range(segs_len + 1):
            t_frac = il / segs_len
            cx = p0[0] * (1.0 - t_frac) + p1[0] * t_frac
            cy = p0[1] * (1.0 - t_frac) + p1[1] * t_frac
            cz = p0[2] * (1.0 - t_frac) + p1[2] * t_frac

            rx = r0_xz[0] * (1.0 - t_frac) + r1_xz[0] * t_frac
            rz = r0_xz[1] * (1.0 - t_frac) + r1_xz[1] * t_frac
            if cap_ends and (il == 0 or il == segs_len):
                rx *= 0.55
                rz *= 0.55

            # Smooth skinning weight transition near the joint
            w1 = max(0.0, min(1.0, (t_frac - 0.65) / 0.35)) if j0 != j1 else 0.0
            w0 = 1.0 - w1

            for ir in range(segs_radial + 1):
                theta = (ir / segs_radial) * 2.0 * math.pi
                ct, st = math.cos(theta), math.sin(theta)
                nx = b1x * ct + b2x * st
                ny = b1y * ct + b2y * st
                nz = b1z * ct + b2z * st

                px = cx + (b1x * ct * rx) + (b2x * st * rz)
                py = cy + (b1y * ct * rx) + (b2y * st * rz)
                pz = cz + (b1z * ct * rx) + (b2z * st * rz)

                positions.append((px, py, pz))
                normals.append((nx, ny, nz))
                uvs.append((u_color, 0.5))
                joints_list.append((j0, j1, 0, 0))
                weights_list.append((w0, w1, 0.0, 0.0))

        stride = segs_radial + 1
        for il in range(segs_len):
            for ir in range(segs_radial):
                a = base_v + il * stride + ir
                b = a + 1
                c = a + stride
                d = c + 1
                indices.extend([a, b, c, b, d, c])

    def _add_skinned_ellipsoid(
        joint_idx: int,
        center: Tuple[float, float, float],
        rx: float,
        ry: float,
        rz: float,
        u_color: float,
        segs_u: int = 18,
        segs_v: int = 12,
    ) -> None:
        base_v = len(positions)
        cx, cy, cz = center
        for iv in range(segs_v + 1):
            v_frac = iv / segs_v
            phi = (v_frac - 0.5) * math.pi
            c_phi = math.cos(phi)
            s_phi = math.sin(phi)
            for iu in range(segs_u + 1):
                u_frac = iu / segs_u
                theta = u_frac * 2.0 * math.pi
                nx = c_phi * math.cos(theta)
                nz = c_phi * math.sin(theta)
                ny = s_phi
                positions.append((cx + nx * rx, cy + ny * ry, cz + nz * rz))
                normals.append((nx, ny, nz))
                uvs.append((u_color, 0.5))
                joints_list.append((joint_idx, 0, 0, 0))
                weights_list.append((1.0, 0.0, 0.0, 0.0))

        stride = segs_u + 1
        for iv in range(segs_v):
            for iu in range(segs_u):
                a = base_v + iv * stride + iu
                b = a + 1
                c = a + stride
                d = c + 1
                indices.extend([a, b, c, b, d, c])

    # 1. Head, Hair Crown, Twin-tails & Anime Eyes (on -Z front face)
    head_idx = name_to_idx["head"]
    hx, hy, hz = world_pos[head_idx]
    _add_skinned_ellipsoid(head_idx, (hx, hy + 0.095, hz), 0.098, 0.108, 0.096, 0.12, 20, 14)
    # Hair cap & bangs
    _add_skinned_ellipsoid(head_idx, (hx, hy + 0.118, hz + 0.006), 0.106, 0.102, 0.104, 0.85, 20, 12)
    # Left & Right Twin-Tails
    _add_smooth_skinned_tube(
        (hx + 0.095, hy + 0.12, hz + 0.02),
        (hx + 0.145, hy - 0.14, hz + 0.03),
        (0.038, 0.038),
        (0.018, 0.018),
        head_idx, head_idx, 0.85, 12, 6
    )
    _add_smooth_skinned_tube(
        (hx - 0.095, hy + 0.12, hz + 0.02),
        (hx - 0.145, hy - 0.14, hz + 0.03),
        (0.038, 0.038),
        (0.018, 0.018),
        head_idx, head_idx, 0.85, 12, 6
    )
    # Left & Right Anime Eyes on front (-Z) of face
    _add_skinned_ellipsoid(head_idx, (hx + 0.036, hy + 0.082, hz - 0.088), 0.018, 0.022, 0.010, 0.65, 10, 8)
    _add_skinned_ellipsoid(head_idx, (hx - 0.036, hy + 0.082, hz - 0.088), 0.018, 0.022, 0.010, 0.65, 10, 8)

    # 2. Continuous Torso & Pleated Skirt (Hips -> Spine -> Chest -> UpperChest -> Neck)
    _add_smooth_skinned_tube(
        world_pos[name_to_idx["neck"]],
        (hx, hy + 0.04, hz),
        (0.036, 0.036), (0.038, 0.038),
        name_to_idx["neck"], head_idx, 0.12, 14, 4, cap_ends=False
    )
    _add_smooth_skinned_tube(
        world_pos[name_to_idx["upperChest"]],
        world_pos[name_to_idx["neck"]],
        (0.096, 0.068), (0.055, 0.048),
        name_to_idx["upperChest"], name_to_idx["neck"], 0.42, 18, 5, cap_ends=False
    )
    _add_smooth_skinned_tube(
        world_pos[name_to_idx["chest"]],
        world_pos[name_to_idx["upperChest"]],
        (0.092, 0.066), (0.098, 0.070),
        name_to_idx["chest"], name_to_idx["upperChest"], 0.42, 18, 5, cap_ends=False
    )
    _add_smooth_skinned_tube(
        world_pos[name_to_idx["spine"]],
        world_pos[name_to_idx["chest"]],
        (0.084, 0.062), (0.092, 0.066),
        name_to_idx["spine"], name_to_idx["chest"], 0.42, 18, 5, cap_ends=False
    )
    # Sleek closed pelvis & fitted anime skirt/shorts on Hips -> Spine (never forms a hollow wheel in prone/supine poses)
    hips_idx = name_to_idx["hips"]
    hpx, hpy, hpz = world_pos[hips_idx]
    _add_skinned_ellipsoid(hips_idx, (hpx, hpy - 0.015, hpz), 0.118, 0.075, 0.086, 0.65, 18, 12)
    _add_smooth_skinned_tube(
        (hpx, hpy - 0.045, hpz),
        world_pos[name_to_idx["spine"]],
        (0.116, 0.084), (0.088, 0.064),
        hips_idx, name_to_idx["spine"], 0.65, 20, 6, cap_ends=True
    )

    # 3. Smooth Connected Arms, Hands & Legs
    connected_limbs = [
        ("leftShoulder", "leftUpperArm", (0.044, 0.044), (0.040, 0.040), 0.42),
        ("leftUpperArm", "leftLowerArm", (0.040, 0.040), (0.033, 0.033), 0.12),
        ("leftLowerArm", "leftHand", (0.033, 0.033), (0.026, 0.026), 0.12),
        ("rightShoulder", "rightUpperArm", (0.044, 0.044), (0.040, 0.040), 0.42),
        ("rightUpperArm", "rightLowerArm", (0.040, 0.040), (0.033, 0.033), 0.12),
        ("rightLowerArm", "rightHand", (0.033, 0.033), (0.026, 0.026), 0.12),
        ("leftUpperLeg", "leftLowerLeg", (0.064, 0.064), (0.046, 0.046), 0.12),
        ("leftLowerLeg", "leftFoot", (0.046, 0.046), (0.034, 0.034), 0.42),
        ("leftFoot", "leftToes", (0.038, 0.042), (0.032, 0.028), 0.65),
        ("rightUpperLeg", "rightLowerLeg", (0.064, 0.064), (0.046, 0.046), 0.12),
        ("rightLowerLeg", "rightFoot", (0.046, 0.046), (0.034, 0.034), 0.42),
        ("rightFoot", "rightToes", (0.038, 0.042), (0.032, 0.028), 0.65),
    ]
    for b0, b1, r0, r1, u_col in connected_limbs:
        j0, j1 = name_to_idx[b0], name_to_idx[b1]
        _add_smooth_skinned_tube(world_pos[j0], world_pos[j1], r0, r1, j0, j1, u_col, 14, 7, cap_ends=False)
        # Joint sphere at j0 so bent elbows/knees are always rounded and seamless!
        joint_col = 0.65 if b0 in ("leftUpperLeg", "rightUpperLeg") else u_col
        _add_skinned_ellipsoid(j0, world_pos[j0], r0[0] * 0.95, r0[0] * 0.95, r0[1] * 0.95, joint_col, 12, 8)

    for hand_key in ("leftHand", "rightHand"):
        j_idx = name_to_idx[hand_key]
        _add_skinned_ellipsoid(j_idx, world_pos[j_idx], 0.032, 0.024, 0.034, 0.12, 10, 6)

    tex_png_bytes = b""
    if HAS_PIL:
        pal_img = Image.new("RGBA", (64, 16), (255, 238, 228, 255))
        pdraw = ImageDraw.Draw(pal_img)
        pdraw.rectangle((0, 0, 18, 15), fill=(255, 236, 224, 255))    # Skin peach
        pdraw.rectangle((19, 0, 36, 15), fill=(241, 245, 255, 255))   # White-lavender top / stockings
        pdraw.rectangle((37, 0, 48, 15), fill=(99, 102, 241, 255))    # Indigo skirt / eyes / shoes
        pdraw.rectangle((49, 0, 63, 15), fill=(244, 180, 212, 255))   # Milfy pastel pink-silver hair
        bio = io.BytesIO()
        pal_img.save(bio, format="PNG")
        tex_png_bytes = bio.getvalue()

    pos_bytes = bytearray()
    norm_bytes = bytearray()
    uv_bytes = bytearray()
    joint_bytes = bytearray()
    weight_bytes = bytearray()
    idx_bytes = bytearray()
    ibm_bytes = bytearray()

    min_xyz = [1e9, 1e9, 1e9]
    max_xyz = [-1e9, -1e9, -1e9]
    for px, py, pz in positions:
        pos_bytes.extend(struct.pack("<3f", px, py, pz))
        for k, val in enumerate((px, py, pz)):
            if val < min_xyz[k]:
                min_xyz[k] = val
            if val > max_xyz[k]:
                max_xyz[k] = val

    for nx, ny, nz in normals:
        norm_bytes.extend(struct.pack("<3f", nx, ny, nz))
    for u, v in uvs:
        uv_bytes.extend(struct.pack("<2f", u, v))
    for j0, j1, j2, j3 in joints_list:
        joint_bytes.extend(struct.pack("<4H", j0, j1, j2, j3))
    for w0, w1, w2, w3 in weights_list:
        weight_bytes.extend(struct.pack("<4f", w0, w1, w2, w3))
    for ix in indices:
        idx_bytes.extend(struct.pack("<I", ix))

    for i in range(len(bone_specs)):
        wx, wy, wz = world_pos[i]
        col_major = [
            1.0, 0.0, 0.0, 0.0,
            0.0, 1.0, 0.0, 0.0,
            0.0, 0.0, 1.0, 0.0,
            -wx, -wy, -wz, 1.0,
        ]
        ibm_bytes.extend(struct.pack("<16f", *col_major))

    bin_blob = bytearray()
    buffer_views: List[Dict[str, object]] = []

    def _append_bv(raw: bytes, target: Optional[int] = None) -> int:
        while len(bin_blob) % 4 != 0:
            bin_blob.append(0)
        offset = len(bin_blob)
        bin_blob.extend(raw)
        bv: Dict[str, object] = {"buffer": 0, "byteOffset": offset, "byteLength": len(raw)}
        if target is not None:
            bv["target"] = target
        buffer_views.append(bv)
        return len(buffer_views) - 1

    bv_pos = _append_bv(pos_bytes, 34962)
    bv_norm = _append_bv(norm_bytes, 34962)
    bv_uv = _append_bv(uv_bytes, 34962)
    bv_joints = _append_bv(joint_bytes, 34962)
    bv_weights = _append_bv(weight_bytes, 34962)
    bv_indices = _append_bv(idx_bytes, 34963)
    bv_ibm = _append_bv(ibm_bytes, None)
    bv_tex = _append_bv(tex_png_bytes, None) if tex_png_bytes else None

    v_count = len(positions)
    i_count = len(indices)

    accessors = [
        {"bufferView": bv_pos, "componentType": 5126, "count": v_count, "type": "VEC3", "min": min_xyz, "max": max_xyz},
        {"bufferView": bv_norm, "componentType": 5126, "count": v_count, "type": "VEC3"},
        {"bufferView": bv_uv, "componentType": 5126, "count": v_count, "type": "VEC2"},
        {"bufferView": bv_joints, "componentType": 5123, "count": v_count, "type": "VEC4"},
        {"bufferView": bv_weights, "componentType": 5126, "count": v_count, "type": "VEC4"},
        {"bufferView": bv_indices, "componentType": 5125, "count": i_count, "type": "SCALAR"},
        {"bufferView": bv_ibm, "componentType": 5126, "count": len(bone_specs), "type": "MAT4"},
    ]

    mesh_node_idx = len(nodes)
    nodes.append({
        "name": "Milfy_Body_Mesh",
        "mesh": 0,
        "skin": 0,
    })

    human_bones_vrm0 = [
        {"bone": b_name, "node": i, "useDefaultValues": True}
        for i, (b_name, _, _) in enumerate(bone_specs)
    ]

    gltf_dict: Dict[str, object] = {
        "asset": {"version": "2.0", "generator": "Minito_OSCPOSE Milfy Proxy VRM Generator v5"},
        "scene": 0,
        "scenes": [{"nodes": [0, mesh_node_idx]}],
        "nodes": nodes,
        "meshes": [
            {
                "name": "Milfy_Mesh",
                "primitives": [
                    {
                        "attributes": {
                            "POSITION": 0,
                            "NORMAL": 1,
                            "TEXCOORD_0": 2,
                            "JOINTS_0": 3,
                            "WEIGHTS_0": 4,
                        },
                        "indices": 5,
                        "material": 0,
                        "mode": 4,
                    }
                ],
            }
        ],
        "skins": [
            {
                "name": "Milfy_Armature",
                "inverseBindMatrices": 6,
                "skeleton": 0,
                "joints": list(range(len(bone_specs))),
            }
        ],
        "materials": [
            {
                "name": "Milfy_MToon_Mat",
                "pbrMetallicRoughness": {
                    "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                    **({"baseColorTexture": {"index": 0}} if bv_tex is not None else {}),
                },
            }
        ],
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_blob)}],
        "extensionsUsed": ["VRM"],
        "extensions": {
            "VRM": {
                "exporterVersion": "Minito_OSCPOSE_1.0",
                "specVersion": "0.0",
                "meta": {
                    "title": "Standard Pose Proxy",
                    "author": "Minito_OSCPOSE",
                    "version": "1.0",
                },
                "humanoid": {
                    "humanBones": human_bones_vrm0,
                },
                "materialProperties": [
                    {
                        "name": "Milfy_MToon_Mat",
                        "shader": "VRM/MToon",
                        "vectorProperties": {"_Color": [1.0, 1.0, 1.0, 1.0]},
                        "textureProperties": {"_MainTex": 0} if bv_tex is not None else {},
                    }
                ],
            }
        },
    }

    if bv_tex is not None:
        gltf_dict["images"] = [{"bufferView": bv_tex, "mimeType": "image/png"}]
        gltf_dict["textures"] = [{"source": 0}]

    json_bytes = json.dumps(gltf_dict, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "
    while len(bin_blob) % 4 != 0:
        bin_blob.append(0)

    total_length = 12 + 8 + len(json_bytes) + 8 + len(bin_blob)
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with open(output_path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total_length))
        f.write(struct.pack("<II", len(json_bytes), 0x4E4F534A))
        f.write(json_bytes)
        f.write(struct.pack("<II", len(bin_blob), 0x004E4942))
        f.write(bin_blob)

    return output_path


# ==============================================================================
# 4. BINARY `.vrm` / `.glb` PARSER & SKINNED MESH LOADER (`VRMModel`)
# ==============================================================================

@dataclass
class VRMPrimitive:
    positions: "np.ndarray"          # (N, 3) float32
    normals: "np.ndarray"            # (N, 3) float32
    uvs: Optional["np.ndarray"]      # (N, 2) float32
    joints: Optional["np.ndarray"]   # (N, 4) int32
    weights: Optional["np.ndarray"]  # (N, 4) float32
    indices: "np.ndarray"            # (M, 3) int32 triangles
    base_color: Tuple[float, float, float, float] = (0.95, 0.92, 0.94, 1.0)
    texture_rgba: Optional["np.ndarray"] = None  # (H, W, 4) uint8 array
    alpha_mode: str = "OPAQUE"                   # "OPAQUE", "MASK", "BLEND"
    alpha_cutoff: float = 0.5
    double_sided: bool = False
    is_outline_or_hidden: bool = False
    skin_index: Optional[int] = None
    node_index: int = 0


class VRMModel:
    """
    Loads any VRM 0.x (`.vrm`), VRM 1.0 (`.vrm`), or glTF 2.0 Binary (`.glb`) avatar file
    (exported from Unity or Blender), extracts its Humanoid bone map,
    node hierarchy, bind-pose world rotations, inverse bind matrices, MToon/PBR textures,
    and skinned mesh primitives.
    """

    def __init__(self, filepath: str):
        self.filepath = os.path.abspath(filepath)
        self.filename = os.path.basename(filepath)
        self.title: str = os.path.splitext(self.filename)[0]
        self.vrm_version: str = "0.x"

        self.gltf: Dict[str, object] = {}
        self.bin_chunk: bytes = b""

        self.nodes: List[Dict[str, object]] = []
        self.parent_of_node: Dict[int, Optional[int]] = {}
        self.rest_translations: List[Tuple[float, float, float]] = []
        self.rest_rotations: List[Tuple[float, float, float, float]] = []
        self.rest_scales: List[Tuple[float, float, float]] = []
        self.bind_world_rotations: Dict[int, Tuple[float, float, float, float]] = {}

        self.human_bones: Dict[str, int] = {}
        self.skins: List[Dict[str, object]] = []
        self.skin_ibms: Dict[int, "np.ndarray"] = {}
        self.primitives: List[VRMPrimitive] = []
        self.forward_sign_z: float = -1.0
        self.left_sign_x: float = -1.0
        self.bind_char_height: float = 1.40
        self.bind_center_y: float = 0.70

        self._load_glb_vrm()

    def _load_glb_vrm(self) -> None:
        with open(self.filepath, "rb") as f:
            data = f.read()

        if len(data) < 20:
            raise ValueError(f"Invalid VRM/GLB file (too short): {self.filepath}")

        magic, _version, _total_len = struct.unpack_from("<III", data, 0)
        if magic != 0x46546C67:
            raise ValueError(f"File is not a valid binary VRM/GLB (magic=0x{magic:08X}): {self.filepath}")

        offset = 12
        json_bytes = b""
        bin_bytes = b""
        while offset + 8 <= len(data):
            chunk_len, chunk_type = struct.unpack_from("<II", data, offset)
            offset += 8
            chunk_data = data[offset : offset + chunk_len]
            offset += chunk_len
            if chunk_type == 0x4E4F534A:
                json_bytes = chunk_data
            elif chunk_type == 0x004E4942:
                bin_bytes = chunk_data

        self.gltf = json.loads(json_bytes.decode("utf-8", errors="ignore"))
        self.bin_chunk = bin_bytes

        # 1. Parse VRM 0.x / 1.0 Humanoid bone mapping
        exts = self.gltf.get("extensions", {}) if isinstance(self.gltf, dict) else {}
        if isinstance(exts, dict):
            if "VRM" in exts and isinstance(exts["VRM"], dict):
                self.vrm_version = "0.x"
                vrm_ext = exts["VRM"]
                meta = vrm_ext.get("meta", {})
                if isinstance(meta, dict) and meta.get("title"):
                    self.title = str(meta["title"])
                hum = vrm_ext.get("humanoid", {})
                if isinstance(hum, dict):
                    for hb in hum.get("humanBones", []):
                        if isinstance(hb, dict) and "bone" in hb and "node" in hb:
                            b_name = str(hb["bone"])
                            n_idx = int(hb["node"])
                            if n_idx >= 0:
                                self.human_bones[b_name] = n_idx
            elif "VRMC_vrm" in exts and isinstance(exts["VRMC_vrm"], dict):
                self.vrm_version = "1.0"
                vrm1 = exts["VRMC_vrm"]
                meta = vrm1.get("meta", {})
                if isinstance(meta, dict) and meta.get("name"):
                    self.title = str(meta["name"])
                hum = vrm1.get("humanoid", {})
                if isinstance(hum, dict):
                    hb_dict = hum.get("humanBones", {})
                    if isinstance(hb_dict, dict):
                        for b_name, b_info in hb_dict.items():
                            if isinstance(b_info, dict) and "node" in b_info:
                                n_idx = int(b_info["node"])
                                if n_idx >= 0:
                                    self.human_bones[str(b_name)] = n_idx
                                    if b_name == "leftThumbMetacarpal" and "leftThumbProximal" not in self.human_bones:
                                        self.human_bones["leftThumbProximal"] = n_idx
                                    elif b_name == "rightThumbMetacarpal" and "rightThumbProximal" not in self.human_bones:
                                        self.human_bones["rightThumbProximal"] = n_idx

        # 2. Parse Nodes & Hierarchy
        raw_nodes = self.gltf.get("nodes", [])
        self.nodes = raw_nodes if isinstance(raw_nodes, list) else []
        for idx in range(len(self.nodes)):
            self.parent_of_node[idx] = None

        for idx, nd in enumerate(self.nodes):
            if "matrix" in nd and isinstance(nd["matrix"], list) and len(nd["matrix"]) == 16:
                m_col = nd["matrix"]
                t = [m_col[12], m_col[13], m_col[14]]
                sx = math.sqrt(m_col[0] ** 2 + m_col[1] ** 2 + m_col[2] ** 2) or 1.0
                sy = math.sqrt(m_col[4] ** 2 + m_col[5] ** 2 + m_col[6] ** 2) or 1.0
                sz = math.sqrt(m_col[8] ** 2 + m_col[9] ** 2 + m_col[10] ** 2) or 1.0
                s = [sx, sy, sz]
                r = list(
                    mat3_cols_to_quat(
                        (m_col[0] / sx, m_col[1] / sx, m_col[2] / sx),
                        (m_col[4] / sy, m_col[5] / sy, m_col[6] / sy),
                        (m_col[8] / sz, m_col[9] / sz, m_col[10] / sz),
                    )
                )
            else:
                t = nd.get("translation", [0.0, 0.0, 0.0])
                r = nd.get("rotation", [0.0, 0.0, 0.0, 1.0])
                s = nd.get("scale", [1.0, 1.0, 1.0])

            self.rest_translations.append((float(t[0]), float(t[1]), float(t[2])))
            self.rest_rotations.append((float(r[0]), float(r[1]), float(r[2]), float(r[3])))
            self.rest_scales.append((float(s[0]), float(s[1]), float(s[2])))
            for ch_idx in nd.get("children", []):
                self.parent_of_node[int(ch_idx)] = idx

        # Precompute bind-pose world rotations for every node so bone local axes never twist!
        self._compute_bind_world_rotations()

        # Fallback node name matching
        self._populate_fallback_human_bones_by_name()

        # Load Textures (up to 512x512 RGBA for crisp facial & outfit details)
        textures_rgba = self._extract_textures()

        # Load Skins & InverseBindMatrices
        raw_skins = self.gltf.get("skins", [])
        self.skins = raw_skins if isinstance(raw_skins, list) else []
        for s_idx, sk in enumerate(self.skins):
            ibm_acc = sk.get("inverseBindMatrices")
            joints = sk.get("joints", [])
            if ibm_acc is not None and HAS_NUMPY:
                arr = self._read_accessor_numpy(int(ibm_acc))
                if arr is not None:
                    ibm_mats = arr.reshape((-1, 4, 4)).transpose(0, 2, 1).astype(np.float32)
                    self.skin_ibms[s_idx] = ibm_mats
            if s_idx not in self.skin_ibms and HAS_NUMPY:
                self.skin_ibms[s_idx] = np.repeat(np.eye(4, dtype=np.float32)[None, :, :], max(1, len(joints)), axis=0)

        self._extract_mesh_primitives(textures_rgba)
        self._detect_forward_axis()
        self.sibling_twist_Followers: Dict[int, Tuple[int, float]] = {}
        self._detect_sibling_twist_bones()
        self.bind_global_mats: Dict[int, "np.ndarray"] = self.compute_global_node_matrices({})
        self._reconcile_skin_ibms_with_bind_pose()

    def _compute_bind_world_rotations(self) -> None:
        memo: Dict[int, Tuple[float, float, float, float]] = {}

        def _get_w_rot(n_idx: int) -> Tuple[float, float, float, float]:
            if n_idx in memo:
                return memo[n_idx]
            r_loc = self.rest_rotations[n_idx]
            p_idx = self.parent_of_node.get(n_idx)
            if p_idx is not None and p_idx != n_idx:
                w_rot = quat_mul(_get_w_rot(p_idx), r_loc)
            else:
                w_rot = r_loc
            memo[n_idx] = w_rot
            return w_rot

        for i in range(len(self.nodes)):
            self.bind_world_rotations[i] = _get_w_rot(i)

    def _populate_fallback_human_bones_by_name(self) -> None:
        node_name_map: Dict[str, int] = {}
        for idx, nd in enumerate(self.nodes):
            nm = str(nd.get("name", "")).strip().lower()
            if nm:
                node_name_map[nm] = idx
                clean_nm = re.sub(r"[\s.\-]+", "_", nm)
                node_name_map[clean_nm] = idx

        for vrm_bone, aliases in VRM_HUMANOID_BONE_ALIASES.items():
            if vrm_bone in self.human_bones:
                continue
            for al in aliases:
                if al in node_name_map:
                    self.human_bones[vrm_bone] = node_name_map[al]
                    break

    def _extract_textures(self) -> Dict[int, "np.ndarray"]:
        out: Dict[int, "np.ndarray"] = {}
        if not HAS_PIL or not HAS_NUMPY:
            return out

        images = self.gltf.get("images", [])
        textures = self.gltf.get("textures", [])
        bvs = self.gltf.get("bufferViews", [])
        if not isinstance(images, list) or not isinstance(textures, list):
            return out

        # Only decode textures actually referenced as baseColorTexture / _MainTex (skips normal/matcap/shade maps!)
        used_tex_indices = set()
        for mat in (self.gltf.get("materials", []) or []):
            if isinstance(mat, dict):
                pbr = mat.get("pbrMetallicRoughness", {})
                if isinstance(pbr, dict):
                    bct = pbr.get("baseColorTexture")
                    if isinstance(bct, dict) and "index" in bct:
                        used_tex_indices.add(int(bct["index"]))
        exts = self.gltf.get("extensions", {})
        if isinstance(exts, dict) and "VRM" in exts and isinstance(exts["VRM"], dict):
            for vmp in (exts["VRM"].get("materialProperties", []) or []):
                if isinstance(vmp, dict):
                    t_props = vmp.get("textureProperties", {})
                    if isinstance(t_props, dict) and "_MainTex" in t_props:
                        used_tex_indices.add(int(t_props["_MainTex"]))

        used_img_indices = set()
        for t_idx in used_tex_indices:
            if 0 <= t_idx < len(textures) and isinstance(textures[t_idx], dict):
                s_idx = textures[t_idx].get("source")
                if s_idx is not None:
                    used_img_indices.add(int(s_idx))

        decoded_imgs: Dict[int, "np.ndarray"] = {}
        for img_idx, img_info in enumerate(images):
            if used_img_indices and img_idx not in used_img_indices:
                continue
            if not isinstance(img_info, dict):
                continue
            bv_idx = img_info.get("bufferView")
            if bv_idx is not None and 0 <= int(bv_idx) < len(bvs):
                bv = bvs[int(bv_idx)]
                b_off = int(bv.get("byteOffset", 0))
                b_len = int(bv.get("byteLength", 0))
                raw_img = self.bin_chunk[b_off : b_off + b_len]
                try:
                    with Image.open(io.BytesIO(raw_img)) as pim:
                        pim_rgba = pim.convert("RGBA")
                        if pim_rgba.width > 512 or pim_rgba.height > 512:
                            pim_rgba = pim_rgba.resize((512, 512), Image.Resampling.BILINEAR)
                        decoded_imgs[img_idx] = np.asarray(pim_rgba, dtype=np.uint8)
                except Exception:
                    pass

        for tex_idx, tex_info in enumerate(textures):
            if isinstance(tex_info, dict):
                src_idx = tex_info.get("source")
                if src_idx is not None and int(src_idx) in decoded_imgs:
                    out[tex_idx] = decoded_imgs[int(src_idx)]
        return out

    def _read_accessor_numpy(self, acc_idx: int) -> Optional["np.ndarray"]:
        if not HAS_NUMPY:
            return None
        accessors = self.gltf.get("accessors", [])
        bvs = self.gltf.get("bufferViews", [])
        if not (0 <= acc_idx < len(accessors)):
            return None

        acc = accessors[acc_idx]
        bv_idx = acc.get("bufferView")
        if bv_idx is None or not (0 <= int(bv_idx) < len(bvs)):
            return None

        bv = bvs[int(bv_idx)]
        comp_type = int(acc.get("componentType", 5126))
        count = int(acc.get("count", 0))
        acc_type = str(acc.get("type", "SCALAR"))
        is_normalized = bool(acc.get("normalized", False))

        num_map = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
        num_comps = num_map.get(acc_type, 1)

        dtype_map = {
            5120: (np.int8, 1, 127.0),
            5121: (np.uint8, 1, 255.0),
            5122: (np.int16, 2, 32767.0),
            5123: (np.uint16, 2, 65535.0),
            5125: (np.uint32, 4, 1.0),
            5126: (np.float32, 4, 1.0),
        }
        if comp_type not in dtype_map or count <= 0:
            return None

        np_dtype, elem_bytes, norm_div = dtype_map[comp_type]
        elem_stride = num_comps * elem_bytes
        raw_stride = bv.get("byteStride")
        byte_stride = int(raw_stride) if (raw_stride is not None and int(raw_stride) > 0) else elem_stride
        base_offset = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))

        try:
            if byte_stride == elem_stride:
                total_bytes = count * elem_stride
                buf_slice = self.bin_chunk[base_offset : base_offset + total_bytes]
                arr = np.frombuffer(buf_slice, dtype=np_dtype).copy()
                arr = arr.reshape((count, num_comps)) if num_comps > 1 else arr
            else:
                arr = np.ndarray(
                    shape=(count, num_comps) if num_comps > 1 else (count,),
                    dtype=np_dtype,
                    buffer=self.bin_chunk,
                    offset=base_offset,
                    strides=(byte_stride, elem_bytes) if num_comps > 1 else (byte_stride,),
                ).copy()

            if is_normalized and comp_type != 5126:
                arr = arr.astype(np.float32) / norm_div
            return arr
        except Exception:
            return None

    def _extract_mesh_primitives(self, textures_rgba: Dict[int, "np.ndarray"]) -> None:
        if not HAS_NUMPY:
            return
        meshes = self.gltf.get("meshes", [])
        materials = self.gltf.get("materials", [])
        exts = self.gltf.get("extensions", {})
        vrm_mat_props = []
        if isinstance(exts, dict) and "VRM" in exts and isinstance(exts["VRM"], dict):
            vrm_mat_props = exts["VRM"].get("materialProperties", []) or []

        mesh_to_node: List[Tuple[int, int, Optional[int]]] = []
        for n_idx, nd in enumerate(self.nodes):
            if "mesh" in nd:
                m_idx = int(nd["mesh"])
                sk_idx = int(nd["skin"]) if "skin" in nd else None
                mesh_to_node.append((m_idx, n_idx, sk_idx))

        if not mesh_to_node and isinstance(meshes, list):
            for m_idx in range(len(meshes)):
                mesh_to_node.append((m_idx, 0, 0 if self.skins else None))

        for m_idx, n_idx, sk_idx in mesh_to_node:
            if not (0 <= m_idx < len(meshes)):
                continue
            mesh_obj = meshes[m_idx]
            mesh_name_low = str(mesh_obj.get("name", "")).lower()

            for prim in mesh_obj.get("primitives", []):
                mode = int(prim.get("mode", 4))
                if mode != 4:  # Only TRIANGLES
                    continue
                attrs = prim.get("attributes", {})
                pos_acc = attrs.get("POSITION")
                if pos_acc is None:
                    continue
                pos = self._read_accessor_numpy(int(pos_acc))
                if pos is None or len(pos) == 0:
                    continue
                pos = pos.astype(np.float32)

                norm = None
                if "NORMAL" in attrs:
                    norm = self._read_accessor_numpy(int(attrs["NORMAL"]))
                if norm is None or len(norm) != len(pos):
                    norm = np.zeros_like(pos, dtype=np.float32)
                    norm[:, 2] = -1.0
                else:
                    norm = norm.astype(np.float32)

                uv = None
                if "TEXCOORD_0" in attrs:
                    uv_raw = self._read_accessor_numpy(int(attrs["TEXCOORD_0"]))
                    if uv_raw is not None and len(uv_raw) == len(pos):
                        uv = uv_raw.astype(np.float32)

                joints = None
                weights = None
                if "JOINTS_0" in attrs and "WEIGHTS_0" in attrs:
                    j_raw = self._read_accessor_numpy(int(attrs["JOINTS_0"]))
                    w_raw = self._read_accessor_numpy(int(attrs["WEIGHTS_0"]))
                    if j_raw is not None and w_raw is not None and len(j_raw) == len(pos):
                        joints = j_raw.astype(np.int32)
                        weights = w_raw.astype(np.float32)
                        w_sum = np.sum(weights, axis=1, keepdims=True)
                        w_sum = np.where(w_sum > 1e-6, w_sum, 1.0)
                        weights = weights / w_sum

                idx_acc = prim.get("indices")
                if idx_acc is not None:
                    idx_arr = self._read_accessor_numpy(int(idx_acc))
                    if idx_arr is not None and len(idx_arr) >= 3:
                        n_tri_verts = (len(idx_arr) // 3) * 3
                        tri_indices = idx_arr[:n_tri_verts].reshape((-1, 3)).astype(np.int32)
                    else:
                        continue
                else:
                    n_tri_verts = (len(pos) // 3) * 3
                    tri_indices = np.arange(n_tri_verts, dtype=np.int32).reshape((-1, 3))

                # Resolve Material Color, Alpha Mode, DoubleSided & Texture (PBR + VRM 0.x MToon + VRM 1.0 MToon)
                base_col = (0.95, 0.93, 0.94, 1.0)
                tex_arr = None
                alpha_mode = "OPAQUE"
                alpha_cutoff = 0.5
                double_sided = False
                is_outline = False

                mat_idx = prim.get("material")
                if mat_idx is not None and 0 <= int(mat_idx) < len(materials):
                    m_idx_int = int(mat_idx)
                    mat = materials[m_idx_int]
                    mat_name_low = str(mat.get("name", "")).lower()
                    if "outline" in mat_name_low:
                        is_outline = True

                    alpha_mode = str(mat.get("alphaMode", "OPAQUE")).upper()
                    alpha_cutoff = float(mat.get("alphaCutoff", 0.5))
                    double_sided = bool(mat.get("doubleSided", False))

                    pbr = mat.get("pbrMetallicRoughness", {})
                    if isinstance(pbr, dict):
                        bcf = pbr.get("baseColorFactor")
                        if isinstance(bcf, list) and len(bcf) >= 3:
                            base_col = (
                                float(bcf[0]),
                                float(bcf[1]),
                                float(bcf[2]),
                                float(bcf[3]) if len(bcf) > 3 else 1.0,
                            )
                        bct = pbr.get("baseColorTexture")
                        if isinstance(bct, dict) and "index" in bct:
                            tex_arr = textures_rgba.get(int(bct["index"]))

                    if m_idx_int < len(vrm_mat_props):
                        vmp = vrm_mat_props[m_idx_int]
                        if isinstance(vmp, dict):
                            v_props = vmp.get("vectorProperties", {})
                            if isinstance(v_props, dict) and "_Color" in v_props:
                                c_vec = v_props["_Color"]
                                if isinstance(c_vec, list) and len(c_vec) >= 3:
                                    base_col = (
                                        float(c_vec[0]),
                                        float(c_vec[1]),
                                        float(c_vec[2]),
                                        float(c_vec[3]) if len(c_vec) > 3 else 1.0,
                                    )
                            f_props = vmp.get("floatProperties", {})
                            if isinstance(f_props, dict):
                                if "_Cutoff" in f_props:
                                    alpha_cutoff = float(f_props["_Cutoff"])
                                blend_mode = int(f_props.get("_BlendMode", 0))
                                if blend_mode == 1:
                                    alpha_mode = "MASK"
                                elif blend_mode in (2, 3):
                                    alpha_mode = "BLEND"
                                cull_mode = int(f_props.get("_CullMode", 2))
                                if cull_mode == 0:
                                    double_sided = True
                            t_props = vmp.get("textureProperties", {})
                            if tex_arr is None and isinstance(t_props, dict) and "_MainTex" in t_props:
                                tex_arr = textures_rgba.get(int(t_props["_MainTex"]))

                if is_outline or "outline" in mesh_name_low:
                    continue

                self.primitives.append(
                    VRMPrimitive(
                        positions=pos,
                        normals=norm,
                        uvs=uv,
                        joints=joints,
                        weights=weights,
                        indices=tri_indices,
                        base_color=base_col,
                        texture_rgba=tex_arr,
                        alpha_mode=alpha_mode,
                        alpha_cutoff=alpha_cutoff,
                        double_sided=double_sided,
                        is_outline_or_hidden=is_outline,
                        skin_index=sk_idx,
                        node_index=n_idx,
                    )
                )

    def _detect_forward_axis(self) -> None:
        global_mats = self.compute_global_node_matrices({})
        if "leftFoot" in self.human_bones and "leftToes" in self.human_bones:
            f_z = global_mats[self.human_bones["leftFoot"]][2, 3]
            t_z = global_mats[self.human_bones["leftToes"]][2, 3]
            if abs(t_z - f_z) > 0.005:
                self.forward_sign_z = 1.0 if (t_z > f_z) else -1.0
        else:
            self.forward_sign_z = 1.0 if self.vrm_version == "1.0" else -1.0

        # Detect lateral Left-Right X axis sign directly from bind pose (`leftUpperArm` vs `rightUpperArm`)
        if "leftUpperArm" in self.human_bones and "rightUpperArm" in self.human_bones:
            lx = global_mats[self.human_bones["leftUpperArm"]][0, 3]
            rx = global_mats[self.human_bones["rightUpperArm"]][0, 3]
            if abs(lx - rx) > 0.005:
                self.left_sign_x = 1.0 if (lx > rx) else -1.0
            else:
                self.left_sign_x = self.forward_sign_z
        elif "leftUpperLeg" in self.human_bones and "rightUpperLeg" in self.human_bones:
            lx = global_mats[self.human_bones["leftUpperLeg"]][0, 3]
            rx = global_mats[self.human_bones["rightUpperLeg"]][0, 3]
            self.left_sign_x = 1.0 if (lx > rx) else -1.0
        else:
            self.left_sign_x = self.forward_sign_z

        # Measure standing bind-pose height so sitting/prone poses maintain consistent camera scale!
        if HAS_NUMPY and self.primitives:
            all_y = np.concatenate([p.positions[:, 1] for p in self.primitives if len(p.positions) > 0])
            if len(all_y) > 0:
                min_y = float(np.percentile(all_y, 0.5))
                max_y = float(np.percentile(all_y, 99.5))
                self.bind_char_height = max(0.55, max_y - min_y)
                self.bind_center_y = 0.5 * (min_y + max_y)

    def _detect_sibling_twist_bones(self) -> None:
        """
        Detects auxiliary twist/roll/helper bones that are parented as siblings of main limb bones
        (e.g. `UpperArm_Twist_L` under `Shoulder_L`, or `Thigh_Twist_L` under `Hips` on Booth avatars like Milfy)
        so they automatically follow their primary limb bone and never stay stuck in T-pose!
        """
        hb_nodes = set(self.human_bones.values())
        limb_pairs = [
            ("leftUpperArm", ("arm", "uparm", "upperarm", "shoulder", "twist", "roll")),
            ("rightUpperArm", ("arm", "uparm", "upperarm", "shoulder", "twist", "roll")),
            ("leftLowerArm", ("forearm", "lowarm", "lowerarm", "elbow", "hand", "wrist", "twist", "roll")),
            ("rightLowerArm", ("forearm", "lowarm", "lowerarm", "elbow", "hand", "wrist", "twist", "roll")),
            ("leftUpperLeg", ("thigh", "upleg", "upperleg", "leg", "hip", "twist", "roll")),
            ("rightUpperLeg", ("thigh", "upleg", "upperleg", "leg", "hip", "twist", "roll")),
            ("leftLowerLeg", ("calf", "shin", "lowleg", "lowerleg", "knee", "twist", "roll")),
            ("rightLowerLeg", ("calf", "shin", "lowleg", "lowerleg", "knee", "twist", "roll")),
        ]
        for b_name, kw_tuple in limb_pairs:
            b_idx = self.human_bones.get(b_name)
            if b_idx is None:
                continue
            p_idx = self.parent_of_node.get(b_idx)
            if p_idx is None:
                continue
            is_left = b_name.startswith("left")
            for cand_idx, nd in enumerate(self.nodes):
                if cand_idx in hb_nodes or self.parent_of_node.get(cand_idx) != p_idx:
                    continue
                nm = str(nd.get("name", "")).lower()
                if any(bad in nm for bad in ("skirt", "hair", "breast", "bust", "oppai", "tail", "wing", "ribbon", "cloth", "cape")):
                    continue
                if is_left and any(r_tok in nm for r_tok in ("right", "_r", ".r", "r_")):
                    continue
                if (not is_left) and any(l_tok in nm for l_tok in ("left", "_l", ".l", "l_")):
                    continue
                if any(kw in nm for kw in kw_tuple):
                    self.sibling_twist_Followers[cand_idx] = (b_idx, 1.0)

    def _reconcile_skin_ibms_with_bind_pose(self) -> None:
        """
        Ensures every skin joint's InverseBindMatrix is 100% consistent with `bind_global_mats`
        when the mesh is in world bind space so rotating a bone NEVER dislocates a joint pivot!
        """
        if not HAS_NUMPY:
            return
        for s_idx, sk in enumerate(self.skins):
            joints = sk.get("joints", [])
            ibms = self.skin_ibms.get(s_idx)
            if not joints or ibms is None:
                continue
            for j_slot, node_idx in enumerate(joints):
                n_i = int(node_idx)
                if n_i in self.bind_global_mats and j_slot < len(ibms):
                    b_mat = self.bind_global_mats[n_i]
                    prod = b_mat @ ibms[j_slot]
                    # If prod has rotation/translation drift from identity (or if IBM was uninitialized), use exact inv(b_mat)
                    rot_err = float(np.max(np.abs(prod[:3, :3] - np.eye(3, dtype=np.float32))))
                    trans_err = float(np.max(np.abs(prod[:3, 3])))
                    if rot_err < 0.25 and trans_err < 0.50:
                        try:
                            ibms[j_slot] = np.linalg.inv(b_mat).astype(np.float32)
                        except Exception:
                            pass

    def compute_global_node_matrices(
        self,
        world_rot_deltas: Dict[int, Tuple[float, float, float, float]],
        hips_pos_offset: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    ) -> Dict[int, "np.ndarray"]:
        """
        Computes 4x4 world transform matrices for all nodes.
        Each entry in `world_rot_deltas[node_idx]` is a rotation delta defined in
        Character World T-Pose Space, which is automatically conjugated by `bind_world_rotations[node_idx]`
        into the bone's local node frame so bones with non-identity rest roll never twist!
        """
        hips_node = self.human_bones.get("hips", -1)
        memo: Dict[int, "np.ndarray"] = {}

        def _get_global(n_idx: int) -> "np.ndarray":
            if n_idx in memo:
                return memo[n_idx]
            t = self.rest_translations[n_idx]
            if n_idx == hips_node and (hips_pos_offset[0] != 0.0 or hips_pos_offset[1] != 0.0 or hips_pos_offset[2] != 0.0):
                t = (t[0] + hips_pos_offset[0], t[1] + hips_pos_offset[1], t[2] + hips_pos_offset[2])
            r_rest = self.rest_rotations[n_idx]
            if n_idx in world_rot_deltas:
                q_world_delta = world_rot_deltas[n_idx]
                q_bind_w = self.bind_world_rotations.get(n_idx, (0.0, 0.0, 0.0, 1.0))
                q_bind_w_inv = quat_conjugate(q_bind_w)
                q_local_delta = quat_mul(quat_mul(q_bind_w_inv, q_world_delta), q_bind_w)
                r = quat_mul(r_rest, q_local_delta)
            else:
                r = r_rest
            s = self.rest_scales[n_idx]
            local_m = trs_to_mat4(t, r, s)
            p_idx = self.parent_of_node.get(n_idx)
            if p_idx is not None and p_idx != n_idx:
                global_m = _get_global(p_idx) @ local_m
            else:
                global_m = local_m.copy()
            memo[n_idx] = global_m
            return global_m

        for i in range(len(self.nodes)):
            _get_global(i)
        return memo


# ==============================================================================
# 5. 93-CHANNEL HUMANOID MUSCLE -> VRM WORLD-SPACE BONE ROTATION SOLVER
# ==============================================================================

def _map_hip_front_back_deg(val: float) -> float:
    """
    Piecewise asymmetric hip flexion/extension mapping around Unity standing rest=0.55:
    - `val == 0.55` -> `0.0 deg` (standing straight)
    - `val == +1.00` -> `+90.0 deg` (sitting / high leg lift forward)
    - `val == 0.00` -> `-16.0 deg` (gentle neutral/backward stance)
    - `val == -1.00` -> `-42.0 deg` (anatomical backward extension limit)
    """
    v = max(-1.0, min(1.0, val))
    if v >= 0.55:
        return ((v - 0.55) / 0.45) * 90.0
    return ((v - 0.55) / 1.55) * 42.0


def _map_arm_down_up_deg(val: float) -> float:
    """
    Piecewise asymmetric Unity HumanTrait `Arm Down-Up` mapping from T-Pose (`0 deg`):
    - `val == -0.50` (VRChat standing rest) -> `-66.0 deg` (arms hang naturally beside waist/hips, not sticking out at 45 deg!)
    - `val == -1.00` -> `-88.0 deg` (adducted against torso)
    - `val ==  0.00` -> `0.0 deg` (horizontal T-pose)
    - `val == +1.00` -> `+95.0 deg` (raised overhead)
    """
    v = max(-1.0, min(1.0, val))
    if v >= 0.0:
        return v * 95.0
    if v >= -0.50:
        return (v / 0.50) * 66.0
    return -66.0 + ((v + 0.50) / 0.50) * 22.0


def map_93_channels_to_vrm_node_rotations(
    vrm: VRMModel,
    ch_values: Dict[int, float],
) -> Tuple[Dict[int, Tuple[float, float, float, float]], Tuple[float, float, float]]:
    """
    Converts Minito_OSCPOSE's 93 Humanoid Muscle & Root Pose channels (`1..93`)
    into Character World-Space rotation deltas for the VRM's Humanoid bone nodes!
    Self-calibrates using both `vrm.forward_sign_z` (`fz`) and `vrm.left_sign_x` (`lx`)
    so rotations match VRChat / Unity Humanoid Mecanim 1:1 on both VRM 0.x and VRM 1.0 models!
    """
    hb = vrm.human_bones
    fz = float(getattr(vrm, "forward_sign_z", -1.0))  # -1.0 for VRM 0.x (-Z forward), +1.0 for VRM 1.0 (+Z forward)
    lx = float(getattr(vrm, "left_sign_x", fz))       # -1.0 for VRM 0.x (Left is -X), +1.0 for VRM 1.0 (Left is +X)
    rh = fz * lx                                      # +1.0 on all right-handed models

    def _ch(cid: int, default: float = 0.0) -> float:
        raw = float(ch_values.get(cid, default))
        return max(-1.0, min(1.0, raw))

    world_deltas: Dict[int, Tuple[float, float, float, float]] = {}

    def _set_vertical_bone(bone_name: str, pitch_x: float, yaw_twist_y: float, roll_z: float) -> None:
        if bone_name in hb:
            world_deltas[hb[bone_name]] = quat_for_vertical_bone_deg(pitch_x, yaw_twist_y, roll_z)

    def _set_arm_bone(bone_name: str, twist_x: float, fb_yaw_y: float, du_roll_z: float) -> None:
        if bone_name in hb:
            world_deltas[hb[bone_name]] = quat_for_horizontal_arm_deg(twist_x, fb_yaw_y, du_roll_z)

    # 1. Root Orientation (CH90 Pitch, CH91 Roll, CH92 Yaw) & Root Height (CH93)
    root_pitch_deg = _ch(90, 0.0) * 180.0 * fz
    root_roll_deg = _ch(91, 0.0) * 180.0 * lx
    root_yaw_deg = -_ch(92, 0.0) * 180.0 * rh
    root_height_m = _ch(93, 0.0) * 0.65

    if "hips" in hb:
        world_deltas[hb["hips"]] = quat_from_euler_yxz_deg(root_pitch_deg, root_yaw_deg, root_roll_deg)

    # 2. Torso & Head (Channels 1..15) — Vertical +Y bones
    # In Unity HumanTrait (and when lying prone/supine):
    # - Spine/Chest Front-Back & Neck/Head Nod Down-Up:
    #   Notice in our sample & VRChat Animator convention: when RootPitch > 0.35 (Prone face-down),
    #   negative Spine/Chest/Neck/Head values were authored to arch the upper body UP, whereas in standing/gimbal
    #   positive Head Nod (+1) looks UP (backward `-Fwd`, `pitch_x = +val * deg * (-fz)`).
    is_prone_pose = (_ch(90, 0.0) > 0.30 and (_ch(1, 0.0) < -0.15 or _ch(4, 0.0) < -0.15))
    pitch_sign = fz if is_prone_pose else (-fz)

    _set_vertical_bone("spine", _ch(1) * 32.0 * pitch_sign, -_ch(3) * 30.0 * rh, _ch(2) * 28.0 * lx)
    _set_vertical_bone("chest", _ch(4) * 30.0 * pitch_sign, -_ch(6) * 28.0 * rh, _ch(5) * 26.0 * lx)
    _set_vertical_bone("upperChest", _ch(7) * 22.0 * pitch_sign, -_ch(9) * 22.0 * rh, _ch(8) * 20.0 * lx)
    _set_vertical_bone("neck", _ch(10) * 28.0 * pitch_sign, -_ch(12) * 30.0 * rh, _ch(11) * 25.0 * lx)
    _set_vertical_bone("head", _ch(13) * 35.0 * pitch_sign, -_ch(15) * 40.0 * rh, _ch(14) * 30.0 * lx)

    # 3. Left & Right Legs (Channels 16..31) — Vertical -Y bones
    l_hip_fb = _map_hip_front_back_deg(_ch(16, 0.55)) * (-fz)
    l_hip_io = _ch(17, 0.0) * 42.0 * lx
    l_hip_tw = _ch(18, 0.0) * 40.0 * rh
    _set_vertical_bone("leftUpperLeg", l_hip_fb, l_hip_tw, l_hip_io)

    l_knee_bend = max(0.0, min(1.0, (1.0 - _ch(19, 1.0)) * 0.5)) * 132.0 * fz
    l_knee_tw = _ch(20, 0.0) * 32.0 * rh
    _set_vertical_bone("leftLowerLeg", l_knee_bend, l_knee_tw, 0.0)
    _set_vertical_bone("leftFoot", _ch(21, 0.0) * 42.0 * (-fz), _ch(22, 0.0) * 24.0 * rh, 0.0)
    _set_vertical_bone("leftToes", _ch(23, 0.0) * 32.0 * (-fz), 0.0, 0.0)

    r_hip_fb = _map_hip_front_back_deg(_ch(24, 0.55)) * (-fz)
    r_hip_io = -_ch(25, 0.0) * 42.0 * lx
    r_hip_tw = -_ch(26, 0.0) * 40.0 * rh
    _set_vertical_bone("rightUpperLeg", r_hip_fb, r_hip_tw, r_hip_io)

    r_knee_bend = max(0.0, min(1.0, (1.0 - _ch(27, 1.0)) * 0.5)) * 132.0 * fz
    r_knee_tw = -_ch(28, 0.0) * 32.0 * rh
    _set_vertical_bone("rightLowerLeg", r_knee_bend, r_knee_tw, 0.0)
    _set_vertical_bone("rightFoot", _ch(29, 0.0) * 42.0 * (-fz), -_ch(30, 0.0) * 24.0 * rh, 0.0)
    _set_vertical_bone("rightToes", _ch(31, 0.0) * 32.0 * (-fz), 0.0, 0.0)

    # 4. Left & Right Arms (Channels 32..49) — Horizontal ±X bones (Left=(lx,0,0), Right=(-lx,0,0))
    _set_arm_bone("leftShoulder", 0.0, _ch(33, 0.0) * 18.0 * (-rh), _ch(32, 0.0) * 18.0 * lx)
    l_arm_du = _map_arm_down_up_deg(_ch(34, -0.50)) * lx
    l_arm_fb = _ch(35, 0.0) * 82.0 * (-rh)
    l_arm_tw = _ch(36, 0.0) * 65.0 * (-fz)
    _set_arm_bone("leftUpperArm", l_arm_tw, l_arm_fb, l_arm_du)

    l_elbow_bend = max(0.0, min(1.0, (1.0 - _ch(37, 0.90)) * 0.5)) * 136.0 * (-rh)
    l_elbow_tw = _ch(38, 0.0) * 65.0 * (-fz)
    _set_arm_bone("leftLowerArm", l_elbow_tw, l_elbow_bend, 0.0)
    _set_arm_bone("leftHand", 0.0, _ch(40, 0.0) * 35.0 * (-rh), _ch(39, 0.0) * 50.0 * lx)

    _set_arm_bone("rightShoulder", 0.0, _ch(42, 0.0) * 18.0 * rh, -_ch(41, 0.0) * 18.0 * lx)
    r_arm_du = -_map_arm_down_up_deg(_ch(43, -0.50)) * lx
    r_arm_fb = _ch(44, 0.0) * 82.0 * rh
    r_arm_tw = _ch(45, 0.0) * 65.0 * (-fz)
    _set_arm_bone("rightUpperArm", r_arm_tw, r_arm_fb, r_arm_du)

    r_elbow_bend = max(0.0, min(1.0, (1.0 - _ch(46, 0.90)) * 0.5)) * 136.0 * rh
    r_elbow_tw = _ch(47, 0.0) * 65.0 * (-fz)
    _set_arm_bone("rightLowerArm", r_elbow_tw, r_elbow_bend, 0.0)
    _set_arm_bone("rightHand", 0.0, _ch(49, 0.0) * 35.0 * rh, -_ch(48, 0.0) * 50.0 * lx)

    # 5. Left & Right Hand Fingers (Channels 50..89)
    finger_names = ["Thumb", "Index", "Middle", "Ring", "Little"]
    ch_cursor = 50
    for side_cap, side_sign in (("left", 1.0), ("right", -1.0)):
        for f_name in finger_names:
            s1 = _ch(ch_cursor + 0, 0.65)
            sp = _ch(ch_cursor + 1, 0.0)
            s2 = _ch(ch_cursor + 2, 0.65)
            s3 = _ch(ch_cursor + 3, 0.65)
            ch_cursor += 4

            curl1 = -(0.65 - s1) * 48.0 * side_sign * lx
            curl2 = -(0.65 - s2) * 52.0 * side_sign * lx
            curl3 = -(0.65 - s3) * 48.0 * side_sign * lx
            spread_deg = sp * 20.0 * side_sign * (-rh)

            _set_arm_bone(f"{side_cap}{f_name}Proximal", 0.0, spread_deg, curl1)
            _set_arm_bone(f"{side_cap}{f_name}Intermediate", 0.0, 0.0, curl2)
            _set_arm_bone(f"{side_cap}{f_name}Distal", 0.0, 0.0, curl3)

    # 6. Copy limb rotations onto any sibling auxiliary/twist bones so they never stay stuck in T-pose!
    for aux_node, (target_limb_node, _weight) in getattr(vrm, "sibling_twist_Followers", {}).items():
        if target_limb_node in world_deltas and aux_node not in world_deltas:
            world_deltas[aux_node] = world_deltas[target_limb_node]

    return world_deltas, (0.0, root_height_m, 0.0)


# ==============================================================================
# 6. WATERTIGHT PER-PIXEL Z-BUFFER + BARYCENTRIC UV TEXTURE & GOURAUD RENDERER
# ==============================================================================

# Pre-allocated float32 barycentric grids for fast watertight rasterization
_GRID_3X3 = np.meshgrid(np.arange(3, dtype=np.float32), np.arange(3, dtype=np.float32)) if HAS_NUMPY else (None, None)
_GX3 = _GRID_3X3[0].ravel()[None, :] if HAS_NUMPY else None
_GY3 = _GRID_3X3[1].ravel()[None, :] if HAS_NUMPY else None

_GRID_7X7 = np.meshgrid(np.arange(7, dtype=np.float32), np.arange(7, dtype=np.float32)) if HAS_NUMPY else (None, None)
_GX7 = _GRID_7X7[0].ravel()[None, :] if HAS_NUMPY else None
_GY7 = _GRID_7X7[1].ravel()[None, :] if HAS_NUMPY else None

_GRID_14X14 = np.meshgrid(np.arange(14, dtype=np.float32), np.arange(14, dtype=np.float32)) if HAS_NUMPY else (None, None)
_GX14 = _GRID_14X14[0].ravel()[None, :] if HAS_NUMPY else None
_GY14 = _GRID_14X14[1].ravel()[None, :] if HAS_NUMPY else None

_GRID_36X36 = np.meshgrid(np.arange(36, dtype=np.float32), np.arange(36, dtype=np.float32)) if HAS_NUMPY else (None, None)
_GX36 = _GRID_36X36[0].ravel()[None, :] if HAS_NUMPY else None
_GY36 = _GRID_36X36[1].ravel()[None, :] if HAS_NUMPY else None


def _sample_uv_and_shade_pixels(
    w0: "np.ndarray",
    w1: "np.ndarray",
    w2: "np.ndarray",
    tri_ids: "np.ndarray",
    tri_rgb: "np.ndarray",
    tri_shades: Optional["np.ndarray"],
    tri_uvs: Optional["np.ndarray"],
    tex_rgba: Optional["np.ndarray"],
    base_color_rgb: Optional["np.ndarray"],
    alpha_cutoff_u8: float,
) -> Tuple["np.ndarray", Optional["np.ndarray"]]:
    """
    Vectorized per-pixel barycentric UV texture sampler + Gouraud MToon shading interpolator:
      - Interpolates smooth vertex lighting `shade = w0*s0 + w1*s1 + w2*s2` across every pixel.
      - Interpolates UV coordinates `u = w0*u0 + w1*u1 + w2*u2`, `v = w0*v0 + w1*v1 + w2*v2`.
      - Samples `tex_rgba` at full native texture resolution and performs alpha cutout (`alpha >= cutoff`).
    """
    if tri_shades is not None:
        s = tri_shades[tri_ids]
        shade = (w0 * s[:, 0] + w1 * s[:, 1] + w2 * s[:, 2])[:, None]
    else:
        shade = np.float32(1.0)

    if tri_uvs is not None and tex_rgba is not None:
        uv = tri_uvs[tri_ids]
        u = w0 * uv[:, 0, 0] + w1 * uv[:, 1, 0] + w2 * uv[:, 2, 0]
        v = w0 * uv[:, 0, 1] + w1 * uv[:, 1, 1] + w2 * uv[:, 2, 1]
        u_wrap = u - np.floor(u)
        v_wrap = v - np.floor(v)
        th, tw = tex_rgba.shape[0], tex_rgba.shape[1]
        ux = np.clip((u_wrap * np.float32(tw - 1) + np.float32(0.5)).astype(np.int32), 0, tw - 1)
        vy = np.clip((v_wrap * np.float32(th - 1) + np.float32(0.5)).astype(np.int32), 0, th - 1)
        sampled = tex_rgba[vy, ux]  # (P, 4) uint8

        keep_mask = (sampled[:, 3] >= alpha_cutoff_u8) if alpha_cutoff_u8 > 0.0 else None
        bc = base_color_rgb[None, :] if base_color_rgb is not None else np.float32(1.0)
        rgb_f = sampled[:, :3].astype(np.float32) * (bc * shade)
        rgb_u8 = np.clip(rgb_f, 0.0, 255.0).astype(np.uint8)
        return rgb_u8, keep_mask

    rgb_f = tri_rgb[tri_ids].astype(np.float32) * shade
    rgb_u8 = np.clip(rgb_f, 0.0, 255.0).astype(np.uint8)
    return rgb_u8, None


def _rasterize_triangles_watertight_zbuffer(
    sx: "np.ndarray",       # (T, 3) float32 screen X
    sy: "np.ndarray",       # (T, 3) float32 screen Y
    sz: "np.ndarray",       # (T, 3) float32 camera Z (larger = closer to camera)
    tri_rgb: "np.ndarray",  # (T, 3) uint8/float32 base RGB
    width: int,
    height: int,
    bg_rgba: "np.ndarray",  # (height, width, 4) uint8 pre-rendered background with shadow
    tri_shades: Optional["np.ndarray"] = None,      # (T, 3) float32 per-vertex MToon shade
    tri_uvs: Optional["np.ndarray"] = None,         # (T, 3, 2) float32 per-vertex UVs
    tex_rgba: Optional["np.ndarray"] = None,        # (TH, TW, 4) uint8 texture
    base_color_rgb: Optional["np.ndarray"] = None,  # (3,) float32 0..1
    alpha_cutoff_u8: float = 0.0,
    z_col_buf: Optional["np.ndarray"] = None,
    z_all_min_override: Optional[float] = None,
    z_span_override: Optional[float] = None,
    finalize_image: bool = True,
    yield_sleep: bool = False,
) -> "np.ndarray":
    """
    Watertight per-pixel 64-bit Z-buffer triangle rasterizer in pure NumPy (Float32 + 1D Flat Indexed).
    - Renders 100% of triangles (`tri_stride = 1` — zero skipped triangles, never shattered!).
    - Interpolates exact per-pixel depth `z(x, y) = w0*z0 + w1*z1 + w2*z2` inside every triangle.
    - Interpolates per-pixel barycentric UV coordinates `(u, v)` on full-resolution textures and per-pixel Gouraud shading.
    - Performs per-pixel alpha cutout (`alpha >= cutoff`) so eyelashes, eyebrows, hair cards, and
      facial decals never draw opaque boxes or lose triangles.
    """
    if z_col_buf is None:
        z_col_buf = np.zeros((height, width), dtype=np.int64)
    z_flat = z_col_buf.ravel()

    x0, x1, x2 = sx[:, 0], sx[:, 1], sx[:, 2]
    y0, y1, y2 = sy[:, 0], sy[:, 1], sy[:, 2]
    z0, z1, z2 = sz[:, 0], sz[:, 1], sz[:, 2]

    area2 = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)

    min_xf = np.clip(np.floor(np.minimum(x0, np.minimum(x1, x2))), 0.0, float(width - 1))
    max_xf = np.clip(np.ceil(np.maximum(x0, np.maximum(x1, x2))), 0.0, float(width - 1))
    min_yf = np.clip(np.floor(np.minimum(y0, np.minimum(y1, y2))), 0.0, float(height - 1))
    max_yf = np.clip(np.ceil(np.maximum(y0, np.maximum(y1, y2))), 0.0, float(height - 1))

    in_view = (max_xf >= 0.0) & (min_xf < width) & (max_yf >= 0.0) & (min_yf < height)
    v_idx = np.where(in_view)[0]
    if len(v_idx) == 0:
        if not finalize_image:
            return bg_rgba
        out_img = bg_rgba.copy()
        hit_mask = z_col_buf > 0
        out_img[hit_mask, 0] = ((z_col_buf[hit_mask] >> 16) & 0xFF).astype(np.uint8)
        out_img[hit_mask, 1] = ((z_col_buf[hit_mask] >> 8) & 0xFF).astype(np.uint8)
        out_img[hit_mask, 2] = (z_col_buf[hit_mask] & 0xFF).astype(np.uint8)
        out_img[hit_mask, 3] = 255
        return out_img

    x0, x1, x2 = x0[v_idx], x1[v_idx], x2[v_idx]
    y0, y1, y2 = y0[v_idx], y1[v_idx], y2[v_idx]
    z0, z1, z2 = z0[v_idx], z1[v_idx], z2[v_idx]
    cols = tri_rgb[v_idx]
    shades_v = tri_shades[v_idx] if tri_shades is not None else None
    uvs_v = tri_uvs[v_idx] if tri_uvs is not None else None
    min_xf, max_xf = min_xf[v_idx], max_xf[v_idx]
    min_yf, max_yf = min_yf[v_idx], max_yf[v_idx]
    area2 = area2[v_idx]

    z_all_min = z_all_min_override if z_all_min_override is not None else float(min(z0.min(), z1.min(), z2.min()))
    z_span = z_span_override if z_span_override is not None else max(1e-5, float(max(z0.max(), z1.max(), z2.max())) - z_all_min)
    z_scale = np.float32(16000000.0 / z_span)
    z_min_f32 = np.float32(z_all_min)

    def _pack_z_rgb(z_vals: "np.ndarray", rgb_vals: "np.ndarray") -> "np.ndarray":
        zq = np.clip(((z_vals - z_min_f32) * z_scale) + np.float32(100.0), 1.0, 16777000.0).astype(np.int64)
        return (
            (zq << 24)
            | (rgb_vals[:, 0].astype(np.int64) << 16)
            | (rgb_vals[:, 1].astype(np.int64) << 8)
            | rgb_vals[:, 2].astype(np.int64)
        )

    # Step 1: Vectorized centroid + vertex + edge-midpoint splat so sub-pixel micro-triangles are 100% watertight
    n_vis = len(x0)
    all_t_ids = np.arange(n_vis, dtype=np.int32)
    w_third = np.full(n_vis, 1.0 / 3.0, dtype=np.float32)
    rgb_c, keep_c = _sample_uv_and_shade_pixels(
        w_third, w_third, w_third, all_t_ids, cols, shades_v, uvs_v, tex_rgba, base_color_rgb, alpha_cutoff_u8
    )
    cx_arr = (x0 + x1 + x2) * np.float32(1.0 / 3.0)
    cy_arr = (y0 + y1 + y2) * np.float32(1.0 / 3.0)
    cz_arr = (z0 + z1 + z2) * np.float32(1.0 / 3.0)
    valid_c = keep_c if keep_c is not None else slice(None)
    packed_c = _pack_z_rgb(cz_arr[valid_c], rgb_c[valid_c])
    vx0, vy0 = x0[valid_c], y0[valid_c]
    vx1, vy1 = x1[valid_c], y1[valid_c]
    vx2, vy2 = x2[valid_c], y2[valid_c]
    for px_arr, py_arr in (
        (cx_arr[valid_c], cy_arr[valid_c]),
        (vx0, vy0),
        (vx1, vy1),
        (vx2, vy2),
        ((vx0 + vx1) * np.float32(0.5), (vy0 + vy1) * np.float32(0.5)),
        ((vx1 + vx2) * np.float32(0.5), (vy1 + vy2) * np.float32(0.5)),
        ((vx2 + vx0) * np.float32(0.5), (vy2 + vy0) * np.float32(0.5)),
    ):
        ix = np.clip((px_arr + np.float32(0.5)).astype(np.int32), 0, width - 1)
        iy = np.clip((py_arr + np.float32(0.5)).astype(np.int32), 0, height - 1)
        np.maximum.at(z_flat, iy * width + ix, packed_c)

    # Step 2: Vectorized Barycentric Z-Buffer fill in pure float32 across 4 tight bounding-box tiers
    non_deg = np.abs(area2) > 1e-4
    bw = max_xf - min_xf + np.float32(1.0)
    bh = max_yf - min_yf + np.float32(1.0)
    inv_area = np.where(non_deg, 1.0 / np.where(non_deg, area2, 1.0), 0.0).astype(np.float32)

    def _run_grid_tier(t_indices: "np.ndarray", gx_f: "np.ndarray", gy_f: "np.ndarray", chunk_sz: int, tol: float) -> None:
        tol_f32 = np.float32(tol)
        for c_start in range(0, len(t_indices), chunk_sz):
            sub = t_indices[c_start : c_start + chunk_sz]
            px = min_xf[sub, None] + gx_f
            py = min_yf[sub, None] + gy_f
            in_box = (px <= max_xf[sub, None]) & (py <= max_yf[sub, None])

            sx0, sy0 = x0[sub, None], y0[sub, None]
            sx1, sy1 = x1[sub, None], y1[sub, None]
            sx2, sy2 = x2[sub, None], y2[sub, None]
            ia = inv_area[sub, None]

            w0 = ((sx1 - px) * (sy2 - py) - (sy1 - py) * (sx2 - px)) * ia
            w1 = ((sx2 - px) * (sy0 - py) - (sy2 - py) * (sx0 - px)) * ia
            w2 = np.float32(1.0) - w0 - w1

            inside = in_box & (w0 >= tol_f32) & (w1 >= tol_f32) & (w2 >= tol_f32)
            t_rows, s_cols = np.where(inside)
            if len(t_rows) > 0:
                hit_x = px[t_rows, s_cols].astype(np.int32)
                hit_y = py[t_rows, s_cols].astype(np.int32)
                tri_ids = sub[t_rows]
                w0_hit = w0[t_rows, s_cols]
                w1_hit = w1[t_rows, s_cols]
                w2_hit = w2[t_rows, s_cols]

                z_interp = w0_hit * z0[tri_ids] + w1_hit * z1[tri_ids] + w2_hit * z2[tri_ids]
                rgb_hit, keep_hit = _sample_uv_and_shade_pixels(
                    w0_hit, w1_hit, w2_hit, tri_ids, cols, shades_v, uvs_v, tex_rgba, base_color_rgb, alpha_cutoff_u8
                )
                if keep_hit is not None:
                    if not np.any(keep_hit):
                        continue
                    hit_x = hit_x[keep_hit]
                    hit_y = hit_y[keep_hit]
                    z_interp = z_interp[keep_hit]
                    rgb_hit = rgb_hit[keep_hit]

                hit_packed = _pack_z_rgb(z_interp, rgb_hit)
                np.maximum.at(z_flat, hit_y * width + hit_x, hit_packed)
            if yield_sleep:
                time.sleep(0.001)

    t3_mask = non_deg & ((bw > 1) | (bh > 1)) & (bw <= 3) & (bh <= 3)
    t7_mask = non_deg & (~t3_mask) & ((bw > 1) | (bh > 1)) & (bw <= 7) & (bh <= 7)
    t14_mask = non_deg & (~t3_mask) & (~t7_mask) & ((bw > 1) | (bh > 1)) & (bw <= 14) & (bh <= 14)
    t36_mask = non_deg & (~t3_mask) & (~t7_mask) & (~t14_mask) & ((bw > 1) | (bh > 1)) & (bw <= 36) & (bh <= 36)

    for mask_t, gx_f, gy_f, c_sz, tol in (
        (t3_mask, _GX3, _GY3, 15000, -0.045),
        (t7_mask, _GX7, _GY7, 8000, -0.038),
        (t14_mask, _GX14, _GY14, 3000, -0.032),
        (t36_mask, _GX36, _GY36, 600, -0.028),
    ):
        u_t = np.where(mask_t)[0]
        if len(u_t) > 0:
            _run_grid_tier(u_t, gx_f, gy_f, c_sz, tol)

    # Giant triangles (> 36px in width or height)
    large_idx = np.where(non_deg & (~t3_mask) & (~t7_mask) & (~t14_mask) & (~t36_mask) & ((bw > 1) | (bh > 1)))[0]
    for idx in large_idx:
        tx0, ty0, tz0 = x0[idx], y0[idx], z0[idx]
        tx1, ty1, tz1 = x1[idx], y1[idx], z1[idx]
        tx2, ty2, tz2 = x2[idx], y2[idx], z2[idx]
        ia = inv_area[idx]

        ys = np.arange(min_yf[idx], max_yf[idx] + 1.0, dtype=np.float32)[:, None]
        xs = np.arange(min_xf[idx], max_xf[idx] + 1.0, dtype=np.float32)[None, :]
        w0 = ((tx1 - xs) * (ty2 - ys) - (ty1 - ys) * (tx2 - xs)) * ia
        w1 = ((tx2 - xs) * (ty0 - ys) - (ty2 - ys) * (tx0 - xs)) * ia
        w2 = np.float32(1.0) - w0 - w1
        mask = (w0 >= -0.025) & (w1 >= -0.025) & (w2 >= -0.025)
        my, mx = np.where(mask)
        if len(my) > 0:
            w0_m = w0[my, mx]
            w1_m = w1[my, mx]
            w2_m = w2[my, mx]
            t_ids_m = np.full(len(my), idx, dtype=np.int32)
            z_pix = w0_m * tz0 + w1_m * tz1 + w2_m * tz2
            rgb_m, keep_m = _sample_uv_and_shade_pixels(
                w0_m, w1_m, w2_m, t_ids_m, cols, shades_v, uvs_v, tex_rgba, base_color_rgb, alpha_cutoff_u8
            )
            hit_y = int(min_yf[idx]) + my
            hit_x = int(min_xf[idx]) + mx
            if keep_m is not None:
                if not np.any(keep_m):
                    continue
                hit_y = hit_y[keep_m]
                hit_x = hit_x[keep_m]
                z_pix = z_pix[keep_m]
                rgb_m = rgb_m[keep_m]
            packed_m = _pack_z_rgb(z_pix, rgb_m)
            np.maximum.at(z_flat, hit_y * width + hit_x, packed_m)

    if not finalize_image:
        return bg_rgba

    out_img = bg_rgba.copy()
    hit_mask = z_col_buf > 0
    out_img[hit_mask, 0] = ((z_col_buf[hit_mask] >> 16) & 0xFF).astype(np.uint8)
    out_img[hit_mask, 1] = ((z_col_buf[hit_mask] >> 8) & 0xFF).astype(np.uint8)
    out_img[hit_mask, 2] = (z_col_buf[hit_mask] & 0xFF).astype(np.uint8)
    out_img[hit_mask, 3] = 255
    return out_img


class RealtimeVRMStageEngine:
    """
    Watertight High-Clarity Real-Time 3D VRM Stage Renderer:
      - Renders 100% of all VRM triangles (`zero skipped triangles` — eliminates mesh shattering/holes!).
      - Uses the full 64-bit per-pixel interpolated Z-buffer (`z = w0*z0 + w1*z1 + w2*z2`) and full-resolution
        VRM textures with per-pixel alpha cutout (`_MainTex` alpha respected for eyelashes, eyebrows, hair strands).
      - Supports 360-degree interactive camera orbit (`yaw_offset_deg`, `pitch_offset_deg`), zoom (`zoom`),
        and crisp resolution presets (`ultra_crisp` 360x226 SSAA, `native` 280x176 1:1, `balanced` 224x140, `fast` 180x114).
    """

    RESOLUTION_PRESETS: Dict[str, Tuple[int, int, int, str]] = {
        "ultra_crisp": (360, 226, 200000, "1.25x Ultra SSAA (360x226)"),
        "high": (360, 226, 200000, "1.25x Ultra SSAA (360x226)"),
        "native": (280, 176, 200000, "1:1 Native Crisp (280x176)"),
        "medium": (280, 176, 200000, "1:1 Native Crisp (280x176)"),
        "low": (240, 152, 200000, "0.85x Balanced (240x152)"),
        "balanced": (240, 152, 200000, "0.85x Balanced (240x152)"),
        "ultra_low": (196, 124, 200000, "0.70x Fast (196x124)"),
        "fast": (196, 124, 200000, "0.70x Fast (196x124)"),
    }

    def __init__(self, renderer: "VRMPoseThumbnailRenderer"):
        self.renderer = renderer
        self.vrm = renderer.vrm_model

    PRESET_SCALE_FACTORS: Dict[str, float] = {
        "ultra_crisp": 1.25,
        "high": 1.25,
        "native": 1.00,
        "medium": 1.00,
        "balanced": 0.85,
        "low": 0.85,
        "fast": 0.70,
        "ultra_low": 0.70,
    }

    def render_realtime_frame(
        self,
        ch_values: Dict[int, float],
        preset_key: str = "native",
        out_w: int = 280,
        out_h: int = 176,
        is_dark: bool = True,
        yaw_offset_deg: float = 0.0,
        pitch_offset_deg: float = 0.0,
        zoom: float = 1.0,
        mirror_view: bool = False,
    ) -> Tuple["Image.Image", float]:
        t_start = time.perf_counter()
        scale_f = self.PRESET_SCALE_FACTORS.get(preset_key, 1.00)
        max_dim_by_preset = {
            "ultra_crisp": 480,
            "high": 480,
            "native": 390,
            "medium": 390,
            "balanced": 310,
            "low": 310,
            "fast": 240,
            "ultra_low": 240,
        }
        max_internal_dim = max_dim_by_preset.get(preset_key, 390)
        rw = max(120, int(round(out_w * scale_f)))
        rh = max(90, int(round(out_h * scale_f)))
        if max(rw, rh) > max_internal_dim:
            clamp_ratio = max_internal_dim / float(max(rw, rh))
            rw = max(120, int(round(rw * clamp_ratio)))
            rh = max(90, int(round(rh * clamp_ratio)))
        pil_rgba = self.renderer.render_pose_pil_image(
            ch_values,
            width=rw,
            height=rh,
            is_dark=is_dark,
            corner_radius=8,
            yaw_offset_deg=yaw_offset_deg,
            pitch_offset_deg=pitch_offset_deg,
            zoom=zoom,
            supersample_override=1,
            yield_sleep=False,
            mirror_view=mirror_view,
        )
        if (rw, rh) != (out_w, out_h):
            pil_rgba = pil_rgba.resize((out_w, out_h), Image.Resampling.LANCZOS)
        elapsed_ms = (time.perf_counter() - t_start) * 1000.0
        return pil_rgba, elapsed_ms


class VRMPoseThumbnailRenderer:
    """
    Renders anti-aliased RGBA rounded pose preview thumbnails using the loaded `.vrm`
    model deformed by the `.anim`'s 93 Humanoid channels!
    """

    def __init__(self, vrm_path: Optional[str] = None, lazy_load: bool = False):
        self._lock = threading.RLock()
        self._preferred_vrm_path: Optional[str] = vrm_path
        self.vrm_path: Optional[str] = None
        self.vrm_model: Optional[VRMModel] = None
        self._rt_engine: Optional[RealtimeVRMStageEngine] = None
        self._mask_overlay_cache: Dict[Tuple[int, int, int, bool, int], Tuple["Image.Image", "Image.Image"]] = {}
        self._load_error: Optional[str] = None
        self._loaded_once: bool = False
        if not lazy_load:
            self.ensure_vrm_loaded()

    def ensure_vrm_loaded(self) -> Optional[VRMModel]:
        with self._lock:
            if not self._loaded_once:
                self._loaded_once = True
                self.vrm_path = discover_vrm_model_path(preferred_path=self._preferred_vrm_path, auto_create_proxy=True)
                if self.vrm_path and os.path.isfile(self.vrm_path):
                    try:
                        self.vrm_model = VRMModel(self.vrm_path)
                    except Exception as exc:
                        self._load_error = str(exc)
            return self.vrm_model

    def reload_vrm_model(self, vrm_path: Optional[str] = None) -> Optional[VRMModel]:
        with self._lock:
            self._preferred_vrm_path = vrm_path
            self._loaded_once = True
            self.vrm_path = discover_vrm_model_path(preferred_path=vrm_path, auto_create_proxy=True)
            self.vrm_model = None
            self._rt_engine = None
            if self.vrm_path and os.path.isfile(self.vrm_path):
                try:
                    self.vrm_model = VRMModel(self.vrm_path)
                except Exception as exc:
                    self._load_error = str(exc)
            return self.vrm_model

    def get_realtime_stage_engine(self) -> Optional[RealtimeVRMStageEngine]:
        with self._lock:
            vrm = self.ensure_vrm_loaded()
            if vrm is None or not HAS_NUMPY:
                return None
            if self._rt_engine is None or self._rt_engine.vrm is not vrm:
                self._rt_engine = RealtimeVRMStageEngine(self)
            return self._rt_engine

    def get_model_summary(self) -> str:
        self.ensure_vrm_loaded()
        if self.vrm_model:
            n_tris = sum(len(p.indices) for p in self.vrm_model.primitives)
            n_bones = len(self.vrm_model.human_bones)
            return _tr("thumb_win.model_summary_fmt", "{filename} ({title} · {bones} bones · {tris} tris)", filename=self.vrm_model.filename, title=self.vrm_model.title, bones=n_bones, tris=n_tris)
        return _tr("thumb_win.builtin_proxy", "Built-in Standard Proxy Avatar")

    @staticmethod
    def _make_rounded_alpha_mask(width: int, height: int, radius: int) -> "Image.Image":
        w2, h2 = max(2, width * 2), max(2, height * 2)
        r2 = min(radius * 2, w2 // 2, h2 // 2)
        mask = Image.new("L", (w2, h2), 0)
        mdraw = ImageDraw.Draw(mask)
        mdraw.rounded_rectangle((0, 0, w2 - 1, h2 - 1), radius=r2, fill=255)
        return mask.resize((width, height), Image.Resampling.LANCZOS)

    def _get_cached_mask_and_overlay(
        self, width: int, height: int, corner_radius: int, is_dark: bool, scale: int
    ) -> Tuple["Image.Image", "Image.Image"]:
        key = (width, height, corner_radius, bool(is_dark), scale)
        cached = self._mask_overlay_cache.get(key)
        if cached is not None:
            return cached
        mask = self._make_rounded_alpha_mask(width, height, radius=corner_radius)
        sw, sh = max(32, width * scale), max(32, height * scale)
        border_col = (38, 45, 64, 255) if is_dark else (226, 232, 240, 255)
        overlay = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)
        odraw.rounded_rectangle(
            (1, 1, sw - 2, sh - 2),
            radius=corner_radius * scale,
            outline=border_col,
            width=2,
        )
        overlay_small = overlay.resize((width, height), Image.Resampling.LANCZOS) if scale > 1 else overlay
        self._mask_overlay_cache[key] = (mask, overlay_small)
        return mask, overlay_small

    def render_pose_pil_image(
        self,
        ch_values: Dict[int, float],
        width: int = 96,
        height: int = 72,
        is_dark: bool = False,
        corner_radius: int = 10,
        max_triangles: int = 150000,
        yaw_offset_deg: float = 0.0,
        pitch_offset_deg: float = 0.0,
        zoom: float = 1.0,
        supersample_override: Optional[int] = None,
        yield_sleep: Optional[bool] = None,
        mirror_view: bool = False,
    ) -> "Image.Image":
        """
        Renders the posed VRM model using the watertight per-pixel 64-bit Z-buffer
        and returns an `RGBA` PIL Image with transparent rounded corners (`alpha = 0` at corners).
        """
        if not HAS_PIL:
            raise RuntimeError("Pillow (PIL) is required to render pose thumbnails.")

        scale = supersample_override if supersample_override is not None else (2 if max(width, height) <= 110 else 1)
        sw, sh = max(32, width * scale), max(32, height * scale)

        # Flat Design Canvas (Obsidian Black #12151E or Pure White #F8FAFC)
        flat_bg = (18, 21, 30, 255) if is_dark else (248, 250, 252, 255)
        canvas = Image.new("RGBA", (sw, sh), flat_bg)
        draw = ImageDraw.Draw(canvas)

        with self._lock:
            vrm = self.ensure_vrm_loaded()

        do_yield = yield_sleep if yield_sleep is not None else (threading.current_thread() is not threading.main_thread())

        if vrm is not None and HAS_NUMPY and vrm.primitives:
            canvas = self._render_vrm_skinned_mesh(
                canvas,
                draw,
                vrm,
                ch_values,
                sw,
                sh,
                is_dark,
                yaw_offset_deg=yaw_offset_deg,
                pitch_offset_deg=pitch_offset_deg,
                zoom=zoom,
                yield_sleep=do_yield,
                mirror_view=mirror_view,
            )
        else:
            self._render_fallback_mannequin(draw, ch_values, sw, sh, is_dark)

        downsampled = canvas.resize((width, height), Image.Resampling.LANCZOS) if scale > 1 else canvas
        mask, overlay_small = self._get_cached_mask_and_overlay(width, height, corner_radius, is_dark, scale)
        downsampled.putalpha(mask)
        return Image.alpha_composite(downsampled, overlay_small)

    def _render_vrm_skinned_mesh(
        self,
        canvas: "Image.Image",
        draw: "ImageDraw.ImageDraw",
        vrm: VRMModel,
        ch_values: Dict[int, float],
        sw: int,
        sh: int,
        is_dark: bool,
        yaw_offset_deg: float = 0.0,
        pitch_offset_deg: float = 0.0,
        zoom: float = 1.0,
        yield_sleep: bool = False,
        mirror_view: bool = False,
    ) -> "Image.Image":
        overrides, hips_offset = map_93_channels_to_vrm_node_rotations(vrm, ch_values)
        global_mats = vrm.compute_global_node_matrices(overrides, hips_pos_offset=hips_offset)

        skin_joint_mats: Dict[int, "np.ndarray"] = {}
        for s_idx, sk in enumerate(vrm.skins):
            joints = sk.get("joints", [])
            ibms = vrm.skin_ibms.get(s_idx)
            if not joints or ibms is None:
                continue
            j_mats = np.empty((len(joints), 4, 4), dtype=np.float32)
            for j_slot, node_idx in enumerate(joints):
                g_mat = global_mats.get(int(node_idx), np.eye(4, dtype=np.float32))
                ibm = ibms[j_slot] if j_slot < len(ibms) else np.eye(4, dtype=np.float32)
                j_mats[j_slot] = g_mat @ ibm
            skin_joint_mats[s_idx] = j_mats

        fz = vrm.forward_sign_z
        base_yaw = (180.0 - 16.0) if fz < 0 else -16.0
        yaw_rad = math.radians(base_yaw + yaw_offset_deg)
        pitch_rad = math.radians(max(-65.0, min(65.0, 8.0 + pitch_offset_deg)))

        cy, sy = math.cos(yaw_rad), math.sin(yaw_rad)
        cp, sp = math.cos(pitch_rad), math.sin(pitch_rad)

        rot_y = np.array([
            [cy, 0.0, sy],
            [0.0, 1.0, 0.0],
            [-sy, 0.0, cy],
        ], dtype=np.float32)
        rot_x = np.array([
            [1.0, 0.0, 0.0],
            [0.0, cp, -sp],
            [0.0, sp, cp],
        ], dtype=np.float32)
        cam_rot = rot_x @ rot_y
        light_dir = np.array([0.32, 0.55, 0.77], dtype=np.float32)

        posed_primitives = []
        z_min_global = 1e9
        z_max_global = -1e9
        all_cam_verts_list: List["np.ndarray"] = []

        # NEVER skip triangles (`tris = prim.indices` in full!) so the mesh is 100% solid and never shattered!
        for prim in vrm.primitives:
            tris = prim.indices
            if len(tris) == 0:
                continue

            base_alpha = float(prim.base_color[3])
            if base_alpha < 0.08 and prim.alpha_mode in ("MASK", "BLEND"):
                continue

            pos = prim.positions
            norm = prim.normals
            pos_h = getattr(prim, "_cached_pos_h", None)
            if pos_h is None or len(pos_h) != len(pos):
                pos_h = np.concatenate([pos, np.ones((len(pos), 1), dtype=np.float32)], axis=1)
                setattr(prim, "_cached_pos_h", pos_h)

            if prim.skin_index is not None and prim.skin_index in skin_joint_mats and prim.joints is not None and prim.weights is not None:
                j_mats = skin_joint_mats[prim.skin_index]
                max_j = len(j_mats) - 1
                j_idx = np.clip(prim.joints, 0, max_j)
                w = prim.weights

                m_blend = (
                    w[:, 0:1, None] * j_mats[j_idx[:, 0]]
                    + w[:, 1:2, None] * j_mats[j_idx[:, 1]]
                    + w[:, 2:3, None] * j_mats[j_idx[:, 2]]
                    + w[:, 3:4, None] * j_mats[j_idx[:, 3]]
                )
                posed_pos = np.einsum("nij,nj->ni", m_blend[:, :3, :], pos_h)
                posed_norm = np.einsum("nij,nj->ni", m_blend[:, :3, :3], norm)
            else:
                g_mat = global_mats.get(prim.node_index, np.eye(4, dtype=np.float32))
                posed_pos = (pos_h @ g_mat.T)[:, :3]
                posed_norm = norm @ g_mat[:3, :3].T

            cam_pos = posed_pos @ cam_rot.T
            cam_vnorm = posed_norm @ cam_rot.T
            vn_len = np.linalg.norm(cam_vnorm, axis=1, keepdims=True)
            cam_vnorm = np.where(vn_len > 1e-6, cam_vnorm / np.maximum(vn_len, 1e-6), np.array([0.0, 0.0, 1.0], dtype=np.float32))
            flip_vn = cam_vnorm[:, 2] < 0.0
            cam_vnorm[flip_vn] = -cam_vnorm[flip_vn]

            ndotl = np.sum(cam_vnorm * light_dir[None, :], axis=1)
            half_lambert = np.clip(ndotl * 0.5 + 0.5, 0.0, 1.0)
            t_ramp = np.clip((half_lambert - 0.25) / 0.45, 0.0, 1.0)
            smooth_ramp = t_ramp * t_ramp * (3.0 - 2.0 * t_ramp)
            v_shade = (0.83 + 0.20 * smooth_ramp).astype(np.float32)

            tri_cam_v = np.stack([cam_pos[tris[:, 0]], cam_pos[tris[:, 1]], cam_pos[tris[:, 2]]], axis=1)
            tri_shades = np.stack([v_shade[tris[:, 0]], v_shade[tris[:, 1]], v_shade[tris[:, 2]]], axis=1)
            tri_uvs = (
                np.stack([prim.uvs[tris[:, 0]], prim.uvs[tris[:, 1]], prim.uvs[tris[:, 2]]], axis=1)
                if (prim.uvs is not None and prim.texture_rgba is not None)
                else None
            )

            z_min_global = min(z_min_global, float(cam_pos[:, 2].min()))
            z_max_global = max(z_max_global, float(cam_pos[:, 2].max()))
            all_cam_verts_list.append(cam_pos)
            posed_primitives.append((prim, tri_cam_v, tri_shades, tri_uvs))

        if not posed_primitives:
            self._render_fallback_mannequin(draw, ch_values, sw, sh, is_dark)
            return canvas

        flat_pts = np.concatenate(all_cam_verts_list, axis=0)
        min_pt = np.percentile(flat_pts, 0.2, axis=0)
        max_pt = np.percentile(flat_pts, 99.8, axis=0)

        center = (min_pt + max_pt) * 0.5
        bind_h = max(0.85, float(getattr(vrm, "bind_char_height", 1.38)))
        span_x = max(bind_h * 0.30, float(max_pt[0] - min_pt[0]))
        span_y = max(bind_h * 0.55, float(max_pt[1] - min_pt[1]))
        fit_scale = min((sw * 0.94) / span_x, (sh * 0.94) / span_y) * max(0.45, min(3.2, float(zoom)))

        # Draw Flat floor shadow & Mint/Pink ring beneath the character
        floor_screen_y = min(sh - 8, int(sh * 0.5 - (min_pt[1] - center[1]) * fit_scale))
        shadow_rx = int(max(16, min(sw * 0.36, span_x * fit_scale * 0.44)))
        shadow_ry = max(5, int(shadow_rx * 0.20))
        shadow_col = (10, 12, 18, 150) if is_dark else (226, 232, 240, 180)
        ring_mint = (0, 229, 163, 120) if is_dark else (16, 185, 129, 110)
        ring_pink = (255, 77, 141, 95) if is_dark else (236, 72, 153, 85)
        draw.ellipse(
            (sw // 2 - shadow_rx, floor_screen_y - shadow_ry, sw // 2 + shadow_rx, floor_screen_y + shadow_ry),
            fill=shadow_col,
            outline=ring_mint,
            width=max(1, sw // 140),
        )
        inner_rx = max(8, int(shadow_rx * 0.72))
        inner_ry = max(3, int(shadow_ry * 0.72))
        draw.ellipse(
            (sw // 2 - inner_rx, floor_screen_y - inner_ry, sw // 2 + inner_rx, floor_screen_y + inner_ry),
            outline=ring_pink,
            width=1,
        )

        bg_rgba = np.asarray(canvas, dtype=np.uint8)
        z_col_buf = np.zeros((sh, sw), dtype=np.int64)
        z_span_global = max(1e-5, z_max_global - z_min_global)

        x_dir_sign = -1.0 if mirror_view else 1.0
        for idx_p, (prim, tri_cam_v, tri_shades, tri_uvs) in enumerate(posed_primitives):
            sx_pts = (sw * 0.5) + (tri_cam_v[:, :, 0] - center[0]) * (fit_scale * x_dir_sign)
            sy_pts = (sh * 0.5) - (tri_cam_v[:, :, 1] - center[1]) * fit_scale
            sz_pts = tri_cam_v[:, :, 2]

            base_col_rgb = np.array(prim.base_color[:3], dtype=np.float32)
            base_alpha = max(0.05, float(prim.base_color[3]))
            fallback_tri_rgb = np.repeat((base_col_rgb * 255.0)[None, :], len(tri_cam_v), axis=0)

            alpha_cutoff_u8 = 0.0
            if prim.texture_rgba is not None:
                if prim.alpha_mode == "MASK":
                    alpha_cutoff_u8 = float(prim.alpha_cutoff) * 255.0 / base_alpha
                elif prim.alpha_mode == "BLEND":
                    alpha_cutoff_u8 = 48.0 / base_alpha
                elif int(prim.texture_rgba[:, :, 3].min()) < 240:
                    alpha_cutoff_u8 = 32.0

            is_last = (idx_p == len(posed_primitives) - 1)
            rendered_arr = _rasterize_triangles_watertight_zbuffer(
                sx_pts,
                sy_pts,
                sz_pts,
                fallback_tri_rgb,
                sw,
                sh,
                bg_rgba,
                tri_shades=tri_shades,
                tri_uvs=tri_uvs,
                tex_rgba=prim.texture_rgba,
                base_color_rgb=base_col_rgb,
                alpha_cutoff_u8=alpha_cutoff_u8,
                z_col_buf=z_col_buf,
                z_all_min_override=z_min_global,
                z_span_override=z_span_global,
                finalize_image=is_last,
                yield_sleep=yield_sleep,
            )

        return Image.fromarray(rendered_arr, mode="RGBA")

    def _render_fallback_mannequin(
        self,
        draw: "ImageDraw.ImageDraw",
        ch_values: Dict[int, float],
        sw: int,
        sh: int,
        is_dark: bool,
    ) -> None:
        cx, cy = sw * 0.5, sh * 0.52
        pitch = float(ch_values.get(90, 0.0))
        draw.ellipse((cx - 18, cy - 36, cx + 18, cy), fill=(236, 72, 153, 255))
        draw.rounded_rectangle((cx - 22, cy, cx + 22, cy + 34 + int(pitch * 12)), radius=8, fill=(99, 102, 241, 255))


# ==============================================================================
# 7. SQLITE WAL DATABASE (`MinitoPoseDatabase`) + `tqdm` PROGRESS & LOW-PRIORITY ENGINE
# ==============================================================================

THUMB_CACHE_VERSION = 8
DB_FILENAME = "minito_pose_library.db"


def lower_current_thread_priority() -> None:
    """
    Lowers the OS scheduling priority of the current background worker thread so
    45 Hz OSC UDP streaming and main-window UI interactions ALWAYS have top priority!
    NEVER lowers priority if called on the main thread!
    """
    if threading.current_thread() is threading.main_thread():
        return
    try:
        if sys.platform.startswith("win"):
            kernel32 = ctypes.windll.kernel32
            h_thread = kernel32.GetCurrentThread()
            # THREAD_PRIORITY_BELOW_NORMAL = -1, THREAD_PRIORITY_LOWEST = -2
            kernel32.SetThreadPriority(h_thread, -2)
        elif hasattr(os, "nice"):
            try:
                os.nice(10)
            except OSError:
                pass
    except Exception:
        pass


@dataclass
class TqdmProgressSnapshot:
    desc: str
    done: int
    total: int
    percent: float
    elapsed_sec: float
    eta_sec: float
    rate_per_sec: float
    item_name: str
    formatted_bar: str


class TqdmProgressBridge:
    """
    Wraps `tqdm` so progress, rate (`it/s`), and `ETA` are computed via `tqdm`
    (printing to terminal when available, and safely using an in-memory stream under
    PyInstaller `--noconsole`) while broadcasting live `TqdmProgressSnapshot` updates to the GUI!
    """

    def __init__(
        self,
        total: int,
        desc: str = "Processing",
        unit: str = "anim",
        gui_callback: Optional[Callable[[TqdmProgressSnapshot], None]] = None,
    ):
        self.total = max(1, int(total))
        self.desc = desc
        self.unit = unit
        self.gui_callback = gui_callback
        self.done = 0
        self.t_start = time.perf_counter()
        self._tqdm_bar = None

        if HAS_TQDM and _tqdm_cls is not None:
            try:
                # Safe stream for PyInstaller --noconsole where sys.stderr may be None
                out_stream = (
                    sys.stderr
                    if (sys.stderr is not None and hasattr(sys.stderr, "write"))
                    else io.StringIO()
                )
                self._tqdm_bar = _tqdm_cls(
                    total=self.total,
                    desc=self.desc,
                    unit=self.unit,
                    file=out_stream,
                    leave=False,
                    dynamic_ncols=True,
                )
            except Exception:
                self._tqdm_bar = None

    @staticmethod
    def _fmt_mmss(seconds: float) -> str:
        if not math.isfinite(seconds) or seconds < 0.0:
            return "--:--"
        s = int(round(seconds))
        m, sec = divmod(s, 60)
        if m >= 60:
            h, m = divmod(m, 60)
            return f"{h:d}:{m:02d}:{sec:02d}"
        return f"{m:02d}:{sec:02d}"

    def update(self, step: int = 1, item_name: str = "") -> TqdmProgressSnapshot:
        self.done = min(self.total, self.done + step)
        elapsed = max(1e-4, time.perf_counter() - self.t_start)
        rate = self.done / elapsed
        remaining_items = max(0, self.total - self.done)
        eta = (remaining_items / rate) if rate > 1e-5 else 0.0

        if self._tqdm_bar is not None:
            try:
                if item_name:
                    self._tqdm_bar.set_postfix_str(item_name[:24], refresh=False)
                self._tqdm_bar.update(step)
                fdict = getattr(self._tqdm_bar, "format_dict", {}) or {}
                if fdict.get("rate"):
                    rate = float(fdict["rate"])
                    eta = (remaining_items / rate) if rate > 1e-5 else eta
            except Exception:
                pass

        pct = min(100.0, max(0.0, (self.done / self.total) * 100.0))
        filled = int(round((pct / 100.0) * 12))
        ascii_bar = "█" * filled + "░" * (12 - filled)
        el_str = self._fmt_mmss(elapsed)
        eta_str = self._fmt_mmss(eta)
        item_suffix = f" · {item_name}" if item_name else ""
        formatted = (
            f"{self.desc}: {pct:5.1f}% |{ascii_bar}| {self.done}/{self.total} "
            f"[{el_str}<{eta_str}, {rate:.1f} {self.unit}/s]{item_suffix}"
        )

        snap = TqdmProgressSnapshot(
            desc=self.desc,
            done=self.done,
            total=self.total,
            percent=pct,
            elapsed_sec=elapsed,
            eta_sec=eta,
            rate_per_sec=rate,
            item_name=item_name,
            formatted_bar=formatted,
        )
        if self.gui_callback is not None:
            try:
                self.gui_callback(snap)
            except Exception:
                pass
        return snap

    def close(self) -> None:
        if self._tqdm_bar is not None:
            try:
                self._tqdm_bar.close()
            except Exception:
                pass


class MinitoPoseDatabase:
    """
    High-performance SQLite WAL Database (`<AvaterPose>/.minito_cache/minito_pose_library.db`)
    for storing and indexing large repositories of `.anim` animations, category indexes,
    `cover.jpg` square thumbnails, and 3D VRM pose preview thumbnails!
    """

    def __init__(self):
        self._lock = threading.RLock()
        self._initialized_dbs: set = set()

    @staticmethod
    def infer_pose_root(filepath_or_dir: Optional[str]) -> Optional[str]:
        if not filepath_or_dir:
            return None
        cur = os.path.abspath(filepath_or_dir)
        if os.path.isfile(cur):
            cur = os.path.dirname(cur)
        # Walk up to find a directory named AvaterPose / AvatarPose or containing .minito_cache
        probe = cur
        for _ in range(5):
            bname = os.path.basename(probe).lower()
            if bname in ("avaterpose", "avatarpose") or os.path.isdir(os.path.join(probe, ".minito_cache")):
                return probe
            parent = os.path.dirname(probe)
            if parent == probe:
                break
            probe = parent
        return cur if os.path.isdir(cur) else None

    def get_db_path(self, pose_root: Optional[str] = None, hint_path: Optional[str] = None) -> str:
        resolved_root = pose_root if (pose_root and os.path.isdir(pose_root)) else self.infer_pose_root(hint_path)
        base_root = resolved_root if (resolved_root and os.path.isdir(resolved_root)) else get_application_base_dir()
        cache_dir = os.path.join(os.path.abspath(base_root), ".minito_cache")
        try:
            os.makedirs(cache_dir, exist_ok=True)
        except OSError:
            cache_dir = os.path.join(get_application_base_dir(), ".minito_cache")
            os.makedirs(cache_dir, exist_ok=True)
        db_path = os.path.join(cache_dir, DB_FILENAME)
        self._ensure_schema(db_path)
        return db_path

    def _connect(self, db_path: str) -> sqlite3.Connection:
        conn = sqlite3.connect(db_path, timeout=10.0, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA temp_store=MEMORY;")
        return conn

    def _ensure_schema(self, db_path: str) -> None:
        with self._lock:
            if db_path in self._initialized_dbs and os.path.isfile(db_path):
                return
            try:
                with self._connect(db_path) as conn:
                    conn.executescript(
                        """
                        CREATE TABLE IF NOT EXISTS meta_index (
                            meta_key TEXT PRIMARY KEY,
                            tree_sig_json TEXT,
                            payload_json TEXT,
                            updated_at REAL
                        );
                        CREATE TABLE IF NOT EXISTS animations (
                            norm_path TEXT PRIMARY KEY,
                            filepath TEXT,
                            category_name TEXT,
                            display_name TEXT,
                            mtime_ns INTEGER,
                            file_size INTEGER,
                            duration REAL,
                            sample_rate REAL,
                            source_format TEXT,
                            curve_count INTEGER,
                            mcache_blob BLOB,
                            rep_channels_json TEXT,
                            updated_at REAL
                        );
                        CREATE INDEX IF NOT EXISTS idx_animations_cat ON animations(category_name);
                        CREATE TABLE IF NOT EXISTS pose_thumbnails (
                            cache_key TEXT PRIMARY KEY,
                            norm_path TEXT,
                            vrm_sig TEXT,
                            width INTEGER,
                            height INTEGER,
                            is_dark INTEGER,
                            png_blob BLOB,
                            updated_at REAL
                        );
                        CREATE INDEX IF NOT EXISTS idx_pose_thumbs_path ON pose_thumbnails(norm_path);
                        CREATE TABLE IF NOT EXISTS cover_thumbnails (
                            cache_key TEXT PRIMARY KEY,
                            cover_path TEXT,
                            mtime_ns INTEGER,
                            width INTEGER,
                            height INTEGER,
                            is_dark INTEGER,
                            png_blob BLOB,
                            updated_at REAL
                        );
                        """
                    )
                self._initialized_dbs.add(db_path)
            except Exception:
                pass

    def get_pose_thumbnail_blob(self, cache_key: str, pose_root: Optional[str] = None) -> Optional[bytes]:
        db_path = self.get_db_path(pose_root)
        try:
            with self._lock, self._connect(db_path) as conn:
                row = conn.execute(
                    "SELECT png_blob FROM pose_thumbnails WHERE cache_key = ?", (cache_key,)
                ).fetchone()
                if row and row[0]:
                    return bytes(row[0])
        except Exception:
            pass
        return None

    def put_pose_thumbnail_blob(
        self,
        cache_key: str,
        anim_filepath: str,
        vrm_sig: str,
        width: int,
        height: int,
        is_dark: bool,
        png_blob: bytes,
        pose_root: Optional[str] = None,
    ) -> None:
        db_path = self.get_db_path(pose_root)
        norm_p = os.path.normcase(os.path.abspath(anim_filepath))
        try:
            with self._lock, self._connect(db_path) as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO pose_thumbnails
                    (cache_key, norm_path, vrm_sig, width, height, is_dark, png_blob, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (cache_key, norm_p, vrm_sig, int(width), int(height), 1 if is_dark else 0, png_blob, time.time()),
                )
        except Exception:
            pass

    def get_cover_thumbnail_blob(self, cache_key: str, pose_root: Optional[str] = None, hint_path: Optional[str] = None) -> Optional[bytes]:
        db_path = self.get_db_path(pose_root, hint_path=hint_path)
        try:
            with self._lock, self._connect(db_path) as conn:
                row = conn.execute(
                    "SELECT png_blob FROM cover_thumbnails WHERE cache_key = ?", (cache_key,)
                ).fetchone()
                if row and row[0]:
                    return bytes(row[0])
        except Exception:
            pass
        return None

    def put_cover_thumbnail_blob(
        self,
        cache_key: str,
        cover_path: str,
        mtime_ns: int,
        width: int,
        height: int,
        is_dark: bool,
        png_blob: bytes,
        pose_root: Optional[str] = None,
    ) -> None:
        db_path = self.get_db_path(pose_root, hint_path=cover_path)
        try:
            with self._lock, self._connect(db_path) as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO cover_thumbnails
                    (cache_key, cover_path, mtime_ns, width, height, is_dark, png_blob, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (cache_key, cover_path, int(mtime_ns), int(width), int(height), 1 if is_dark else 0, png_blob, time.time()),
                )
        except Exception:
            pass

    def get_anim_blob(
        self, norm_path: str, expected_mtime_ns: int, expected_size: int, pose_root: Optional[str] = None
    ) -> Optional[bytes]:
        db_path = self.get_db_path(pose_root, hint_path=norm_path)
        try:
            with self._lock, self._connect(db_path) as conn:
                row = conn.execute(
                    "SELECT mtime_ns, file_size, mcache_blob FROM animations WHERE norm_path = ?",
                    (norm_path,),
                ).fetchone()
                if row and int(row[0]) == int(expected_mtime_ns) and int(row[1]) == int(expected_size) and row[2]:
                    return bytes(row[2])
        except Exception:
            pass
        return None

    def put_anim_blob(
        self,
        norm_path: str,
        filepath: str,
        category_name: str,
        display_name: str,
        mtime_ns: int,
        file_size: int,
        duration: float,
        sample_rate: float,
        source_format: str,
        curve_count: int,
        mcache_blob: bytes,
        rep_channels: Optional[Dict[int, float]] = None,
        pose_root: Optional[str] = None,
    ) -> None:
        db_path = self.get_db_path(pose_root, hint_path=filepath)
        rep_json = json.dumps(rep_channels, separators=(",", ":")) if rep_channels else "{}"
        try:
            with self._lock, self._connect(db_path) as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO animations
                    (norm_path, filepath, category_name, display_name, mtime_ns, file_size,
                     duration, sample_rate, source_format, curve_count, mcache_blob, rep_channels_json, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        norm_path,
                        filepath,
                        category_name,
                        display_name,
                        int(mtime_ns),
                        int(file_size),
                        float(duration),
                        float(sample_rate),
                        source_format,
                        int(curve_count),
                        mcache_blob,
                        rep_json,
                        time.time(),
                    ),
                )
        except Exception:
            pass

    def get_stats(self, pose_root: Optional[str] = None) -> Dict[str, object]:
        db_path = self.get_db_path(pose_root)
        n_anims = 0
        n_thumbs = 0
        n_covers = 0
        try:
            with self._lock, self._connect(db_path) as conn:
                r1 = conn.execute("SELECT COUNT(*) FROM animations").fetchone()
                r2 = conn.execute("SELECT COUNT(*) FROM pose_thumbnails").fetchone()
                r3 = conn.execute("SELECT COUNT(*) FROM cover_thumbnails").fetchone()
                n_anims = int(r1[0]) if r1 else 0
                n_thumbs = int(r2[0]) if r2 else 0
                n_covers = int(r3[0]) if r3 else 0
        except Exception:
            pass
        size_kb = 0.0
        try:
            if os.path.isfile(db_path):
                size_kb = os.path.getsize(db_path) / 1024.0
        except OSError:
            pass
        return {
            "db_path": db_path,
            "animations": n_anims,
            "pose_thumbnails": n_thumbs,
            "cover_thumbnails": n_covers,
            "size_kb": size_kb,
        }

    def clear_database(self, pose_root: Optional[str] = None) -> None:
        with self._lock:
            self._initialized_dbs.clear()
            db_path = self.get_db_path(pose_root)
            try:
                with self._connect(db_path) as conn:
                    conn.executescript(
                        """
                        DELETE FROM meta_index;
                        DELETE FROM animations;
                        DELETE FROM pose_thumbnails;
                        DELETE FROM cover_thumbnails;
                        """
                    )
            except Exception:
                pass


GLOBAL_POSE_DB = MinitoPoseDatabase()


class PoseThumbnailService:
    """
    High-speed pose thumbnail manager backed by:
      1. L1 RAM Cache (`_pixmap_cache` / `_pil_cache`)
      2. L2 SQLite WAL Database (`minito_pose_library.db` -> `pose_thumbnails` table)
      3. L3 Disk PNG Cache (`<AvaterPose>/.minito_cache/pose_thumbs/`)
    """

    def __init__(self, thumb_width: int = 180, thumb_height: int = 136):
        self.thumb_width = thumb_width
        self.thumb_height = thumb_height
        self.renderer = VRMPoseThumbnailRenderer(lazy_load=True)
        self._pixmap_cache: Dict[str, object] = {}
        self._pil_cache: Dict[str, "Image.Image"] = {}
        self._disk_path_cache: Dict[Tuple[str, int, int, bool], str] = {}
        self._missing_disk_set: set = set()
        self._lock = threading.RLock()

    def clear_memory_cache(self) -> None:
        with self._lock:
            self._pixmap_cache.clear()
            self._pil_cache.clear()
            self._disk_path_cache.clear()
            self._missing_disk_set.clear()

    def set_vrm_model_path(self, vrm_path: str) -> str:
        resolved = os.path.abspath(vrm_path)
        self.renderer.reload_vrm_model(resolved)
        self.clear_memory_cache()
        cfg_path = os.path.join(get_application_base_dir(), "minito_oscpose_config.json")
        cfg = {}
        if os.path.isfile(cfg_path):
            try:
                with open(cfg_path, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
            except Exception:
                cfg = {}
        cfg["vrm_model_path"] = resolved
        try:
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
        except OSError:
            pass
        return resolved

    def _get_disk_cache_png_path(
        self,
        anim_filepath: str,
        width: int,
        height: int,
        is_dark: bool,
        pose_root: Optional[str] = None,
    ) -> str:
        cache_tuple = (anim_filepath, int(width), int(height), bool(is_dark))
        with self._lock:
            if cache_tuple in self._disk_path_cache:
                return self._disk_path_cache[cache_tuple]
        try:
            st = os.stat(anim_filepath)
            anim_sig = f"{getattr(st, 'st_mtime_ns', int(st.st_mtime * 1e9))}_{st.st_size}"
        except OSError:
            anim_sig = "0_0"

        vrm_sig = "proxy"
        if not self.renderer.vrm_path:
            self.renderer.vrm_path = discover_vrm_model_path(preferred_path=self.renderer._preferred_vrm_path, auto_create_proxy=False)
        if self.renderer.vrm_path and os.path.isfile(self.renderer.vrm_path):
            try:
                vst = os.stat(self.renderer.vrm_path)
                vrm_sig = f"{os.path.basename(self.renderer.vrm_path)}_{getattr(vst, 'st_mtime_ns', int(vst.st_mtime * 1e9))}_{vst.st_size}"
            except OSError:
                pass

        theme_tag = "dark" if is_dark else "light"
        raw_key = f"v{THUMB_CACHE_VERSION}::{os.path.normcase(os.path.abspath(anim_filepath))}::{anim_sig}::{vrm_sig}::{width}x{height}::{theme_tag}"
        digest = hashlib.sha1(raw_key.encode("utf-8", errors="ignore")).hexdigest()

        base_root = pose_root if (pose_root and os.path.isdir(pose_root)) else os.path.dirname(os.path.abspath(anim_filepath))
        cache_dir = os.path.join(base_root, ".minito_cache", "pose_thumbs")
        try:
            os.makedirs(cache_dir, exist_ok=True)
        except OSError:
            cache_dir = os.path.join(get_application_base_dir(), ".minito_cache", "pose_thumbs")
            os.makedirs(cache_dir, exist_ok=True)

        res_path = os.path.join(cache_dir, f"pose_v{THUMB_CACHE_VERSION}_{digest}.png")
        with self._lock:
            self._disk_path_cache[cache_tuple] = res_path
        return res_path

    def get_pose_pil_if_cached(
        self,
        anim_filepath: str,
        is_dark: bool = False,
        pose_root: Optional[str] = None,
        width: Optional[int] = None,
        height: Optional[int] = None,
    ) -> Optional["Image.Image"]:
        if not HAS_PIL:
            return None
        w = width or self.thumb_width
        h = height or self.thumb_height
        png_path = self._get_disk_cache_png_path(anim_filepath, w, h, is_dark, pose_root=pose_root)
        db_key = os.path.basename(png_path)

        with self._lock:
            if png_path in self._pil_cache:
                return self._pil_cache[png_path]
            if png_path in self._missing_disk_set:
                return None

        db_blob = GLOBAL_POSE_DB.get_pose_thumbnail_blob(db_key, pose_root=pose_root)
        if db_blob:
            try:
                with Image.open(io.BytesIO(db_blob)) as im:
                    rgba = im.convert("RGBA").copy()
                with self._lock:
                    self._pil_cache[png_path] = rgba
                return rgba
            except Exception:
                pass

        if os.path.isfile(png_path):
            try:
                with Image.open(png_path) as im:
                    rgba = im.convert("RGBA").copy()
                with self._lock:
                    self._pil_cache[png_path] = rgba
                return rgba
            except Exception:
                pass
        else:
            with self._lock:
                self._missing_disk_set.add(png_path)

        # Fallback: if the opposite theme's thumbnail is already cached, re-tint its flat background & border
        # in <0.2ms so theme switching is 100% instant on every PoseCardWidget while the native render queues!
        opp_png_path = self._get_disk_cache_png_path(anim_filepath, w, h, not is_dark, pose_root=pose_root)
        opp_im = None
        with self._lock:
            opp_im = self._pil_cache.get(opp_png_path)
        if opp_im is None:
            opp_blob = GLOBAL_POSE_DB.get_pose_thumbnail_blob(os.path.basename(opp_png_path), pose_root=pose_root)
            if opp_blob:
                try:
                    with Image.open(io.BytesIO(opp_blob)) as oim:
                        opp_im = oim.convert("RGBA").copy()
                    with self._lock:
                        self._pil_cache[opp_png_path] = opp_im
                except Exception:
                    opp_im = None
        if opp_im is not None and HAS_NUMPY:
            try:
                arr = np.array(opp_im, dtype=np.uint8)
                src_bg = np.array([248, 250, 252], dtype=np.int16) if is_dark else np.array([18, 21, 30], dtype=np.int16)
                dst_bg = np.array([18, 21, 30], dtype=np.uint8) if is_dark else np.array([248, 250, 252], dtype=np.uint8)
                rgb_diff = np.max(np.abs(arr[:, :, :3].astype(np.int16) - src_bg[None, None, :]), axis=2)
                bg_mask = rgb_diff <= 14
                arr[bg_mask, 0] = dst_bg[0]
                arr[bg_mask, 1] = dst_bg[1]
                arr[bg_mask, 2] = dst_bg[2]
                adapted = Image.fromarray(arr, mode="RGBA")
                mask, overlay_small = self.renderer._get_cached_mask_and_overlay(w, h, 10, is_dark, 1)
                adapted.putalpha(mask)
                adapted = Image.alpha_composite(adapted, overlay_small)
                with self._lock:
                    self._pil_cache[png_path] = adapted
                return adapted
            except Exception:
                pass
        return None

    def get_or_create_pose_pil_image(
        self,
        anim_filepath: str,
        ch_values: Dict[int, float],
        is_dark: bool = False,
        width: Optional[int] = None,
        height: Optional[int] = None,
        pose_root: Optional[str] = None,
        force_rebuild: bool = False,
    ) -> Optional["Image.Image"]:
        if not HAS_PIL:
            return None
        w = width or self.thumb_width
        h = height or self.thumb_height
        png_path = self._get_disk_cache_png_path(anim_filepath, w, h, is_dark, pose_root=pose_root)
        db_key = os.path.basename(png_path)

        if not force_rebuild:
            cached_pil = self.get_pose_pil_if_cached(
                anim_filepath, is_dark=is_dark, pose_root=pose_root, width=w, height=h
            )
            if cached_pil is not None:
                return cached_pil

        rendered = self.renderer.render_pose_pil_image(
            ch_values,
            width=w,
            height=h,
            is_dark=is_dark,
            corner_radius=8,
        )
        try:
            bio = io.BytesIO()
            rendered.save(bio, format="PNG")
            png_bytes = bio.getvalue()
            GLOBAL_POSE_DB.put_pose_thumbnail_blob(
                db_key, anim_filepath, "vrm", w, h, is_dark, png_bytes, pose_root=pose_root
            )
            tmp_path = f"{png_path}.tmp.{threading.get_ident()}"
            with open(tmp_path, "wb") as tf:
                tf.write(png_bytes)
            os.replace(tmp_path, png_path)
        except OSError:
            pass

        with self._lock:
            self._pil_cache[png_path] = rendered
            self._missing_disk_set.discard(png_path)
        return rendered

    def get_pose_qpixmap_if_cached(
        self,
        anim_filepath: str,
        is_dark: bool = False,
        pose_root: Optional[str] = None,
        width: Optional[int] = None,
        height: Optional[int] = None,
    ) -> Optional["QtGui.QPixmap"]:
        if not HAS_QT or not HAS_PIL:
            return None
        w = width or self.thumb_width
        h = height or self.thumb_height
        png_path = self._get_disk_cache_png_path(anim_filepath, w, h, is_dark, pose_root=pose_root)
        with self._lock:
            if png_path in self._pixmap_cache:
                return self._pixmap_cache[png_path]  # type: ignore[return-value]
        pil_im = self.get_pose_pil_if_cached(anim_filepath, is_dark=is_dark, pose_root=pose_root, width=w, height=h)
        if pil_im is None:
            return None
        pix = pil_to_qpixmap(pil_im)
        if pix is not None:
            with self._lock:
                self._pixmap_cache[png_path] = pix
        return pix

    def get_or_create_pose_qpixmap(
        self,
        anim_filepath: str,
        ch_values: Dict[int, float],
        is_dark: bool = False,
        width: Optional[int] = None,
        height: Optional[int] = None,
        pose_root: Optional[str] = None,
    ) -> Optional["QtGui.QPixmap"]:
        if not HAS_QT or not HAS_PIL:
            return None
        w = width or self.thumb_width
        h = height or self.thumb_height
        cached = self.get_pose_qpixmap_if_cached(anim_filepath, is_dark=is_dark, pose_root=pose_root, width=w, height=h)
        if cached is not None:
            return cached
        pil_im = self.get_or_create_pose_pil_image(
            anim_filepath, ch_values, is_dark=is_dark, width=w, height=h, pose_root=pose_root
        )
        if pil_im is None:
            return None
        png_path = self._get_disk_cache_png_path(anim_filepath, w, h, is_dark, pose_root=pose_root)
        pix = pil_to_qpixmap(pil_im)
        if pix is not None:
            with self._lock:
                self._pixmap_cache[png_path] = pix
        return pix

    # Legacy alias for backwards-compatible unit tests
    def get_pose_photo_if_cached(
        self,
        anim_filepath: str,
        is_dark: bool = False,
        pose_root: Optional[str] = None,
        width: Optional[int] = None,
        height: Optional[int] = None,
    ):
        if HAS_QT:
            return self.get_pose_qpixmap_if_cached(
                anim_filepath, is_dark=is_dark, pose_root=pose_root, width=width, height=height
            )
        return self.get_pose_pil_if_cached(
            anim_filepath, is_dark=is_dark, pose_root=pose_root, width=width, height=height
        )

    def get_or_create_pose_photo(
        self,
        anim_filepath: str,
        ch_values: Dict[int, float],
        is_dark: bool = False,
        width: Optional[int] = None,
        height: Optional[int] = None,
        pose_root: Optional[str] = None,
    ):
        if HAS_QT:
            return self.get_or_create_pose_qpixmap(
                anim_filepath, ch_values, is_dark=is_dark, width=width, height=height, pose_root=pose_root
            )
        return self.get_or_create_pose_pil_image(
            anim_filepath, ch_values, is_dark=is_dark, width=width, height=height, pose_root=pose_root
        )


GLOBAL_POSE_THUMB_SERVICE = PoseThumbnailService(thumb_width=180, thumb_height=136)


# ==============================================================================
# 8. BATCH THUMBNAIL BUILDER (`tqdm` + Low-Priority) & PYQT FLAT GUI (`MinitoThumbnailerWindow`)
# ==============================================================================

def evaluate_anim_representative_channels(parsed_anim, rest_values_by_ch: Optional[Dict[int, float]] = None) -> Dict[int, float]:
    ch_vals: Dict[int, float] = dict(rest_values_by_ch) if rest_values_by_ch else {}
    t_sample = 0.0 if parsed_anim.duration <= 0.1 else parsed_anim.duration * 0.35
    sampled = parsed_anim.sample_all(t_sample)
    ch_vals.update(sampled)
    return ch_vals


def batch_generate_thumbnails_for_directory(
    pose_root: str,
    parse_anim_fn: Callable[[str], object],
    rest_values_by_ch: Optional[Dict[int, float]] = None,
    vrm_path: Optional[str] = None,
    export_sidecar_png: bool = False,
    force_rebuild: bool = False,
    low_priority: bool = True,
    micro_batch_size: int = 4,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
    tqdm_cb: Optional[Callable[[TqdmProgressSnapshot], None]] = None,
    stop_event: Optional[threading.Event] = None,
) -> int:
    if low_priority:
        lower_current_thread_priority()

    if vrm_path:
        GLOBAL_POSE_THUMB_SERVICE.set_vrm_model_path(vrm_path)
    else:
        GLOBAL_POSE_THUMB_SERVICE.renderer.reload_vrm_model()

    anim_files: List[str] = []
    for dirpath, dirnames, filenames in os.walk(pose_root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for fn in sorted(filenames):
            if fn.lower().endswith((".anim", ".json")):
                anim_files.append(os.path.join(dirpath, fn))

    total = len(anim_files)
    generated = 0
    tqdm_bridge = TqdmProgressBridge(total=max(1, total), desc="Generating 3D Pose Thumbnails", unit="anim", gui_callback=tqdm_cb)
    try:
        for idx, fpath in enumerate(anim_files, start=1):
            if stop_event is not None and stop_event.is_set():
                break
            fname = os.path.basename(fpath)
            if progress_cb:
                progress_cb(idx, total, fname)
            try:
                parsed = parse_anim_fn(fpath)
                ch_vals = evaluate_anim_representative_channels(parsed, rest_values_by_ch=rest_values_by_ch)
                for is_dark in (False, True):
                    GLOBAL_POSE_THUMB_SERVICE.get_or_create_pose_pil_image(
                        fpath,
                        ch_vals,
                        is_dark=is_dark,
                        pose_root=pose_root,
                        force_rebuild=force_rebuild,
                    )
                if export_sidecar_png:
                    hi_img = GLOBAL_POSE_THUMB_SERVICE.renderer.render_pose_pil_image(
                        ch_vals, width=340, height=256, is_dark=True, corner_radius=10
                    )
                    sidecar_path = os.path.splitext(fpath)[0] + ".preview.png"
                    hi_img.save(sidecar_path, format="PNG")
                generated += 1
            except Exception:
                pass

            tqdm_bridge.update(1, item_name=fname)

            if low_priority:
                time.sleep(0.025)
                if idx % max(1, micro_batch_size) == 0:
                    time.sleep(0.08)
    finally:
        tqdm_bridge.close()

    return generated


class MinitoThumbnailerWindow:
    """
    Flat PyQt Dialog (Dark/Light + Mint Green & Rose Pink Theme) for managing
    the `fbx/*.vrm` base model, previewing high-res VRM pose renders,
    inspecting SQLite database stats, and running `tqdm`-tracked low-priority batch thumbnail generation!
    """

    def __init__(
        self,
        parent=None,
        pose_root: Optional[str] = None,
        parse_anim_fn: Optional[Callable[[str], object]] = None,
        rest_values_by_ch: Optional[Dict[int, float]] = None,
        on_thumbnails_updated: Optional[Callable[[], None]] = None,
        is_dark: bool = True,
        master=None,
    ):
        self.is_dark = is_dark
        self.pose_root = pose_root or os.path.join(get_application_base_dir(), "AvaterPose")
        self.parse_anim_fn = parse_anim_fn
        self.rest_values_by_ch = rest_values_by_ch or {}
        self.on_thumbnails_updated = on_thumbnails_updated
        self._batch_stop_event = threading.Event()
        self._batch_running = False
        self.dialog = None

        if not HAS_QT:
            return

        effective_parent = parent if parent is not None else master
        self.dialog = QtWidgets.QDialog(effective_parent)
        self.dialog.setWindowTitle(_tr("thumb_win.window_title", "Minito_OSCPOSE // VRM 3D Thumbnail Generator & SQLite Database Manager"))
        self.dialog.resize(920, 560)
        self.dialog.setMinimumSize(780, 480)
        self._apply_flat_stylesheet()
        self._build_qt_ui()
        self._render_sample_preview()
        self.dialog.show()

    def _apply_flat_stylesheet(self) -> None:
        if not HAS_QT or self.dialog is None:
            return
        if self.is_dark:
            bg = "#0B0D13"
            panel = "#12151E"
            border = "#262B3D"
            text_pri = "#F8FAFC"
            text_sec = "#94A3B8"
            mint = "#00E5A3"
            mint_fg = "#06140F"
            pink = "#FF4D8D"
            btn_sec = "#1E2333"
        else:
            bg = "#F4F6FA"
            panel = "#FFFFFF"
            border = "#E2E8F0"
            text_pri = "#0F172A"
            text_sec = "#64748B"
            mint = "#00C48C"
            mint_fg = "#FFFFFF"
            pink = "#F43F7A"
            btn_sec = "#F1F5F9"

        self.dialog.setStyleSheet(f"""
            QDialog {{
                background-color: {bg};
                color: {text_pri};
                font-family: "Microsoft JhengHei UI", "PingFang TC", "Noto Sans CJK TC", sans-serif;
                font-size: 13px;
            }}
            QFrame#FlatCard {{
                background-color: {panel};
                border: 1px solid {border};
                border-radius: 8px;
            }}
            QLabel {{
                color: {text_pri};
                background: transparent;
            }}
            QLabel#MutedLabel {{
                color: {text_sec};
            }}
            QLabel#MintBadge {{
                color: {mint};
                font-weight: bold;
            }}
            QPushButton {{
                background-color: {btn_sec};
                color: {text_pri};
                border: 1px solid {border};
                border-radius: 6px;
                padding: 7px 14px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                border-color: {mint};
            }}
            QPushButton#BtnMint {{
                background-color: {mint};
                color: {mint_fg};
                border: none;
            }}
            QPushButton#BtnPink {{
                background-color: {pink};
                color: #FFFFFF;
                border: none;
            }}
            QCheckBox {{
                color: {text_pri};
                spacing: 8px;
            }}
            QProgressBar {{
                background-color: {btn_sec};
                border: 1px solid {border};
                border-radius: 5px;
                height: 16px;
                text-align: center;
                color: {text_pri};
                font-weight: bold;
            }}
            QProgressBar::chunk {{
                background-color: {mint};
                border-radius: 4px;
            }}
        """)

    def _build_qt_ui(self) -> None:
        root_layout = QtWidgets.QVBoxLayout(self.dialog)
        root_layout.setContentsMargins(18, 18, 18, 18)
        root_layout.setSpacing(12)

        # Header Card
        hdr_card = QtWidgets.QFrame()
        hdr_card.setObjectName("FlatCard")
        hdr_layout = QtWidgets.QVBoxLayout(hdr_card)
        hdr_layout.setContentsMargins(16, 12, 16, 12)
        hdr_layout.setSpacing(4)

        title_lbl = QtWidgets.QLabel(_tr("thumb_win.header_title", "Minito_OSCPOSE // VRM 3D Pose Thumbnailer · SQLite WAL Database"))
        title_lbl.setStyleSheet("font-size: 15px; font-weight: bold;")
        hdr_layout.addWidget(title_lbl)

        self.vrm_status_lbl = QtWidgets.QLabel(_tr("thumb_win.vrm_status_fmt", "📦 Active VRM Model: {summary}", summary="..."))
        self.vrm_status_lbl.setObjectName("MutedLabel")
        hdr_layout.addWidget(self.vrm_status_lbl)

        self.db_status_lbl = QtWidgets.QLabel(self._format_db_status())
        self.db_status_lbl.setObjectName("MintBadge")
        hdr_layout.addWidget(self.db_status_lbl)

        root_layout.addWidget(hdr_card)

        # Body Horizontal Split
        body_layout = QtWidgets.QHBoxLayout()
        body_layout.setSpacing(12)

        # Left Settings Card
        left_card = QtWidgets.QFrame()
        left_card.setObjectName("FlatCard")
        left_layout = QtWidgets.QVBoxLayout(left_card)
        left_layout.setContentsMargins(16, 14, 16, 14)
        left_layout.setSpacing(10)

        sec1 = QtWidgets.QLabel(_tr("thumb_win.sec1_title", "01 // Base VRM Avatar Setup (Auto-scans fbx/ directory)"))
        sec1.setStyleSheet("font-weight: bold; font-size: 14px;")
        left_layout.addWidget(sec1)

        btn_row = QtWidgets.QHBoxLayout()
        btn_row.setSpacing(8)
        btn_open_fbx = QtWidgets.QPushButton(_tr("thumb_win.btn_open_fbx", "📂 Open fbx/ Folder"))
        btn_open_fbx.clicked.connect(self._open_fbx_folder)
        btn_choose_vrm = QtWidgets.QPushButton(_tr("thumb_win.btn_choose_vrm", "💃 Select .vrm File..."))
        btn_choose_vrm.setObjectName("BtnPink")
        btn_choose_vrm.clicked.connect(self._choose_vrm_file)
        btn_rescan = QtWidgets.QPushButton(_tr("thumb_win.btn_rescan_fbx", "🔄 Rescan fbx/"))
        btn_rescan.clicked.connect(self._rescan_fbx_vrm)
        btn_row.addWidget(btn_open_fbx)
        btn_row.addWidget(btn_choose_vrm)
        btn_row.addWidget(btn_rescan)
        left_layout.addLayout(btn_row)

        sec2 = QtWidgets.QLabel(_tr("thumb_win.sec2_title", "02 // Low-Priority Batch Thumbnail Generation & SQLite Cache"))
        sec2.setStyleSheet("font-weight: bold; font-size: 14px;")
        left_layout.addWidget(sec2)

        self.chk_low_prio = QtWidgets.QCheckBox(_tr("thumb_win.chk_low_prio", "🐢 Low-Priority Batch Mode (Protects 45Hz OSC stream & UI smoothness)"))
        self.chk_low_prio.setChecked(True)
        left_layout.addWidget(self.chk_low_prio)

        self.chk_sidecar = QtWidgets.QCheckBox(_tr("thumb_win.chk_sidecar", "Also export <pose>.preview.png (340x256) next to each .anim file"))
        self.chk_sidecar.setChecked(False)
        left_layout.addWidget(self.chk_sidecar)

        self.progress_bar = QtWidgets.QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        left_layout.addWidget(self.progress_bar)

        self.progress_lbl = QtWidgets.QLabel(_tr("thumb_win.progress_ready", "📊 tqdm Progress Ready: Click Start below to batch-render 3D thumbnails in background."))
        self.progress_lbl.setWordWrap(True)
        self.progress_lbl.setObjectName("MutedLabel")
        left_layout.addWidget(self.progress_lbl)

        left_layout.addStretch(1)

        act_row = QtWidgets.QHBoxLayout()
        act_row.setSpacing(8)
        self.btn_start = QtWidgets.QPushButton(_tr("thumb_win.btn_start", "⚡ Batch Generate / Update All Thumbnails"))
        self.btn_start.setObjectName("BtnMint")
        self.btn_start.clicked.connect(self._run_batch_generation)
        self.btn_stop = QtWidgets.QPushButton(_tr("thumb_win.btn_stop", "⏹ Stop"))
        self.btn_stop.clicked.connect(self._stop_batch_generation)
        act_row.addWidget(self.btn_start, 1)
        act_row.addWidget(self.btn_stop, 0)
        left_layout.addLayout(act_row)

        body_layout.addWidget(left_card, 3)

        # Right Preview Card
        right_card = QtWidgets.QFrame()
        right_card.setObjectName("FlatCard")
        right_card.setFixedWidth(368)
        right_layout = QtWidgets.QVBoxLayout(right_card)
        right_layout.setContentsMargins(14, 14, 14, 14)
        right_layout.setSpacing(8)

        prv_title = QtWidgets.QLabel(_tr("thumb_win.preview_title", "3D VRM Pose Large Preview (340x256)"))
        prv_title.setStyleSheet("font-weight: bold;")
        right_layout.addWidget(prv_title)

        self.preview_lbl = QtWidgets.QLabel(_tr("stage.loading_text", "⏳ Rendering 3D VRM Stage…"))
        align_center = (
            QtCore.Qt.AlignmentFlag.AlignCenter
            if hasattr(QtCore.Qt, "AlignmentFlag")
            else QtCore.Qt.AlignCenter
        )
        self.preview_lbl.setAlignment(align_center)
        self.preview_lbl.setFixedSize(340, 256)
        right_layout.addWidget(self.preview_lbl)
        right_layout.addStretch(1)

        body_layout.addWidget(right_card, 0)
        root_layout.addLayout(body_layout, 1)

    def _format_db_status(self) -> str:
        st = GLOBAL_POSE_DB.get_stats(self.pose_root)
        return (
            f"🗄️ SQLite DB ({os.path.basename(str(st['db_path']))}): "
            f"{st['animations']} poses · {st['pose_thumbnails']} thumbs · "
            f"{st['cover_thumbnails']} covers ({float(st['size_kb']):.1f} KB)"
        )

    def _render_sample_preview(self) -> None:
        if not HAS_QT or not HAS_PIL:
            return
        summary = GLOBAL_POSE_THUMB_SERVICE.renderer.get_model_summary()
        self.vrm_status_lbl.setText(_tr("thumb_win.vrm_status_fmt", "📦 Active VRM Model: {summary}", summary=summary))
        sample_ch = {
            1: 0.05, 5: 0.10, 14: -0.18, 15: 0.12,
            16: 0.55, 19: 1.0, 24: 0.55, 27: 1.0,
            34: -0.50, 37: 0.85, 43: 0.35, 44: 0.40, 46: -0.45,
        }
        img = GLOBAL_POSE_THUMB_SERVICE.renderer.render_pose_pil_image(
            sample_ch, width=340, height=256, is_dark=self.is_dark, corner_radius=10
        )
        pix = pil_to_qpixmap(img)
        if pix is not None:
            self.preview_lbl.setPixmap(pix)
            self.preview_lbl.setText("")

    def _open_fbx_folder(self) -> None:
        fbx_dir = get_fbx_model_dir(create_if_missing=True)
        try:
            if sys.platform.startswith("win"):
                os.startfile(fbx_dir)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                import subprocess
                subprocess.Popen(["open", fbx_dir])
            else:
                import subprocess
                subprocess.Popen(["xdg-open", fbx_dir])
        except Exception:
            pass

    def _choose_vrm_file(self) -> None:
        if not HAS_QT:
            return
        fbx_dir = get_fbx_model_dir(create_if_missing=True)
        picked, _ = QtWidgets.QFileDialog.getOpenFileName(
            self.dialog,
            _tr("thumb_win.btn_choose_vrm", "Select VRM Base Model (.vrm / .glb)"),
            fbx_dir,
            "VRM / glTF Binary Models (*.vrm *.glb);;All Files (*.*)",
        )
        if not picked:
            return
        GLOBAL_POSE_THUMB_SERVICE.set_vrm_model_path(picked)
        self._render_sample_preview()

    def _rescan_fbx_vrm(self) -> None:
        GLOBAL_POSE_THUMB_SERVICE.renderer.reload_vrm_model()
        GLOBAL_POSE_THUMB_SERVICE.clear_memory_cache()
        self._render_sample_preview()

    def _stop_batch_generation(self) -> None:
        self._batch_stop_event.set()
        if HAS_QT:
            self.progress_lbl.setText(_tr("thumb_win.status_stopped", "⏹ Background thumbnail generation stopped."))

    def _run_batch_generation(self) -> None:
        if self._batch_running:
            return
        if self.parse_anim_fn is None:
            try:
                import minito_oscpose_sender as sender
                self.parse_anim_fn = sender.parse_unity_anim_file
                self.rest_values_by_ch = {m.channel_id: m.rest_value for m in sender.MUSCLE_TABLE}
            except ImportError:
                return

        self._batch_running = True
        self._batch_stop_event.clear()
        self.progress_bar.setValue(0)
        self.progress_lbl.setText(_tr("thumb_win.status_running", "⏳ Generating 3D VRM thumbnails in background worker..."))

        export_sidecar = bool(self.chk_sidecar.isChecked())
        low_prio = bool(self.chk_low_prio.isChecked())

        def _bg_worker() -> None:
            try:
                batch_generate_thumbnails_for_directory(
                    self.pose_root,
                    parse_anim_fn=self.parse_anim_fn,
                    rest_values_by_ch=self.rest_values_by_ch,
                    export_sidecar_png=export_sidecar,
                    force_rebuild=True,
                    low_priority=low_prio,
                    micro_batch_size=3,
                    stop_event=self._batch_stop_event,
                )
            finally:
                self._batch_running = False
                if HAS_QT and self.dialog is not None:
                    QtCore.QTimer.singleShot(0, self._on_batch_done_ui)

        threading.Thread(target=_bg_worker, daemon=True).start()

    def _on_batch_done_ui(self) -> None:
        if not HAS_QT or self.dialog is None:
            return
        self.progress_bar.setValue(100)
        self.db_status_lbl.setText(self._format_db_status())
        self.progress_lbl.setText(_tr("thumb_win.status_done", "✅ All 3D VRM pose thumbnails generated and stored in SQLite database!"))
        if self.on_thumbnails_updated:
            self.on_thumbnails_updated()


def main() -> None:
    if not HAS_QT:
        fbx_dir = get_fbx_model_dir(create_if_missing=True)
        proxy_path = os.path.join(fbx_dir, DEFAULT_PROXY_VRM_FILENAME)
        build_milfy_proxy_vrm_file(proxy_path)
        GLOBAL_POSE_THUMB_SERVICE.renderer.reload_vrm_model()
        print(f"Headless VRM Thumbnailer ready. Active VRM in fbx/: {GLOBAL_POSE_THUMB_SERVICE.renderer.vrm_path}")
        print(f"Model summary: {GLOBAL_POSE_THUMB_SERVICE.renderer.get_model_summary()}")
        return

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    win = MinitoThumbnailerWindow()
    if win.dialog is not None:
        if hasattr(app, "exec"):
            sys.exit(app.exec())
        else:
            sys.exit(app.exec_())


if __name__ == "__main__":
    main()