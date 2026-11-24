"""Keyframe curve model and parsed-animation container."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class Keyframe:
    time: float
    value: float
    in_slope: float = 0.0
    out_slope: float = 0.0


@dataclass
class AnimCurve:
    channel_id: int
    attribute: str
    keyframes: List[Keyframe] = field(default_factory=list)

    def evaluate(self, t: float) -> float:
        if not self.keyframes:
            return 0.0
        if t <= self.keyframes[0].time:
            return max(-1.0, min(1.0, self.keyframes[0].value))
        if t >= self.keyframes[-1].time:
            return max(-1.0, min(1.0, self.keyframes[-1].value))

        lo, hi = 0, len(self.keyframes) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            if self.keyframes[mid].time < t:
                lo = mid + 1
            else:
                hi = mid - 1

        k0 = self.keyframes[max(0, lo - 1)]
        k1 = self.keyframes[min(len(self.keyframes) - 1, lo)]
        dt = k1.time - k0.time
        if dt <= 1e-6:
            return max(-1.0, min(1.0, k0.value))

        import math

        if math.isinf(k0.out_slope) or math.isinf(k1.in_slope):
            return max(-1.0, min(1.0, k0.value))

        u = (t - k0.time) / dt
        u2 = u * u
        u3 = u2 * u
        h00 = 2.0 * u3 - 3.0 * u2 + 1.0
        h10 = u3 - 2.0 * u2 + u
        h01 = -2.0 * u3 + 3.0 * u2
        h11 = u3 - u2
        val = (
            h00 * k0.value
            + h10 * dt * k0.out_slope
            + h01 * k1.value
            + h11 * dt * k1.in_slope
        )
        return max(-1.0, min(1.0, val))


@dataclass
class ParsedAnimation:
    name: str
    duration: float
    sample_rate: float
    curves: Dict[int, AnimCurve]  # channel_id (1..93) -> AnimCurve
    source_format: str = "Humanoid YAML"

    def sample_all(self, t: float) -> Dict[int, float]:
        return {channel_id: curve.evaluate(t) for channel_id, curve in self.curves.items()}

