"""93-channel Humanoid muscle and root pose definitions."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


CHANNEL_ROOT_PITCH = 90
CHANNEL_ROOT_ROLL = 91
CHANNEL_ROOT_YAW = 92
CHANNEL_ROOT_HEIGHT = 93
MAX_HEIGHT_OFFSET_METERS = 1.5
STANDING_HIP_HEIGHT_NORM = 0.95

UNITY_REST_POSE_BY_INDEX: Dict[int, float] = {
    21: 0.55,
    24: 1.00,
    29: 0.55,
    32: 1.00,
    39: -0.50,
    42: 0.90,
    48: -0.50,
    51: 0.90,
}


@dataclass(frozen=True)
class MuscleDef:
    channel_id: int
    unity_index: int
    human_name: str
    anim_attr_names: Tuple[str, ...]
    group: str
    rest_value: float = 0.0


def _build_muscle_table() -> List[MuscleDef]:
    raw_unity_muscles: List[Tuple[int, str, Tuple[str, ...], str, float]] = [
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

