"""Application bootstrap."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
import traceback
from pathlib import Path

from apc.core.models import MUSCLE_TABLE
from apc.core.stream import builtin_demo_animation
from apc.formats import parse_animation
from apc.library import scan_all_three_source_tabs
from apc.version import __version__


def _headless_self_test() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        library = Path(tmp) / "AvaterPose"
        for tab, ext in (
            ("UnityAnim", ".json"),
            ("MMDAnim", ".vpd"),
            ("AdobeMixamo", ".bvh"),
        ):
            folder = library / tab
            folder.mkdir(parents=True)
            (folder / f"pose{ext}").write_bytes(b"x")
        clip = library / "UnityAnim" / "clip.json"
        clip.write_text(
            '{"name":"SelfTest","duration":1.0,"sample_rate":30,"curves":{}}',
            encoding="utf-8",
        )
        parsed = parse_animation(str(clip))
        assert parsed.name == "SelfTest"
        assert len(scan_all_three_source_tabs(str(library))) == 3
    assert len(MUSCLE_TABLE) == 93
    assert builtin_demo_animation().duration == 3.0
    print(f"[SelfTest] version={__version__} parser=ok channels=ok library=ok")
    return 0


def _stage_benchmark(output: str | None) -> int:
    from PyQt6.QtWidgets import QApplication

    from apc.rendering import (
        GLOBAL_GPU_ACCEL,
        GLOBAL_OFFSCREEN_GL_RASTERIZER,
        VRMPoseThumbnailRenderer,
    )

    app = QApplication.instance() or QApplication(["apc-stage-benchmark"])
    renderer = VRMPoseThumbnailRenderer()
    engine = renderer.get_realtime_stage_engine()
    channels = {m.channel_id: m.rest_value for m in MUSCLE_TABLE}
    report = {
        "backend": GLOBAL_GPU_ACCEL.backend_name,
        "gl_supported": GLOBAL_OFFSCREEN_GL_RASTERIZER.is_supported(),
        "presets": {},
    }
    for preset in ("fast", "balanced", "native", "ultra_crisp"):
        samples = []
        for _ in range(5):
            started = time.perf_counter()
            engine.render_realtime_frame(
                channels,
                preset_key=preset,
                out_w=356,
                out_h=440,
                is_dark=True,
            )
            samples.append((time.perf_counter() - started) * 1000.0)
        report["presets"][preset] = {
            "min_ms": round(min(samples), 2),
            "avg_ms": round(sum(samples) / len(samples), 2),
            "max_ms": round(max(samples), 2),
        }
    payload = json.dumps(report, indent=2) + "\n"
    if output:
        Path(output).write_text(payload, encoding="utf-8")
        print(f"wrote {output}")
    else:
        print(payload, end="")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="apc")
    parser.add_argument("--version", action="store_true")
    parser.add_argument("--headless-self-test", action="store_true")
    parser.add_argument("--stage-benchmark", action="store_true")
    parser.add_argument("--benchmark-output", default=None)
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    if args.headless_self_test:
        return _headless_self_test()
    if args.stage_benchmark:
        return _stage_benchmark(args.benchmark_output)

    try:
        from PyQt6.QtGui import QIcon
        from PyQt6.QtWidgets import QApplication
    except ImportError:
        print(
            "PyQt6 is required for the GUI. Run start.bat, activate .venv, "
            "or install requirements.txt.",
            file=sys.stderr,
        )
        return 1

    from apc.ui.main_window import run_app
    from apc.paths import get_resource_path

    qt_app = QApplication.instance() or QApplication(list(argv or sys.argv))
    qt_app.setApplicationName("VRChatAvaterPoseControl")
    qt_app.setApplicationDisplayName("VRChatAvaterPoseControl")
    qt_app.setOrganizationName("APC")
    logo_path = get_resource_path("apc_logo.png")
    if logo_path.is_file():
        qt_app.setWindowIcon(QIcon(str(logo_path)))
    try:
        return run_app(qt_app)
    except BaseException:
        details = traceback.format_exc()
        try:
            from apc.paths import get_application_base_dir

            (get_application_base_dir() / "apc_startup_error.log").write_text(
                details,
                encoding="utf-8",
            )
        except OSError:
            pass
        print(details, file=sys.stderr)
        try:
            from PyQt6.QtWidgets import QMessageBox

            QMessageBox.critical(
                None,
                "VRChatAvaterPoseControl startup error",
                "The application could not start. Details were written to "
                "apc_startup_error.log.",
            )
        except Exception:
            pass
        return 1

