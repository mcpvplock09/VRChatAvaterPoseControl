from __future__ import annotations

from pathlib import Path

from apc.rendering import discover_vrm_model_path, get_vrm_model_dir


def test_model_directory_is_vrm(tmp_path):
    vrm_dir = tmp_path / "VRM"
    vrm_dir.mkdir()
    model = vrm_dir / "avatar.vrm"
    model.write_bytes(b"vrm")

    assert Path(get_vrm_model_dir(str(tmp_path), create_if_missing=False)) == vrm_dir
    discovered = discover_vrm_model_path(
        model_dir=str(vrm_dir),
        auto_create_proxy=False,
    )
    assert discovered == str(model)


def test_legacy_fbx_directory_is_not_used_for_models(tmp_path):
    legacy_dir = tmp_path / "fbx"
    legacy_dir.mkdir()
    (legacy_dir / "legacy.vrm").write_bytes(b"vrm")

    assert discover_vrm_model_path(
        model_dir=str(tmp_path / "VRM"),
        auto_create_proxy=False,
    ) is None
