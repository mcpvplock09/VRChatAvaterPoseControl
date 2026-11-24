"""OSC 1.0 UDP packet codec and client."""

from __future__ import annotations

import socket
import struct
from typing import List, Optional, Protocol, Tuple


class PacketTransport(Protocol):
    """Minimal transport contract used for tests and headless integration."""

    def send_packet(self, packet: bytes, target: Optional[Tuple[str, int]] = None) -> None: ...


class _UdpTransport:
    def __init__(self) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def send_packet(self, packet: bytes, target: Optional[Tuple[str, int]] = None) -> None:
        if target is None:
            raise ValueError("UDP transport requires a target")
        self.sock.sendto(packet, target)


def _osc_pad_string(s: str) -> bytes:
    raw = s.encode("utf-8") + b"\x00"
    pad = (4 - (len(raw) % 4)) % 4
    return raw + (b"\x00" * pad)


def encode_osc_message(address: str, value) -> bytes:
    addr_bytes = _osc_pad_string(address)
    args = value if isinstance(value, (tuple, list)) else (value,)
    tags: List[str] = [","]
    payload = bytearray()
    for arg in args:
        if isinstance(arg, bool):
            tags.append("T" if arg else "F")
        elif isinstance(arg, int):
            tags.append("i")
            payload.extend(struct.pack(">i", arg))
        elif isinstance(arg, float):
            tags.append("f")
            payload.extend(struct.pack(">f", float(arg)))
        else:
            raise TypeError(f"Unsupported OSC type: {type(arg)}")
    return addr_bytes + _osc_pad_string("".join(tags)) + bytes(payload)


def encode_osc_bundle(messages: List[Tuple[str, object]], timetag: int = 1) -> bytes:
    out = bytearray(_osc_pad_string("#bundle"))
    out.extend(struct.pack(">Q", timetag))
    for addr, val in messages:
        msg_bytes = encode_osc_message(addr, val)
        out.extend(struct.pack(">i", len(msg_bytes)))
        out.extend(msg_bytes)
    return bytes(out)


class MinitoOSCClient:
    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 9000,
        transport: Optional[PacketTransport] = None,
    ) -> None:
        self.host = host
        self.port = int(port)
        self._transport = transport or _UdpTransport()
        self.sock = getattr(self._transport, "sock", None)

    def set_target(self, host: str, port: int) -> None:
        self.host = host
        self.port = int(port)

    def send_message(self, address: str, value) -> None:
        self._transport.send_packet(encode_osc_message(address, value), (self.host, self.port))

    def send_bundle(self, messages: List[Tuple[str, object]]) -> None:
        if not messages:
            return
        chunk_size = 32
        for i in range(0, len(messages), chunk_size):
            pkt = encode_osc_bundle(messages[i : i + chunk_size])
            self._transport.send_packet(pkt, (self.host, self.port))

