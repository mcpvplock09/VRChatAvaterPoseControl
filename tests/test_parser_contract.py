from __future__ import annotations

import pytest

from apc.formats import parse_animation, parse_unity_anim_file
from apc.formats.base import AnimationParseError
from apc.formats.registry import AnimationParserRegistry, SUPPORTED_SUFFIXES


def test_compat_entrypoint_returns_parsed_animation(tmp_path):
    fixture = tmp_path / "clip.json"
    fixture.write_text(
        '{"name":"Compat","duration":1.0,"sample_rate":30,"curves":'
        '{"Head Turn Left-Right":[{"time":0,"value":0.1}]}}',
        encoding="utf-8",
    )
    parsed = parse_unity_anim_file(str(fixture))
    assert parsed.name == "Compat"
    assert parsed.curves[15].keyframes[0].value == pytest.approx(0.1)


def test_unsupported_dae_is_rejected(tmp_path):
    fixture = tmp_path / "pose.dae"
    fixture.write_text("<COLLADA/>", encoding="utf-8")
    with pytest.raises(AnimationParseError):
        parse_animation(str(fixture))


@pytest.mark.parametrize("suffix", (".fbx", ".bvh"))
def test_removed_mixamo_formats_are_rejected(tmp_path, suffix):
    fixture = tmp_path / f"pose{suffix}"
    fixture.write_bytes(b"unsupported")
    with pytest.raises(AnimationParseError):
        parse_animation(str(fixture))


def test_unsupported_binary_unity_serialization_is_rejected(tmp_path):
    fixture = tmp_path / "clip.anim"
    fixture.write_bytes(b"UnityFS\x00\x00\x00\x00binary")
    with pytest.raises(ValueError):
        parse_animation(str(fixture))


def test_registry_reports_exact_supported_suffixes():
    registry = AnimationParserRegistry()
    assert set(SUPPORTED_SUFFIXES) == {".anim", ".json", ".vmd", ".vpd"}
    assert len(registry.parsers) == 4


def test_json_parser_uses_extensionless_sniff(tmp_path):
    fixture = tmp_path / "clip"
    fixture.write_text(
        '{"name":"Sniffed","duration":0.5,"sample_rate":30,"curves":{}}',
        encoding="utf-8",
    )
    parsed = parse_animation(str(fixture))
    assert parsed.name == "Sniffed"

