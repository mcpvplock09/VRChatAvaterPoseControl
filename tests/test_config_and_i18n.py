from __future__ import annotations

import json
from pathlib import Path

import pytest

from apc.config import AppSettings, ConfigStore
from apc.i18n import Translator


def test_config_roundtrip_and_atomic_write(tmp_path):
    store = ConfigStore(tmp_path / "settings.json")
    store.load()
    store.data.osc.port = 9001
    store.data.osc.output_port = 9011
    store.data.gaze.yaw_deg = 12.5
    store.data.gaze.preview_yaw_limit_deg = 12.0
    store.data.gaze.preview_pitch_limit_deg = 9.0
    store.data.gaze.force_override = True
    store.data.gaze.lume_optic = True
    store.data.stage.quality_cap = "ultra_crisp"
    store.data.stage.tuning_sensitivity = 0.75
    store.save()

    reloaded = ConfigStore(tmp_path / "settings.json").load()
    assert reloaded.osc.port == 9001
    assert reloaded.osc.output_port == 9011
    assert reloaded.gaze.yaw_deg == pytest.approx(12.5)
    assert reloaded.gaze.preview_yaw_limit_deg == pytest.approx(12.0)
    assert reloaded.gaze.preview_pitch_limit_deg == pytest.approx(9.0)
    assert reloaded.gaze.force_override is True
    assert reloaded.gaze.lume_optic is True
    assert reloaded.stage.quality_cap == "ultra_crisp"
    assert reloaded.stage.tuning_sensitivity == pytest.approx(0.75)


def test_config_starts_fresh_and_ignores_legacy(tmp_path):
    store = ConfigStore(tmp_path / "settings.json")
    store.load()
    assert store.data.schema_version == 2
    assert store.data.stage.resolution == "auto"
    assert store.data.gaze.heartbeat_hz == 30
    assert store.data.osc.output_port == 9001


def test_config_imports_explicit_legacy_settings(tmp_path):
    legacy = tmp_path / "minito_oscpose_config.json"
    legacy.write_text(
        json.dumps(
            {
                "osc": {"port": 9123, "output_port": 9124},
                "gaze": {"heartbeat_hz": 45},
                "vrm_model_path": "C:/avatars/model.vrm",
            }
        ),
        encoding="utf-8",
    )
    target = tmp_path / "new" / "settings.json"
    store = ConfigStore(target, legacy_paths=[legacy])
    loaded = store.load()
    assert loaded.osc.port == 9123
    assert loaded.osc.output_port == 9124
    assert loaded.gaze.heartbeat_hz == 45
    assert loaded.render.vrm_path == "C:/avatars/model.vrm"
    assert target.is_file()


def test_translator_falls_back_to_english():
    translator = Translator(language="zh_TW")
    text = translator.tr("missing.key", "Fallback {value}", value=3)
    assert text == "Fallback 3"


def test_translator_auto_detects_locale(monkeypatch, tmp_path):
    (tmp_path / "zh_TW.json").write_text(
        json.dumps({"meta.lang_name": "繁體中文", "hello": "你好"}, ensure_ascii=False),
        encoding="utf-8",
    )
    (tmp_path / "en_US.json").write_text(
        json.dumps({"meta.lang_name": "English", "hello": "Hello"}),
        encoding="utf-8",
    )
    monkeypatch.setenv("LANG", "zh_TW.UTF-8")
    translator = Translator(language="auto", lang_dir=tmp_path)
    assert translator.tr("hello", "Hello") == "你好"


def test_language_catalogues_have_matching_v4_keys():
    root = Path(__file__).resolve().parents[1]
    en = json.loads((root / "lang" / "en_US.json").read_text(encoding="utf-8"))
    zh = json.loads((root / "lang" / "zh_TW.json").read_text(encoding="utf-8"))
    en_v4 = {key for key in en if key.startswith("v4.")}
    zh_v4 = {key for key in zh if key.startswith("v4.")}
    assert en_v4 == zh_v4
    assert all(en[key].strip() and zh[key].strip() for key in en_v4)


def test_default_settings_are_serializable():
    payload = AppSettings().to_dict()
    assert json.loads(json.dumps(payload)) == payload


def test_legacy_workspace_layout_is_migrated_once():
    settings = AppSettings.from_dict(
        {
            "ui": {
                "main_split_sizes": [420, 935],
                "library_split_sizes": [161, 216],
                "categories_view_mode": "image_top",
                "gallery_view_mode": "image_top",
            }
        }
    )
    assert settings.ui.workspace_layout_revision == 0
    settings.ui.migrate_workspace_layout(1576)
    assert settings.ui.main_split_sizes == [760, 816]
    assert settings.ui.library_split_sizes == [260, 500]
    assert settings.ui.categories_view_mode == "list"
    assert settings.ui.gallery_view_mode == "image_top"

    settings.ui.main_split_sizes = [620, 956]
    settings.ui.migrate_workspace_layout(1576)
    assert settings.ui.main_split_sizes == [620, 956]


def test_library_content_zoom_is_clamped_and_roundtrips(tmp_path):
    store = ConfigStore(tmp_path / "settings.json")
    store.load()
    store.data.ui.categories_zoom = 1.35
    store.data.ui.gallery_zoom = 0.82
    store.save()

    reloaded = ConfigStore(tmp_path / "settings.json").load()
    assert reloaded.ui.categories_zoom == pytest.approx(1.35)
    assert reloaded.ui.gallery_zoom == pytest.approx(0.82)

    clamped = AppSettings.from_dict(
        {"ui": {"categories_zoom": 99, "gallery_zoom": 0.01}}
    )
    assert clamped.ui.categories_zoom == pytest.approx(1.8)
    assert clamped.ui.gallery_zoom == pytest.approx(0.7)

