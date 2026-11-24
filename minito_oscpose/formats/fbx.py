"""Adobe Mixamo ``.fbx`` parser (Kaydara binary and ASCII)."""

from __future__ import annotations

from minito_oscpose.formats._legacy import _parse_mixamo_fbx_bytes
from minito_oscpose.formats.base import ParsedSource


class FbxParser:
    suffix = ".fbx"
    format_id = "mixamo-fbx"

    @staticmethod
    def matches(source: ParsedSource) -> bool:
        return (
            source.suffix == ".fbx"
            or source.data.startswith(b"Kaydara FBX Binary")
            or b"FBXHeaderExtension" in source.data[:512]
        )

    @staticmethod
    def parse(source: ParsedSource):
        return _parse_mixamo_fbx_bytes(source.data, str(source.path))

