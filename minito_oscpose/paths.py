"""Portable-first application path resolution."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def get_application_base_dir() -> Path:
    env_base = os.environ.get("MINITO_APP_BASE_DIR", "").strip()
    if env_base:
        return Path(env_base).resolve()
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if sys.platform == "darwin" and ".app/Contents/MacOS" in str(exe_dir).replace("\\", "/"):
            return exe_dir.parents[2]
        return exe_dir
    return Path(__file__).resolve().parent.parent


def get_settings_path() -> Path:
    """Prefer the executable/script directory; fall back to AppData."""
    base = get_application_base_dir()
    if os.access(base, os.W_OK):
        return base / "settings.json"
    return Path(os.environ.get("APPDATA", Path.home())) / "Minito_OSCPOSE" / "settings.json"


def get_legacy_config_path() -> Path:
    return get_application_base_dir() / "minito_oscpose_config.json"

