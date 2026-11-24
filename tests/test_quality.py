from __future__ import annotations

from minito_oscpose.rendering.quality import AdaptiveQuality


def test_quality_downgrades_after_sustained_slow_frames():
    quality = AdaptiveQuality(cap="ultra_crisp", target_fps=45)
    for _ in range(6):
        quality.update(50.0)
    assert quality.preset == "native"


def test_quality_upgrades_after_sustained_fast_frames():
    quality = AdaptiveQuality(cap="ultra_crisp", target_fps=45)
    quality.preset = "fast"
    for _ in range(10):
        quality.update(5.0)
    assert quality.preset == "balanced"


def test_fixed_mode_never_changes_preset():
    quality = AdaptiveQuality(cap="native", target_fps=45, enabled=False)
    for _ in range(20):
        quality.update(90.0)
    assert quality.preset == "native"

