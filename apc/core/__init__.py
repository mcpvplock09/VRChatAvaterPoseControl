"""Headless core: data models, OSC codec, playback and streaming.

This package and everything it imports must never depend on PyQt.
"""

from apc.core.animation import AnimCurve, Keyframe, ParsedAnimation
from apc.core.models import (
    ATTR_TO_CHANNEL,
    CHANNEL_ROOT_HEIGHT,
    CHANNEL_ROOT_PITCH,
    CHANNEL_ROOT_ROLL,
    CHANNEL_ROOT_YAW,
    MAX_HEIGHT_OFFSET_METERS,
    MUSCLE_TABLE,
    STANDING_HIP_HEIGHT_NORM,
    UNITY_IDX_TO_CHANNEL,
    UNITY_REST_POSE_BY_INDEX,
    MuscleDef,
    resolve_muscle_channel_by_attr,
)
from apc.core.osc import (
    ApcOSCListener,
    ApcOSCClient,
    decode_osc_packet,
    encode_osc_bundle,
    encode_osc_message,
)
from apc.core.gaze import (
    GazeCapability,
    GazeController,
    GazeSafetyReport,
    GazeState,
)
from apc.core.stream import (
    TDMStreamEngine,
    apply_humanoid_pose_mirror,
    builtin_demo_animation,
    map_mirrored_output_channel_to_raw,
)

__all__ = [
    "AnimCurve",
    "ATTR_TO_CHANNEL",
    "CHANNEL_ROOT_HEIGHT",
    "CHANNEL_ROOT_PITCH",
    "CHANNEL_ROOT_ROLL",
    "CHANNEL_ROOT_YAW",
    "GazeCapability",
    "GazeController",
    "GazeSafetyReport",
    "GazeState",
    "Keyframe",
    "MAX_HEIGHT_OFFSET_METERS",
    "MUSCLE_TABLE",
    "ApcOSCListener",
    "ApcOSCClient",
    "MuscleDef",
    "ParsedAnimation",
    "STANDING_HIP_HEIGHT_NORM",
    "TDMStreamEngine",
    "UNITY_IDX_TO_CHANNEL",
    "UNITY_REST_POSE_BY_INDEX",
    "apply_humanoid_pose_mirror",
    "builtin_demo_animation",
    "decode_osc_packet",
    "encode_osc_bundle",
    "encode_osc_message",
    "map_mirrored_output_channel_to_raw",
    "resolve_muscle_channel_by_attr",
]

