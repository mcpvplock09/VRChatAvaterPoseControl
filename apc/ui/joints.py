"""Main-body and precision-hand gizmo definitions.

Extracted from the legacy stage widget.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple

from apc.core.models import CHANNEL_ROOT_HEIGHT, CHANNEL_ROOT_PITCH, CHANNEL_ROOT_ROLL, CHANNEL_ROOT_YAW
from apc.core.stream import (
    CH_HEAD_NOD,
    CH_HEAD_TILT,
    CH_HEAD_TURN,
    CH_L_ARM_DOWN_UP,
    CH_L_ARM_FRONT_BACK,
    CH_L_ARM_TWIST,
    CH_L_ELBOW_STRETCH,
    CH_L_FOREARM_TWIST,
    CH_L_WRIST_DOWN_UP,
    CH_L_WRIST_IN_OUT,
    CH_NECK_NOD,
    CH_NECK_TILT,
    CH_NECK_TURN,
    CH_R_ARM_DOWN_UP,
    CH_R_ARM_FRONT_BACK,
    CH_R_ARM_TWIST,
    CH_R_ELBOW_STRETCH,
    CH_R_FOREARM_TWIST,
    CH_R_WRIST_DOWN_UP,
    CH_R_WRIST_IN_OUT,
)


@dataclass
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


@dataclass(frozen=True)
class GizmoJointProfile:
    specs: Tuple[MajorJointSpec, ...]
    links: Tuple[Tuple[str, str], ...]
    show_all_nodes: bool = False

    @property
    def spec_by_key(self) -> Dict[str, MajorJointSpec]:
        return {spec.joint_key: spec for spec in self.specs}

    @property
    def pickable_joints(self) -> Tuple[str, ...]:
        return tuple(spec.joint_key for spec in self.specs)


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

HAND_FINGERS: Tuple[str, ...] = ("Thumb", "Index", "Middle", "Ring", "Little")
HAND_SEGMENTS: Tuple[Tuple[str, int], ...] = (
    ("Proximal", 0),
    ("Intermediate", 2),
    ("Distal", 3),
)


def hand_finger_channel_ids(side: str) -> Tuple[int, ...]:
    start = 50 if side.strip().lower().startswith("l") else 70
    return tuple(range(start, start + 20))


def hand_joint_channel_ids(side: str) -> Tuple[int, ...]:
    wrist = (38, 39, 40) if side.strip().lower().startswith("l") else (47, 48, 49)
    return tuple(wrist) + hand_finger_channel_ids(side)


def hand_finger_joint_keys(side: str) -> Tuple[str, ...]:
    prefix = "left" if side.strip().lower().startswith("l") else "right"
    return tuple(
        f"{prefix}{finger}{segment}"
        for finger in HAND_FINGERS
        for segment, _offset in HAND_SEGMENTS
    )


def _finger_gizmo_specs(side: str) -> Tuple[MajorJointSpec, ...]:
    prefix = "left" if side.strip().lower().startswith("l") else "right"
    side_label = "Left" if prefix == "left" else "Right"
    channel_start = 50 if prefix == "left" else 70
    specs: List[MajorJointSpec] = []
    for finger_index, finger in enumerate(HAND_FINGERS):
        base_channel = channel_start + finger_index * 4
        thumb = finger == "Thumb"
        curl_scales = (32.0, 38.0, 36.0) if thumb else (48.0, 52.0, 48.0)
        spread_scale = 22.0 if thumb else 20.0
        curl_channels = (base_channel, base_channel + 2, base_channel + 3)
        for segment_index, (segment, _offset) in enumerate(HAND_SEGMENTS):
            axes = [
                MajorJointAxisSpec(
                    "x",
                    curl_channels[segment_index],
                    f"hand.{prefix}.{finger.lower()}.{segment.lower()}.curl",
                    f"{side_label} {finger} {segment} Curl",
                    curl_scales[segment_index],
                    1.0,
                )
            ]
            if segment == "Proximal":
                axes.append(
                    MajorJointAxisSpec(
                        "y",
                        base_channel + 1,
                        f"hand.{prefix}.{finger.lower()}.spread",
                        f"{side_label} {finger} Spread",
                        spread_scale,
                        1.0,
                    )
                )
            specs.append(
                MajorJointSpec(
                    joint_key=f"{prefix}{finger}{segment}",
                    label_key=f"hand.{prefix}.{finger.lower()}.{segment.lower()}",
                    fallback_en=f"{side_label} {finger} {segment}",
                    vrm_bone=f"{prefix}{finger}{segment}",
                    axes=tuple(axes),
                )
            )
    return tuple(specs)


HAND_JOINT_GIZMO_SPECS: Tuple[MajorJointSpec, ...] = (
    MAJOR_JOINT_SPEC_BY_KEY["leftHand"],
    MAJOR_JOINT_SPEC_BY_KEY["rightHand"],
    *(_finger_gizmo_specs("left") + _finger_gizmo_specs("right")),
)

HAND_JOINT_SPEC_BY_KEY: Dict[str, MajorJointSpec] = {
    spec.joint_key: spec for spec in HAND_JOINT_GIZMO_SPECS
}


def _hand_links(side: str) -> Tuple[Tuple[str, str], ...]:
    prefix = "left" if side.strip().lower().startswith("l") else "right"
    links: List[Tuple[str, str]] = []
    for finger in HAND_FINGERS:
        proximal = f"{prefix}{finger}Proximal"
        intermediate = f"{prefix}{finger}Intermediate"
        distal = f"{prefix}{finger}Distal"
        links.extend(
            (
                (f"{prefix}Hand", proximal),
                (proximal, intermediate),
                (intermediate, distal),
            )
        )
    return tuple(links)


HAND_GIZMO_SKELETON_LINKS: Tuple[Tuple[str, str], ...] = (
    _hand_links("left") + _hand_links("right")
)

MAJOR_GIZMO_PROFILE = GizmoJointProfile(
    specs=MAJOR_JOINT_GIZMO_SPECS,
    links=GIZMO_SKELETON_LINKS,
)
HAND_GIZMO_PROFILE = GizmoJointProfile(
    specs=HAND_JOINT_GIZMO_SPECS,
    links=HAND_GIZMO_SKELETON_LINKS,
    show_all_nodes=True,
)


def hand_gizmo_profile(side: str) -> GizmoJointProfile:
    prefix = "left" if side.strip().lower().startswith("l") else "right"
    return GizmoJointProfile(
        specs=tuple(
            spec
            for spec in HAND_JOINT_GIZMO_SPECS
            if spec.joint_key.startswith(prefix)
        ),
        links=tuple(
            link
            for link in HAND_GIZMO_SKELETON_LINKS
            if link[0].startswith(prefix)
        ),
        show_all_nodes=True,
    )

