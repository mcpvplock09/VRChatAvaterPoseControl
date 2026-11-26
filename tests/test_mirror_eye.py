import math
import struct
import unittest
from pathlib import Path

from apc.core.models import (
    MUSCLE_TABLE,
)
from apc.core.stream import (
    TDMStreamEngine,
    apply_humanoid_pose_mirror,
    builtin_demo_animation,
    map_mirrored_output_channel_to_raw,
)
from apc.core.osc import ApcOSCClient, encode_osc_message
from apc.rendering import (
    VRMModel,
    VRMPoseThumbnailRenderer,
    apply_eye_look_overrides,
    map_93_channels_to_vrm_node_rotations,
)

ROOT = Path(__file__).resolve().parents[1]
BUNDLED_SAMPLE_VRM = ROOT / "fbx" / "8590256991748008892.vrm"


class MirrorMappingTests(unittest.TestCase):
    def test_inverse_mapping_identifies_source_channel(self):
        for channel_id in range(1, 94):
            raw_channel, sign = map_mirrored_output_channel_to_raw(channel_id)
            values = {item.channel_id: 0.0 for item in MUSCLE_TABLE}
            values[raw_channel] = 0.25
            mirrored = apply_humanoid_pose_mirror(values)
            expected = sign * 0.25
            self.assertAlmostEqual(mirrored[channel_id], expected)

    def test_mirrored_arm_offset_moves_visible_left_channel(self):
        engine = TDMStreamEngine(ApcOSCClient())
        engine.load_animation(builtin_demo_animation(), force_resync=False)
        engine.set_pose_mirrored(True, transmit_now=False)
        before = dict(engine.current_values)
        engine.set_channel_offset(34, 0.3, transmit_now=False)
        changed = {
            channel
            for channel in range(1, 94)
            if abs(engine.current_values[channel] - before[channel]) > 1e-6
        }
        self.assertEqual(changed, {34})
        self.assertAlmostEqual(engine.get_channel_offset(34), 0.3)
        engine.osc.sock.close()

    def test_mirrored_gizmo_moves_visible_left_chain_only(self):
        engine = TDMStreamEngine(ApcOSCClient())
        engine.load_animation(builtin_demo_animation(), force_resync=False)
        engine.set_pose_mirrored(True, transmit_now=False)
        renderer = VRMPoseThumbnailRenderer(str(BUNDLED_SAMPLE_VRM))
        renderer.project_major_joints_to_screen(
            engine.current_values,
            mirror_view=False,
            stabilize_stage_camera=True,
        )
        before = renderer.project_major_joints_to_screen(
            engine.current_values,
            mirror_view=False,
            stabilize_stage_camera=True,
        )
        engine.set_channel_offset(34, 0.25, transmit_now=False)
        after = renderer.project_major_joints_to_screen(
            engine.current_values,
            mirror_view=False,
            stabilize_stage_camera=True,
        )

        def delta(key):
            return math.hypot(
                after[key]["nx"] - before[key]["nx"],
                after[key]["ny"] - before[key]["ny"],
            )

        self.assertGreater(delta("leftHand"), 0.04)
        self.assertGreater(delta("leftLowerArm"), 0.02)
        self.assertLess(delta("rightLowerArm"), 1e-6)
        self.assertLess(delta("rightHand"), 1e-6)
        engine.osc.sock.close()

    def test_mirror_toggle_and_reset_use_visible_channel_space(self):
        engine = TDMStreamEngine(ApcOSCClient())
        engine.load_animation(builtin_demo_animation(), force_resync=False)
        engine.set_pose_mirrored(True, transmit_now=False)
        engine.set_channel_offset(34, 0.2, transmit_now=False)
        engine.set_channel_offset(15, 0.15, transmit_now=False)
        self.assertAlmostEqual(engine.get_channel_offset(34), 0.2)
        self.assertAlmostEqual(engine.get_channel_offset(15), 0.15)

        engine.set_pose_mirrored(False, transmit_now=False)
        self.assertAlmostEqual(engine.get_channel_offset(43), 0.2)
        self.assertAlmostEqual(engine.get_channel_offset(15), -0.15)

        engine.reset_channel_offsets([43, 15], transmit_now=False)
        self.assertEqual(engine.channel_offsets, {})
        engine.osc.sock.close()


class EyeLookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vrm = VRMModel(str(BUNDLED_SAMPLE_VRM))
        cls.channels = {item.channel_id: item.rest_value for item in MUSCLE_TABLE}

    def test_eye_override_rotates_eye_bones_only(self):
        missing_eye_bones = [
            bone for bone in ("leftEye", "rightEye") if bone not in self.vrm.human_bones
        ]
        if missing_eye_bones:
            self.skipTest(
                "Bundled proxy VRM has no eye bones; "
                f"missing {', '.join(missing_eye_bones)}"
            )
        overrides, hips_offset = map_93_channels_to_vrm_node_rotations(
            self.vrm, self.channels
        )
        base = self.vrm.compute_global_node_matrices(overrides, hips_offset)
        eye_overrides = dict(overrides)
        apply_eye_look_overrides(self.vrm, eye_overrides, 30.0, -25.0)
        moved = self.vrm.compute_global_node_matrices(eye_overrides, hips_offset)

        head = self.vrm.human_bones["head"]
        self.assertLess(
            float(((moved[head] - base[head]) ** 2).sum()),
            1e-10,
        )
        for bone in ("leftEye", "rightEye"):
            node = self.vrm.human_bones[bone]
            rotation_delta = float(
                ((moved[node][:3, :3] - base[node][:3, :3]) ** 2).sum()
            )
            self.assertGreater(rotation_delta, 0.1)

    def test_center_pitch_yaw_encodes_two_floats(self):
        packet = encode_osc_message(
            "/tracking/eye/CenterPitchYaw", (-12.5, 20.25)
        )
        tag = packet.index(b",ff")
        self.assertEqual(packet[tag:tag + 3], b",ff")
        payload = packet[tag + 4:]
        self.assertEqual(len(payload), 8)
        pitch, yaw = struct.unpack(">ff", payload)
        self.assertAlmostEqual(pitch, -12.5, places=4)
        self.assertAlmostEqual(yaw, 20.25, places=4)


if __name__ == "__main__":
    unittest.main()
