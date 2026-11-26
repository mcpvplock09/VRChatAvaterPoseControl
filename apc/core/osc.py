"""OSC 1.0 UDP packet codec, client, and local output listener."""

from __future__ import annotations

import socket
import struct
import threading
from typing import Callable, List, Optional, Protocol, Tuple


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
        elif isinstance(arg, str):
            tags.append("s")
            payload.extend(_osc_pad_string(arg))
        elif isinstance(arg, (bytes, bytearray)):
            raw = bytes(arg)
            tags.append("b")
            payload.extend(struct.pack(">i", len(raw)))
            payload.extend(raw)
            payload.extend(b"\x00" * ((4 - (len(raw) % 4)) % 4))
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


def _read_padded_string(packet: bytes, offset: int) -> Tuple[str, int]:
    if offset < 0 or offset >= len(packet):
        raise ValueError("OSC string offset is outside the packet")
    end = packet.find(b"\x00", offset)
    if end < 0:
        raise ValueError("OSC string is not null terminated")
    raw = packet[offset:end]
    next_offset = (end + 4) & ~3
    if next_offset > len(packet):
        raise ValueError("OSC string padding exceeds the packet")
    try:
        return raw.decode("utf-8"), next_offset
    except UnicodeDecodeError as exc:
        raise ValueError("OSC string is not valid UTF-8") from exc


def _decode_message(packet: bytes, offset: int = 0) -> Tuple[str, List[object], int]:
    address, offset = _read_padded_string(packet, offset)
    if not address.startswith("/"):
        raise ValueError("OSC address must start with '/'")
    type_tags, offset = _read_padded_string(packet, offset)
    if not type_tags.startswith(","):
        raise ValueError("OSC type tag string must start with ','")

    values: List[object] = []
    for tag in type_tags[1:]:
        if tag == "T":
            values.append(True)
        elif tag == "F":
            values.append(False)
        elif tag == "i":
            if offset + 4 > len(packet):
                raise ValueError("truncated OSC int argument")
            values.append(struct.unpack_from(">i", packet, offset)[0])
            offset += 4
        elif tag == "f":
            if offset + 4 > len(packet):
                raise ValueError("truncated OSC float argument")
            values.append(struct.unpack_from(">f", packet, offset)[0])
            offset += 4
        elif tag == "s":
            value, offset = _read_padded_string(packet, offset)
            values.append(value)
        elif tag == "b":
            if offset + 4 > len(packet):
                raise ValueError("truncated OSC blob size")
            size = struct.unpack_from(">i", packet, offset)[0]
            offset += 4
            if size < 0 or offset + size > len(packet):
                raise ValueError("invalid OSC blob size")
            values.append(bytes(packet[offset : offset + size]))
            offset = (offset + size + 3) & ~3
        else:
            raise ValueError(f"unsupported OSC type tag: {tag}")
    return address, values, offset


def decode_osc_packet(packet: bytes) -> List[Tuple[str, object]]:
    """Decode one OSC message or bundle into ``(address, value)`` pairs.

    Messages with multiple arguments expose the full tuple as the value. This
    decoder intentionally supports the scalar, string, and blob types used by
    VRChat's avatar output and tracking endpoints.
    """

    if not packet:
        return []
    if packet.startswith(b"#bundle\x00"):
        if len(packet) < 16:
            raise ValueError("truncated OSC bundle")
        offset = 16
        decoded: List[Tuple[str, object]] = []
        while offset < len(packet):
            if offset + 4 > len(packet):
                raise ValueError("truncated OSC bundle element size")
            size = struct.unpack_from(">i", packet, offset)[0]
            offset += 4
            if size < 0 or offset + size > len(packet):
                raise ValueError("invalid OSC bundle element size")
            decoded.extend(decode_osc_packet(packet[offset : offset + size]))
            offset += size
        return decoded

    address, values, _offset = _decode_message(packet)
    if not values:
        return [(address, None)]
    if len(values) == 1:
        return [(address, values[0])]
    return [(address, tuple(values))]


class ApcOSCListener:
    """Best-effort listener for VRChat's OSC output port."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 9001,
        callback: Optional[Callable[[str, object], None]] = None,
        socket_factory: Optional[Callable[..., socket.socket]] = None,
    ) -> None:
        self.host = str(host)
        self.port = int(port)
        self.callback = callback
        self._socket_factory = socket_factory or socket.socket
        self._socket: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self.last_error: Optional[str] = None
        self.bound_port: Optional[int] = None

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self) -> None:
        if self.running:
            return
        self.bound_port = None
        sock = self._socket_factory(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        except OSError:
            pass
        try:
            sock.bind((self.host, self.port))
            sock.settimeout(0.2)
            self.bound_port = int(sock.getsockname()[1])
        except Exception:
            sock.close()
            raise
        self._socket = sock
        self.last_error = None
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="apc-osc-output-listener",
            daemon=True,
        )
        self._thread.start()

    def _run(self) -> None:
        while not self._stop_event.is_set():
            sock = self._socket
            if sock is None:
                return
            try:
                packet, _source = sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError as exc:
                if not self._stop_event.is_set():
                    self.last_error = str(exc)
                return
            try:
                messages = decode_osc_packet(packet)
            except ValueError:
                continue
            if self.callback is None:
                continue
            for address, value in messages:
                try:
                    self.callback(address, value)
                except Exception:
                    continue

    def stop(self) -> None:
        self._stop_event.set()
        sock = self._socket
        self._socket = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None
        self.bound_port = None


class ApcOSCClient:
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

