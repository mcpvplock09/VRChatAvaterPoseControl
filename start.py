"""Portable launcher for VRChatAvaterPoseControl.

When the default Python does not have PyQt6 installed, this launcher re-runs
itself with an existing project virtual environment (``.venv`` or
``.build_venv``). This keeps double-clicking ``start.py`` useful on machines
where the global Python is intentionally kept clean.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
BOOTSTRAP_ENV = "APC_BOOTSTRAPPED"
LEGACY_BOOTSTRAP_ENV = "MINITO_OSCPOSE_BOOTSTRAPPED"


def _has_pyqt() -> bool:
    return importlib.util.find_spec("PyQt6") is not None


def _candidate_pythons() -> list[Path]:
    candidates: list[Path] = []
    configured = (
        os.environ.get("APC_PYTHON", "").strip()
        or os.environ.get("MINITO_OSCPOSE_PYTHON", "").strip()
    )
    if configured:
        candidates.append(Path(configured))
    for env_name in (".venv", ".build_venv"):
        base = ROOT / env_name
        if os.name == "nt":
            candidates.append(base / "Scripts" / "python.exe")
        else:
            candidates.append(base / "bin" / "python")
    return candidates


def _python_is_ready(executable: Path) -> bool:
    try:
        completed = subprocess.run(
            [
                str(executable),
                "-c",
                "import PyQt6, numpy, PIL; from tqdm import tqdm",
            ],
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=8,
            check=False,
        )
        return completed.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _show_dependency_error() -> None:
    message = (
        "VRChatAvaterPoseControl cannot start because PyQt6 is not installed.\n\n"
        "Use start.bat, create .venv, or run:\n"
        "  python -m pip install -r requirements.txt\n\n"
        f"Current Python: {sys.executable}"
    )
    try:
        (ROOT / "apc_startup_error.log").write_text(
            message + "\n",
            encoding="utf-8",
        )
    except OSError:
        pass
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(
                None,
                message,
                "VRChatAvaterPoseControl - Missing PyQt6",
                0x10,
            )
        except Exception:
            print(message, file=sys.stderr)
    else:
        print(message, file=sys.stderr)


def _relaunch_with_local_environment() -> int | None:
    if (
        os.environ.get(BOOTSTRAP_ENV) == "1"
        or os.environ.get(LEGACY_BOOTSTRAP_ENV) == "1"
    ):
        return None
    for executable in _candidate_pythons():
        if not executable.is_file():
            continue
        if not _python_is_ready(executable):
            continue
        env = dict(os.environ)
        env[BOOTSTRAP_ENV] = "1"
        return subprocess.call(
            [str(executable), str(Path(__file__).resolve()), *sys.argv[1:]],
            cwd=ROOT,
            env=env,
        )
    return None


def main() -> int:
    # These commands are headless and can run without Qt.
    if "--version" in sys.argv[1:] or "--headless-self-test" in sys.argv[1:]:
        from apc.app import main as app_main

        return app_main()

    if not _has_pyqt():
        code = _relaunch_with_local_environment()
        if code is not None:
            return code
        _show_dependency_error()
        return 1

    from apc.app import main as app_main

    return app_main()


if __name__ == "__main__":
    raise SystemExit(main())

