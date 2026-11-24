"""Canonical, implementation-neutral serialization of a parsed animation.

This format is the contract shared by the golden-capture tool (which may run
against the legacy implementation) and the regression tests (which run
against the new ``minito_oscpose`` package).
"""

from __future__ import annotations

import json
from typing import Any, Dict


def canonical_animation(parsed: Any) -> Dict[str, Any]:
    """Convert any ``ParsedAnimation``-shaped object to a stable dict."""
    curves: Dict[str, Any] = {}
    for channel_id, curve in sorted(parsed.curves.items()):
        curves[str(int(channel_id))] = {
            "attribute": str(curve.attribute),
            "keyframes": [
                [float(k.time), float(k.value), float(k.in_slope), float(k.out_slope)]
                for k in curve.keyframes
            ],
        }
    return {
        "name": str(parsed.name),
        "duration": float(parsed.duration),
        "sample_rate": float(parsed.sample_rate),
        "source_format": str(parsed.source_format),
        "curves": curves,
    }


def canonical_json(parsed: Any) -> str:
    """Stable JSON string for one parsed animation."""
    return json.dumps(
        canonical_animation(parsed),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )

