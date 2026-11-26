"""VRM model, skinning and thumbnail rendering (Qt optional)."""

from apc.rendering._legacy import (
    GLOBAL_GPU_ACCEL,
    GLOBAL_OFFSCREEN_GL_RASTERIZER,
    GLOBAL_POSE_DB,
    GLOBAL_POSE_THUMB_SERVICE,
    ApcPoseDatabase,
    PoseThumbnailService,
    RealtimeVRMStageEngine,
    VRMModel,
    VRMPoseThumbnailRenderer,
    apply_eye_look_overrides,
    batch_generate_thumbnails_for_directory,
    discover_vrm_model_path,
    evaluate_anim_representative_channels,
    get_vrm_model_dir,
    map_93_channels_to_vrm_node_rotations,
    pil_to_qimage,
    pil_to_qpixmap,
)

__all__ = [
    "GLOBAL_GPU_ACCEL",
    "GLOBAL_OFFSCREEN_GL_RASTERIZER",
    "GLOBAL_POSE_DB",
    "GLOBAL_POSE_THUMB_SERVICE",
    "ApcPoseDatabase",
    "PoseThumbnailService",
    "RealtimeVRMStageEngine",
    "VRMModel",
    "VRMPoseThumbnailRenderer",
    "apply_eye_look_overrides",
    "batch_generate_thumbnails_for_directory",
    "discover_vrm_model_path",
    "evaluate_anim_representative_channels",
    "get_vrm_model_dir",
    "map_93_channels_to_vrm_node_rotations",
    "pil_to_qimage",
    "pil_to_qpixmap",
]

