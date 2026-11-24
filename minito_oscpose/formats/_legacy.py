"""Legacy parser engine extracted into the new formats package.

Mechanical extraction: keep this module byte-for-byte equivalent while the
per-format parser modules are migrated on top of it. Do not import PyQt here.
"""

from __future__ import annotations

import json
import math
import os
import re
import struct
import zlib
from typing import Any, Dict, List, Optional, Tuple

from minito_oscpose.core.animation import AnimCurve, Keyframe, ParsedAnimation
from minito_oscpose.core.models import (
    ATTR_TO_CHANNEL,
    CHANNEL_ROOT_HEIGHT,
    CHANNEL_ROOT_PITCH,
    CHANNEL_ROOT_ROLL,
    CHANNEL_ROOT_YAW,
    MAX_HEIGHT_OFFSET_METERS,
    MUSCLE_TABLE,
    STANDING_HIP_HEIGHT_NORM,
    UNITY_IDX_TO_CHANNEL,
    resolve_muscle_channel_by_attr,
)


def _tr(key: str, default_en: str, **kwargs: object) -> str:
    if kwargs:
        try:
            return str(default_en).format(**kwargs)
        except Exception:
            pass
    return str(default_en)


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
# 4B. MMD (`.vmd` / `.vpd`) & ADOBE MIXAMO (`.fbx` / `.bvh`) PARSERS
#     3D Quaternion Swing-Twist Inverse Solver + Analytic 2-Bone IK + Kinematic Grounding
# ==============================================================================

SUPPORTED_POSE_EXTENSIONS: Tuple[str, ...] = (
    ".anim",
    ".json",
    ".vmd",
    ".vpd",
    ".fbx",
    ".bvh",
)

POSE_SOURCE_TAB_KEYS: Tuple[str, ...] = ("UnityAnim", "MMDAnim", "AdobeMixamo")

POSE_SOURCE_TAB_EXTENSIONS: Dict[str, Tuple[str, ...]] = {
    "UnityAnim": (".anim", ".json"),
    "MMDAnim": (".vmd", ".vpd"),
    "AdobeMixamo": (".fbx", ".bvh"),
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

