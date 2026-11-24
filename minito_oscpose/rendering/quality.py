"""Adaptive render-quality pacing state machine (no Qt)."""

from __future__ import annotations


class AdaptiveQuality:
    LEVELS = ("fast", "balanced", "native", "ultra_crisp")

    def __init__(self, cap: str = "native", target_fps: int = 45, enabled: bool = True) -> None:
        self.enabled = enabled
        self.target_fps = max(15, min(120, int(target_fps)))
        self.cap = cap if cap in self.LEVELS else "native"
        self.preset = self.cap
        self._ema_ms = 1000.0 / self.target_fps
        self._down = 0
        self._up = 0

    @property
    def budget_ms(self) -> float:
        return 1000.0 / self.target_fps * 0.8

    def update(self, render_ms: float) -> str:
        self._ema_ms = self._ema_ms * 0.75 + max(0.1, float(render_ms)) * 0.25
        if not self.enabled:
            return self.preset
        if self._ema_ms > self.budget_ms:
            self._down += 1
            self._up = 0
            if self._down >= 5:
                self._down = 0
                self._step(-1)
        elif self._ema_ms < self.budget_ms * 0.7:
            self._up += 1
            self._down = 0
            if self._up >= 5:
                self._up = 0
                self._step(1)
        return self.preset

    def _step(self, direction: int) -> None:
        index = self.LEVELS.index(self.preset) + direction
        index = max(0, min(self.LEVELS.index(self.cap), index))
        self.preset = self.LEVELS[index]

