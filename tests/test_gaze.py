from __future__ import annotations

from apc.core.gaze import (
    CAPS_PARAMETER,
    EYE_LOOK_ADDRESS,
    FORCE_ADDRESS,
    LUME_ADDRESS,
    MAX_EYE_PITCH_DEG,
    MAX_EYE_YAW_DEG,
    PITCH_ADDRESS,
    PROBE_ADDRESS,
    YAW_ADDRESS,
    GazeCapability,
    GazeController,
    clamp_gaze_angles,
    map_gaze_to_visual_limit,
    normalize_gaze_angles,
)
from apc.core.osc import ApcOSCClient, decode_osc_packet


class RecordingTransport:
    def __init__(self) -> None:
        self.packets = []
        self.sock = None

    def send_packet(self, packet, target=None):
        self.packets.append(packet)


def _gaze() -> tuple[GazeController, RecordingTransport]:
    transport = RecordingTransport()
    gaze = GazeController(
        ApcOSCClient(transport=transport),
        auto_start=False,
    )
    return gaze, transport


def test_native_lock_emits_native_and_local_packets():
    gaze, transport = _gaze()
    gaze.set_capabilities(int(GazeCapability.EYE_BONES))
    report = gaze.lock(force_override=False)
    assert report.can_lock and not report.confirmation_required
    gaze.set_angles(MAX_EYE_YAW_DEG, -MAX_EYE_PITCH_DEG)

    messages = [
        message
        for packet in transport.packets
        for message in decode_osc_packet(packet)
    ]
    assert (EYE_LOOK_ADDRESS, (-MAX_EYE_PITCH_DEG, MAX_EYE_YAW_DEG)) in messages
    assert (PITCH_ADDRESS, -1.0) in messages
    assert (YAW_ADDRESS, 1.0) in messages
    assert (FORCE_ADDRESS, False) in messages
    assert (LUME_ADDRESS, False) in messages


def test_faceemo_eye_animation_requires_confirmation_for_override():
    gaze, _transport = _gaze()
    caps = (
        GazeCapability.EYE_BONES
        | GazeCapability.FACE_EMO
        | GazeCapability.FACE_EMO_EYE_ANIMATION
        | GazeCapability.FORCE_LAYER
        | GazeCapability.MMD_LAYER_CONTROL
    )
    gaze.set_capabilities(int(caps))
    report = gaze.lock(force_override=True)
    assert report.can_lock
    assert report.confirmation_required
    assert report.recommended_override
    assert not gaze.state.locked
    assert gaze.lock(force_override=True, allow_unsafe=True).can_lock
    assert gaze.state.locked


def test_missing_eye_route_blocks_lock():
    gaze, _transport = _gaze()
    gaze.set_capabilities(int(GazeCapability.FACE_EMO))
    report = gaze.lock()
    assert report.blocked
    assert not gaze.state.locked


def test_lume_shapes_without_forwarding_require_confirmation():
    gaze, _transport = _gaze()
    gaze.set_capabilities(
        int(GazeCapability.EYE_LOOK_SHAPES | GazeCapability.FORCE_LAYER)
    )
    report = gaze.lock(force_override=True)
    assert report.can_lock
    assert report.confirmation_required
    assert any("forwarding" in message for message in report.messages)


def test_active_eye_tracking_requires_confirmation_even_without_override():
    gaze, _transport = _gaze()
    gaze.set_capabilities(int(GazeCapability.EYE_BONES))
    gaze.set_tracking_status(user_eye_tracking=True)
    report = gaze.lock()
    assert report.confirmation_required
    assert any("tracking" in message.lower() for message in report.messages)


def test_release_clears_force_and_local_axes():
    gaze, transport = _gaze()
    gaze.set_capabilities(
        int(GazeCapability.EYE_BONES | GazeCapability.FORCE_LAYER)
    )
    gaze.lock(force_override=True, allow_unsafe=True)
    transport.packets.clear()
    gaze.release()
    messages = [
        message
        for packet in transport.packets
        for message in decode_osc_packet(packet)
    ]
    assert (EYE_LOOK_ADDRESS, (0.0, 0.0)) in messages
    assert (PITCH_ADDRESS, 0.0) in messages
    assert (YAW_ADDRESS, 0.0) in messages
    assert (FORCE_ADDRESS, False) in messages
    assert (LUME_ADDRESS, False) in messages
    assert not gaze.state.locked


def test_developer_lume_switch_is_sent_only_while_locked():
    gaze, transport = _gaze()
    gaze.set_capabilities(
        int(
            GazeCapability.EYE_LOOK_SHAPES
            | GazeCapability.FORCE_LAYER
            | GazeCapability.LUME_OPTIC
        )
    )
    gaze.set_lume_optic(True)
    assert gaze.state.lume_optic
    assert (LUME_ADDRESS, False) in [
        message
        for packet in transport.packets
        for message in decode_osc_packet(packet)
    ]

    transport.packets.clear()
    gaze.lock(allow_unsafe=True)
    messages = [
        message
        for packet in transport.packets
        for message in decode_osc_packet(packet)
    ]
    assert (LUME_ADDRESS, True) in messages

    transport.packets.clear()
    gaze.release()
    messages = [
        message
        for packet in transport.packets
        for message in decode_osc_packet(packet)
    ]
    assert (LUME_ADDRESS, False) in messages
    assert gaze.state.lume_optic


def test_capability_parameter_constant_is_stable():
    assert CAPS_PARAMETER == "APC/Gaze/Caps"


def test_gaze_limits_are_expanded_and_positive_angles_are_down_right():
    assert MAX_EYE_YAW_DEG == 50.0
    assert MAX_EYE_PITCH_DEG == 40.0
    assert clamp_gaze_angles(999.0, -999.0) == (50.0, -40.0)
    assert normalize_gaze_angles(25.0, 20.0) == (0.5, 0.5)
    assert map_gaze_to_visual_limit(50.0, 40.0, 10.0, 10.0) == (10.0, 10.0)
    assert map_gaze_to_visual_limit(25.0, 20.0, 10.0, 8.0) == (5.0, 4.0)
    assert int(GazeCapability.LUME_OPTIC) == 1 << 8


def test_capabilities_start_in_detecting_state_and_reuse_avatar_cache():
    now = [0.0]
    transport = RecordingTransport()
    gaze = GazeController(
        ApcOSCClient(transport=transport),
        auto_start=False,
        clock=lambda: now[0],
    )
    gaze.set_capabilities(0, known=False, avatar_id="avatar-a")
    assert not gaze.state.capabilities_known
    assert gaze.capability_wait_seconds() == 0.0
    now[0] = 1.5
    assert gaze.capability_wait_seconds() == 1.5

    gaze.set_capabilities(
        int(GazeCapability.EYE_BONES | GazeCapability.FACE_EMO),
        avatar_id="avatar-a",
    )
    gaze.set_capabilities(0, known=False, avatar_id="avatar-b")
    assert not gaze.state.capabilities_known
    gaze.set_capabilities(0, known=False, avatar_id="avatar-a")
    assert gaze.state.capabilities_known
    assert gaze.state.capabilities == int(
        GazeCapability.EYE_BONES | GazeCapability.FACE_EMO
    )


def test_capability_probe_pulses_true_then_false():
    now = [0.0]
    transport = RecordingTransport()
    gaze = GazeController(
        ApcOSCClient(transport=transport),
        auto_start=False,
        clock=lambda: now[0],
    )
    gaze.probe_capabilities()
    now[0] = 0.2
    assert gaze.release_probe_if_due()
    messages = [
        message
        for packet in transport.packets
        for message in decode_osc_packet(packet)
    ]
    assert messages == [(PROBE_ADDRESS, True), (PROBE_ADDRESS, False)]
