from __future__ import annotations

import json
from pathlib import Path

import pytest

from minito_oscpose.config import AppSettings, ConfigStore
from minito_oscpose.i18n import Translator


def test_config_roundtrip_and_atomic_write(tmp_path):
    store = ConfigStore(tmp_path / "settings.json")
    store.load()
    store.data.osc.port = 9001
    store.data.stage.quality_cap = "ultra_crisp"
    store.data.stage.tuning_sensitivity = 0.75
    store.save()

    reloaded = ConfigStore(tmp_path / "settings.json").load()
    assert reloaded.osc.port == 9001
    assert reloaded.stage.quality_cap == "ultra_crisp"
    assert reloaded.stage.tuning_sensitivity == pytest.approx(0.75)


def test_config_starts_fresh_and_ignores_legacy(tmp_path):
    store = ConfigStore(tmp_path / "settings.json")
    store.load()
    assert store.data.schema_version == 1
    assert store.data.stage.resolution == "auto"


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

