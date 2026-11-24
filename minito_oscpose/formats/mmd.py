"""MikuMikuDance ``.vmd`` and ``.vpd`` parsers."""

from __future__ import annotations

from minito_oscpose.formats._legacy import _parse_mmd_vmd_bytes, _parse_mmd_vpd_bytes
from minito_oscpose.formats.base import ParsedSource


class VmdParser:
    suffix = ".vmd"
    format_id = "mmd-vmd"

    @staticmethod
    def matches(source: ParsedSource) -> bool:
        return source.suffix == ".vmd" or source.data[:20].startswith(b"Vocaloid Motion Data")

    @staticmethod
    def parse(source: ParsedSource):
        return _parse_mmd_vmd_bytes(source.data, str(source.path))


class VpdParser:
    suffix = ".vpd"
    format_id = "mmd-vpd"

    @staticmethod
    def matches(source: ParsedSource) -> bool:
        return source.suffix == ".vpd" or b"Vocaloid Pose Data" in source.data[:64]

    @staticmethod
    def parse(source: ParsedSource):
        return _parse_mmd_vpd_bytes(source.data, str(source.path))

