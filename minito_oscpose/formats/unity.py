"""Unity ``.anim`` YAML and ``.json`` pose parsers."""

from __future__ import annotations

from minito_oscpose.formats._legacy import _parse_unity_anim_file_uncached
from minito_oscpose.formats.base import ParsedSource


class UnityAnimParser:
    suffix = ".anim"
    format_id = "unity-anim"

    @staticmethod
    def matches(source: ParsedSource) -> bool:
        head = source.data.lstrip()[:32]
        return source.suffix == ".anim" and not head.startswith(b"{")

    @staticmethod
    def parse(source: ParsedSource):
        return _parse_unity_anim_file_uncached(str(source.path))


class UnityJsonParser:
    suffix = ".json"
    format_id = "unity-json"

    @staticmethod
    def matches(source: ParsedSource) -> bool:
        return source.data.lstrip().startswith(b"{")

    @staticmethod
    def parse(source: ParsedSource):
        return _parse_unity_anim_file_uncached(str(source.path))

