"""Typed, atomic portable settings store."""

from __future__ import annotations

import json
import os
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Mapping

from minito_oscpose.paths import get_settings_path


SCHEMA_VERSION = 1


def _str(value: Any, default: str) -> str:
    return str(value).strip() if isinstance(value, str) and value.strip() else default


def _int(value: Any, default: int, low: int, high: int) -> int:
    try:
        return int(min(high, max(low, int(value))))
    except (TypeError, ValueError):
        return default


def _float(value: Any, default: float, low: float, high: float) -> float:
    try:
        return float(min(high, max(low, float(value))))
    except (TypeError, ValueError):
        return default


def _bool(value: Any, default: bool) -> bool:
    return bool(value) if isinstance(value, bool) else default


def _int_list(value: Any, default: list[int]) -> list[int]:
    if not isinstance(value, list):
        return list(default)
    result = []
    for item in value:
        try:
            result.append(int(item))
        except (TypeError, ValueError):
            continue
    return result or list(default)


def _str_list(value: Any, default: list[str], limit: int = 50) -> list[str]:
    if not isinstance(value, list):
        return list(default)
    result = []
    for item in value:
        text = str(item).strip()
        if text and text not in result:
            result.append(text)
        if len(result) >= limit:
            break
    return result or list(default)


@dataclass
class UiSettings:
    language: str = "auto"
    theme: str = "auto"
    window_geometry: str = "1380x910"
    library_width: int = 320
    dock_height: int = 300
    gallery_width: int = 500
    main_split_sizes: list[int] = field(default_factory=lambda: [760, 600])
    library_split_sizes: list[int] = field(default_factory=lambda: [260, 500])
    vertical_split_sizes: list[int] = field(default_factory=lambda: [650, 260])
    categories_view_mode: str = "list"
    gallery_view_mode: str = "image_top"
    categories_zoom: float = 1.0
    gallery_zoom: float = 1.0
    sort_mode: str = "name"
    sort_descending: bool = False
    categories_sort_mode: str = "name"
    gallery_sort_mode: str = "name"
    categories_sort_descending: bool = False
    gallery_sort_descending: bool = False
    workspace_layout_revision: int = 2
    pose_studio_geometry: str = "980x680"
    face_studio_geometry: str = "520x420"

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "UiSettings":
        legacy_sort_mode = _str(raw.get("sort_mode"), "name")[:20]
        legacy_descending = _bool(raw.get("sort_descending"), False)
        return cls(
            language=_str(raw.get("language"), "auto")[:16],
            theme=_str(raw.get("theme"), "auto")[:16],
            window_geometry=_str(raw.get("window_geometry"), "1380x910")[:64],
            library_width=_int(raw.get("library_width"), 320, 240, 720),
            dock_height=_int(raw.get("dock_height"), 300, 160, 800),
            gallery_width=_int(raw.get("gallery_width"), 500, 260, 1000),
            main_split_sizes=_int_list(raw.get("main_split_sizes"), [760, 600]),
            library_split_sizes=_int_list(raw.get("library_split_sizes"), [260, 500]),
            vertical_split_sizes=_int_list(raw.get("vertical_split_sizes"), [650, 260]),
            categories_view_mode=_str(raw.get("categories_view_mode"), "list")[:20],
            gallery_view_mode=_str(raw.get("gallery_view_mode"), "image_top")[:20],
            categories_zoom=_float(raw.get("categories_zoom"), 1.0, 0.7, 1.8),
            gallery_zoom=_float(raw.get("gallery_zoom"), 1.0, 0.7, 1.8),
            sort_mode=legacy_sort_mode,
            sort_descending=legacy_descending,
            categories_sort_mode=_str(raw.get("categories_sort_mode"), legacy_sort_mode)[:20],
            gallery_sort_mode=_str(raw.get("gallery_sort_mode"), legacy_sort_mode)[:20],
            categories_sort_descending=_bool(
                raw.get("categories_sort_descending"),
                legacy_descending,
            ),
            gallery_sort_descending=_bool(
                raw.get("gallery_sort_descending"),
                legacy_descending,
            ),
            workspace_layout_revision=_int(
                raw.get("workspace_layout_revision"),
                0,
                0,
                100,
            ),
            pose_studio_geometry=_str(raw.get("pose_studio_geometry"), "980x680")[:64],
            face_studio_geometry=_str(raw.get("face_studio_geometry"), "520x420")[:64],
        )

    def migrate_workspace_layout(self, available_width: int) -> None:
        """Repair layouts created before the split library controls existed."""
        if self.workspace_layout_revision >= 2:
            return
        stage_width = max(560, int(available_width) - 760)
        self.main_split_sizes = [760, stage_width]
        self.library_split_sizes = [260, 500]
        self.vertical_split_sizes = [560, 280]
        self.categories_view_mode = "list"
        self.gallery_view_mode = "image_top"
        self.categories_zoom = min(1.8, max(0.7, float(self.categories_zoom)))
        self.gallery_zoom = min(1.8, max(0.7, float(self.gallery_zoom)))
        self.categories_sort_mode = "name"
        self.gallery_sort_mode = "name"
        self.categories_sort_descending = False
        self.gallery_sort_descending = False
        self.workspace_layout_revision = 2


@dataclass
class OscSettings:
    host: str = "127.0.0.1"
    port: int = 9000
    tdm_enabled: bool = True
    buses: int = 2

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "OscSettings":
        return cls(
            host=_str(raw.get("host"), "127.0.0.1")[:64],
            port=_int(raw.get("port"), 9000, 1, 65535),
            tdm_enabled=_bool(raw.get("tdm_enabled"), True),
            buses=_int(raw.get("buses"), 2, 1, 4),
        )


@dataclass
class PlaybackSettings:
    loop: bool = True
    natural_rest: bool = True
    auto_apply: bool = True
    speed: float = 1.0
    menu_height: float = 0.5

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "PlaybackSettings":
        return cls(
            loop=_bool(raw.get("loop"), True),
            natural_rest=_bool(raw.get("natural_rest"), True),
            auto_apply=_bool(raw.get("auto_apply"), True),
            speed=_float(raw.get("speed"), 1.0, 0.1, 4.0),
            menu_height=_float(raw.get("menu_height"), 0.5, 0.0, 1.0),
        )


@dataclass
class LibrarySettings:
    root: str = ""
    recent_pose_paths: list[str] = field(default_factory=list)
    recent_category_paths: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "LibrarySettings":
        return cls(
            root=_str(raw.get("root"), ""),
            recent_pose_paths=_str_list(raw.get("recent_pose_paths"), []),
            recent_category_paths=_str_list(raw.get("recent_category_paths"), []),
        )


@dataclass
class RenderSettings:
    vrm_path: str = ""
    gpu_acceleration: bool = True

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "RenderSettings":
        return cls(
            vrm_path=_str(raw.get("vrm_path"), ""),
            gpu_acceleration=_bool(raw.get("gpu_acceleration"), True),
        )


@dataclass
class StageSettings:
    live_3d: bool = True
    gizmo: bool = True
    mirror_camera: bool = False
    resolution: str = "auto"
    quality_cap: str = "native"
    target_fps: int = 45
    tuning_sensitivity: float = 0.5

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "StageSettings":
        return cls(
            live_3d=_bool(raw.get("live_3d"), True),
            gizmo=_bool(raw.get("gizmo"), True),
            mirror_camera=_bool(raw.get("mirror_camera"), False),
            resolution=_str(raw.get("resolution"), "auto")[:32],
            quality_cap=_str(raw.get("quality_cap"), "native")[:32],
            target_fps=_int(raw.get("target_fps"), 45, 15, 120),
            tuning_sensitivity=_float(raw.get("tuning_sensitivity"), 0.5, 0.25, 1.5),
        )


@dataclass
class AppSettings:
    schema_version: int = SCHEMA_VERSION
    ui: UiSettings = field(default_factory=UiSettings)
    osc: OscSettings = field(default_factory=OscSettings)
    playback: PlaybackSettings = field(default_factory=PlaybackSettings)
    library: LibrarySettings = field(default_factory=LibrarySettings)
    render: RenderSettings = field(default_factory=RenderSettings)
    stage: StageSettings = field(default_factory=StageSettings)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "AppSettings":
        return cls(
            schema_version=SCHEMA_VERSION,
            ui=UiSettings.from_dict(raw.get("ui", {})),
            osc=OscSettings.from_dict(raw.get("osc", {})),
            playback=PlaybackSettings.from_dict(raw.get("playback", {})),
            library=LibrarySettings.from_dict(raw.get("library", {})),
            render=RenderSettings.from_dict(raw.get("render", {})),
            stage=StageSettings.from_dict(raw.get("stage", {})),
        )

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["schema_version"] = SCHEMA_VERSION
        return payload


class ConfigStore:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else get_settings_path()
        self._lock = threading.RLock()
        self.data = AppSettings()

    def load(self) -> AppSettings:
        with self._lock:
            if not self.path.exists():
                self.save()
                return self.data
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    raise ValueError("settings root must be an object")
                self.data = AppSettings.from_dict(raw)
            except (OSError, ValueError, json.JSONDecodeError):
                self.data = AppSettings()
                self.save()
            return self.data

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = json.dumps(self.data.to_dict(), ensure_ascii=False, indent=2) + "\n"
            tmp = self.path.with_suffix(self.path.suffix + ".tmp")
            tmp.write_text(payload, encoding="utf-8", newline="\n")
            os.replace(tmp, self.path)

