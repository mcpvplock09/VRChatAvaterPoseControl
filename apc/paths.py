"""Portable-first application path resolution."""

from __future__ import annotations

import os
import sys
from pathlib import Path


APP_DATA_DIR_NAME = "VRChatAvaterPoseControl"
LEGACY_APP_DATA_DIR_NAME = "Minito_OSCPOSE"
CONFIG_FILENAME = "apc_config.json"
LEGACY_CONFIG_FILENAME = "minito_oscpose_config.json"


def _env_value(name: str, legacy_name: str = "") -> str:
    value = os.environ.get(name, "").strip()
    if not value and legacy_name:
        value = os.environ.get(legacy_name, "").strip()
    return value


def get_application_base_dir() -> Path:
    env_base = _env_value("APC_APP_BASE_DIR", "MINITO_APP_BASE_DIR")
    if env_base:
        return Path(env_base).resolve()
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if sys.platform == "darwin" and ".app/Contents/MacOS" in str(exe_dir).replace("\\", "/"):
            return exe_dir.parents[2]
        return exe_dir
    return Path(__file__).resolve().parent.parent


def get_resource_path(filename: str) -> Path:
    if getattr(sys, "frozen", False):
        resource_root = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        bundled = resource_root / filename
        if bundled.exists():
            return bundled
    return get_application_base_dir() / filename


def get_settings_path() -> Path:
    """Prefer the executable/script directory; fall back to AppData."""
    base = get_application_base_dir()
    if os.access(base, os.W_OK):
        return base / "settings.json"
    return Path(os.environ.get("APPDATA", Path.home())) / APP_DATA_DIR_NAME / "settings.json"


def get_legacy_config_path() -> Path:
    return get_application_base_dir() / LEGACY_CONFIG_FILENAME


def get_config_path() -> Path:
    return get_application_base_dir() / CONFIG_FILENAME


def get_legacy_settings_paths() -> list[Path]:
    """Return one-release migration sources in preference order."""
    base = get_application_base_dir()
    app_data = Path(os.environ.get("APPDATA", Path.home()))
    candidates = [
        base / "settings.json",
        base / LEGACY_CONFIG_FILENAME,
        app_data / LEGACY_APP_DATA_DIR_NAME / "settings.json",
    ]
    unique: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = os.path.normcase(os.path.abspath(candidate))
        if key not in seen:
            seen.add(key)
            unique.append(candidate)
    return unique

