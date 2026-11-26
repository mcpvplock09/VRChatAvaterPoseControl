"""Biovision Hierarchy ``.bvh`` parser."""

from __future__ import annotations

from apc.formats._legacy import _parse_mixamo_bvh_text
from apc.formats.base import ParsedSource


class BvhParser:
    suffix = ".bvh"
    format_id = "mixamo-bvh"

    @staticmethod
    def matches(source: ParsedSource) -> bool:
        return source.suffix == ".bvh" or source.data.lstrip()[:9].upper() == b"HIERARCHY"

    @staticmethod
    def parse(source: ParsedSource):
        text = source.data.decode("utf-8", errors="ignore")
        return _parse_mixamo_bvh_text(text, str(source.path))

