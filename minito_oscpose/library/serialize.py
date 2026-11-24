"""Canonical animation payload serialization for the repository."""

from __future__ import annotations

import json
import zlib
from typing import Dict

from minito_oscpose.core.animation import AnimCurve, Keyframe, ParsedAnimation


SCHEMA_VERSION = 1


def _payload(parsed: ParsedAnimation, mtime_ns: int, size: int) -> dict:
    return {
        "v": SCHEMA_VERSION,
        "mtime_ns": int(mtime_ns),
        "size": int(size),
        "name": parsed.name,
        "duration": parsed.duration,
        "sample_rate": parsed.sample_rate,
        "source_format": parsed.source_format,
        "curves": {
            str(ch_id): [
                curve.attribute,
                [[k.time, k.value, k.in_slope, k.out_slope] for k in curve.keyframes],
            ]
            for ch_id, curve in parsed.curves.items()
        },
    }


def dumps_animation(parsed: ParsedAnimation, mtime_ns: int, size: int) -> bytes:
    raw = json.dumps(_payload(parsed, mtime_ns, size), ensure_ascii=False, separators=(",", ":"))
    return zlib.compress(raw.encode("utf-8"), level=1)


def loads_animation(blob: bytes, expected_mtime_ns: int, expected_size: int) -> ParsedAnimation | None:
    try:
        data = json.loads(zlib.decompress(blob).decode("utf-8"))
        if (
            not isinstance(data, dict)
            or data.get("v") != SCHEMA_VERSION
            or int(data.get("mtime_ns", -1)) != int(expected_mtime_ns)
            or int(data.get("size", -1)) != int(expected_size)
        ):
            return None
        curves: Dict[int, AnimCurve] = {}
        for ch_str, (attr_name, kf_rows) in data.get("curves", {}).items():
            ch_id = int(ch_str)
            curves[ch_id] = AnimCurve(
                channel_id=ch_id,
                attribute=str(attr_name),
                keyframes=[
                    Keyframe(
                        time=float(row[0]),
                        value=float(row[1]),
                        in_slope=float(row[2]),
                        out_slope=float(row[3]),
                    )
                    for row in kf_rows
                ],
            )
        return ParsedAnimation(
            name=str(data.get("name", "CachedClip")),
            duration=float(data.get("duration", 0.0167)),
            sample_rate=float(data.get("sample_rate", 60.0)),
            curves=curves,
            source_format=str(data.get("source_format", "Cached")),
        )
    except Exception:
        return None

