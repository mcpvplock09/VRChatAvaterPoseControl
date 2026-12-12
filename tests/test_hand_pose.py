from pathlib import Path

import numpy as np

from apc.core.models import MUSCLE_TABLE
from apc.core.osc import ApcOSCClient
from apc.core.stream import TDMStreamEngine
from apc.rendering import (
    VRMModel,
    VRMPoseThumbnailRenderer,
    map_93_channels_to_vrm_node_rotations,
)
from apc.ui.joints import (
    HAND_JOINT_SPEC_BY_KEY,
    hand_gizmo_profile,
    hand_joint_channel_ids,
)


ROOT = Path(__file__).resolve().parents[1]
BUNDLED_SAMPLE_VRM = ROOT / "VRM" / "8590256991748008892.vrm"


def rest_channels():
    return {muscle.channel_id: muscle.rest_value for muscle in MUSCLE_TABLE}


def test_hand_profiles_cover_wrist_and_fifteen_phalanges_per_side():
    left = hand_gizmo_profile("left")
    right = hand_gizmo_profile("right")
    assert len(left.specs) == 16
    assert len(right.specs) == 16
    assert left.specs[0].joint_key == "leftHand"
    assert right.specs[0].joint_key == "rightHand"
    assert len(set(left.pickable_joints) | set(right.pickable_joints)) == 32
    assert hand_joint_channel_ids("left") == (
        38,
        39,
        40,
        *range(50, 70),
    )
    assert hand_joint_channel_ids("right") == (
        47,
        48,
        49,
        *range(70, 90),
    )


def test_finger_controls_map_curl_spread_and_bend_channels():
    index = HAND_JOINT_SPEC_BY_KEY["leftIndexProximal"]
    assert [(axis.axis_key, axis.channel_id) for axis in index.axes] == [
        ("x", 54),
        ("y", 55),
    ]
    intermediate = HAND_JOINT_SPEC_BY_KEY["leftIndexIntermediate"]
    distal = HAND_JOINT_SPEC_BY_KEY["leftIndexDistal"]
    assert [axis.channel_id for axis in intermediate.axes] == [56]
    assert [axis.channel_id for axis in distal.axes] == [57]

    right_thumb = HAND_JOINT_SPEC_BY_KEY["rightThumbProximal"]
    assert [(axis.axis_key, axis.channel_id) for axis in right_thumb.axes] == [
        ("x", 70),
        ("y", 71),
    ]


def test_mirror_hand_copies_wrist_roll_and_all_finger_channels():
    engine = TDMStreamEngine(ApcOSCClient())
    try:
        engine.set_channel_offset(38, 0.11, transmit_now=False)
        engine.set_channel_offset(39, -0.22, transmit_now=False)
        engine.set_channel_offset(40, 0.33, transmit_now=False)
        engine.set_channel_offset(50, -0.44, transmit_now=False)
        engine.set_channel_offset(69, 0.55, transmit_now=False)

        engine.mirror_limb_offsets("left", "hand", transmit_now=False)

        assert engine.get_channel_offset(47) == 0.11
        assert engine.get_channel_offset(48) == -0.22
        assert engine.get_channel_offset(49) == 0.33
        assert engine.get_channel_offset(70) == -0.44
        assert engine.get_channel_offset(89) == 0.55
    finally:
        engine.osc.sock.close()


def test_reset_one_hand_preserves_the_other_hand_offsets():
    engine = TDMStreamEngine(ApcOSCClient())
    try:
        engine.set_channel_offset(38, 0.1, transmit_now=False)
        engine.set_channel_offset(54, -0.2, transmit_now=False)
        engine.set_channel_offset(47, 0.3, transmit_now=False)
        engine.set_channel_offset(74, 0.4, transmit_now=False)

        engine.reset_channel_offsets(
            list(hand_joint_channel_ids("left")),
            transmit_now=False,
        )

        assert engine.get_channel_offset(38) == 0.0
        assert engine.get_channel_offset(54) == 0.0
        assert engine.get_channel_offset(47) == 0.3
        assert engine.get_channel_offset(74) == 0.4
    finally:
        engine.osc.sock.close()


def test_focus_hand_uses_fixed_bind_span_but_follows_current_pose():
    vrm = VRMModel(str(BUNDLED_SAMPLE_VRM))
    renderer = VRMPoseThumbnailRenderer(str(BUNDLED_SAMPLE_VRM))
    cam_rot = np.eye(3, dtype=np.float32)
    channels = rest_channels()

    overrides, hips = map_93_channels_to_vrm_node_rotations(vrm, channels)
    base_mats = vrm.compute_global_node_matrices(overrides, hips)
    base_center, base_span_x, base_span_y, _ = (
        renderer._resolve_stage_camera_framing(
            vrm,
            cam_rot,
            None,
            None,
            True,
            focus_hand="left",
            global_mats=base_mats,
        )
    )

    moved_channels = dict(channels)
    moved_channels[34] = 0.55
    moved_channels[35] = 0.45
    moved_channels[37] = 0.10
    moved_overrides, moved_hips = map_93_channels_to_vrm_node_rotations(
        vrm,
        moved_channels,
    )
    moved_mats = vrm.compute_global_node_matrices(
        moved_overrides,
        moved_hips,
    )
    moved_center, moved_span_x, moved_span_y, _ = (
        renderer._resolve_stage_camera_framing(
            vrm,
            cam_rot,
            None,
            None,
            True,
            focus_hand="left",
            global_mats=moved_mats,
        )
    )

    assert not np.allclose(base_center, moved_center, atol=1e-3)
    assert base_span_x == moved_span_x
    assert base_span_y == moved_span_y
    assert base_span_x < vrm.bind_char_height * 0.30


def test_projection_contains_all_selectable_hand_joints_and_exact_axes():
    renderer = VRMPoseThumbnailRenderer(str(BUNDLED_SAMPLE_VRM))
    joints = renderer.project_major_joints_to_screen(
        rest_channels(),
        focus_hand="left",
    )

    for side in ("left", "right"):
        profile = hand_gizmo_profile(side)
        assert all(joint in joints for joint in profile.pickable_joints)

    proximal = joints["leftIndexProximal"]
    curl_axis = np.asarray(proximal["axes"]["x"], dtype=float)
    spread_axis = np.asarray(proximal["axes"]["y"], dtype=float)
    assert np.isclose(np.linalg.norm(curl_axis), 1.0)
    assert np.isclose(np.linalg.norm(spread_axis), 1.0)
    assert abs(float(np.dot(curl_axis, spread_axis))) < 0.999


def test_hand_tuned_export_includes_finger_value(tmp_path):
    engine = TDMStreamEngine(ApcOSCClient())
    try:
        engine.set_channel_offset(50, -0.25, transmit_now=False)
        output = tmp_path / "hand.anim"
        engine.export_current_pose_to_anim_file(
            str(output),
            clip_name="Hand_Test",
        )
        text = output.read_text(encoding="utf-8")
        assert "m_Name: Hand_Test" in text
        assert "attribute: Left Thumb 1 Stretched" in text
        exported_value = engine.current_values[50]
        assert f"value: {round(exported_value, 5)}" in text
    finally:
        engine.osc.sock.close()
