from __future__ import annotations

from pathlib import Path

from apc.rendering import discover_vrm_model_path, get_pmx_model_dir


def test_model_directory_is_pmx(tmp_path):
    pmx_dir = tmp_path / "pmx"
    pmx_dir.mkdir()
    model = pmx_dir / "avatar.vrm"
    model.write_bytes(b"vrm")

    assert Path(get_pmx_model_dir(str(tmp_path), create_if_missing=False)) == pmx_dir
    discovered = discover_vrm_model_path(
        model_dir=str(pmx_dir),
        auto_create_proxy=False,
    )
    assert discovered == str(model)


def test_legacy_fbx_directory_is_not_used_for_models(tmp_path):
    legacy_dir = tmp_path / "fbx"
    legacy_dir.mkdir()
    (legacy_dir / "legacy.vrm").write_bytes(b"vrm")

    assert discover_vrm_model_path(
        model_dir=str(tmp_path / "pmx"),
        auto_create_proxy=False,
    ) is None
