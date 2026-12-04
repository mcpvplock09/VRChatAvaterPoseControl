from __future__ import annotations

import struct
import time

from apc.core.osc import (
    ApcOSCClient,
    ApcOSCListener,
    decode_osc_packet,
    encode_osc_bundle,
    encode_osc_message,
)
from apc.core.stream import TDMStreamEngine, builtin_demo_animation


class RecordingTransport:
    def __init__(self):
        self.packets = []
        self.sock = None

    def send_packet(self, packet, target=None):
        self.packets.append(packet)


def test_osc_message_encodes_float_and_bool_bytes():
    packet = encode_osc_message("/test", 1.25)
    assert packet.index(b",f") >= 0
    assert struct.unpack(">f", packet[-4:])[0] == 1.25
    assert encode_osc_message("/test", True).count(b",T") == 1


def test_osc_multi_arg_and_bundle_chunking():
    transport = RecordingTransport()
    client = ApcOSCClient("127.0.0.1", 9000, transport=transport)
    client.send_message("/a", (1.0, 2))
    client.send_bundle([(f"/n/{i}", float(i)) for i in range(70)])
    assert len(transport.packets) == 1 + 3
    assert encode_osc_bundle([("/x", 0)]).startswith(b"#bundle\x00")


def test_osc_decoder_reads_scalar_bundle_and_strings():
    assert decode_osc_packet(encode_osc_message("/test", 1.25)) == [("/test", 1.25)]
    assert decode_osc_packet(encode_osc_message("/flag", True)) == [("/flag", True)]
    assert decode_osc_packet(
        encode_osc_message("/avatar/change", "avtr_test")
    ) == [("/avatar/change", "avtr_test")]
    bundle = encode_osc_bundle(
        [
            ("/tracking/eye/CenterPitchYaw", (-12.5, 20.25)),
            ("/avatar/parameters/UserEyeTracking", True),
        ]
    )
    assert decode_osc_packet(bundle) == [
        ("/tracking/eye/CenterPitchYaw", (-12.5, 20.25)),
        ("/avatar/parameters/UserEyeTracking", True),
    ]


def test_osc_listener_receives_udp_messages():
    messages = []
    listener = ApcOSCListener(
        host="127.0.0.1",
        port=0,
        callback=lambda address, value: messages.append((address, value)),
    )
    listener.start()
    try:
        client = ApcOSCClient("127.0.0.1", listener.bound_port)
        client.send_message("/avatar/parameters/UserFaceTracking", True)
        deadline = time.monotonic() + 2.0
        while not messages and time.monotonic() < deadline:
            time.sleep(0.01)
        assert messages == [("/avatar/parameters/UserFaceTracking", True)]
    finally:
        listener.stop()
        client.sock.close()


def test_engine_evaluates_mirror_and_offsets_without_background_thread():
    transport = RecordingTransport()
    engine = TDMStreamEngine(ApcOSCClient(transport=transport))
    engine.load_animation(builtin_demo_animation(), force_resync=False)
    engine.set_pose_mirrored(True, transmit_now=False)
    engine.set_channel_offset(34, 0.3, transmit_now=False)
    assert engine.get_channel_offset(34) == 0.3
    assert 0.0 <= engine.current_values[34] <= 1.0
    assert engine._thread is None


def test_engine_streams_neutral_t_pose_without_animation():
    transport = RecordingTransport()
    engine = TDMStreamEngine(ApcOSCClient(transport=transport))
    assert engine.anim is None
    engine.pose_enabled = True
    engine.set_channel_offset(15, 0.25, transmit_now=True)
    assert engine.current_values[15] != engine.base_values[15]
    assert transport.packets


def test_engine_transmit_emits_tdm_and_direct_packets():
    transport = RecordingTransport()
    engine = TDMStreamEngine(ApcOSCClient(transport=transport))
    engine.load_animation(builtin_demo_animation(), force_resync=False)
    engine.pose_enabled = True
    engine.transmit_current_state()
    assert len(transport.packets) >= 1

