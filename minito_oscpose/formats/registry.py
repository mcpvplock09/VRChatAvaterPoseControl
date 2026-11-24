"""Format detection and dispatch registry."""

from __future__ import annotations

from pathlib import Path
from typing import List, Sequence

from minito_oscpose.core.animation import ParsedAnimation
from minito_oscpose.formats.base import AnimationParseError, AnimationParser, ParsedSource
from minito_oscpose.formats.bvh import BvhParser
from minito_oscpose.formats.fbx import FbxParser
from minito_oscpose.formats.mmd import VmdParser, VpdParser
from minito_oscpose.formats.unity import UnityAnimParser, UnityJsonParser


SUPPORTED_SUFFIXES = (".anim", ".json", ".vmd", ".vpd", ".fbx", ".bvh")


class AnimationParserRegistry:
    def __init__(self, parsers: Sequence[AnimationParser] | None = None) -> None:
        self.parsers: List[AnimationParser] = list(
            parsers
            if parsers is not None
            else [
                VmdParser(),
                VpdParser(),
                FbxParser(),
                BvhParser(),
                UnityJsonParser(),
                UnityAnimParser(),
            ]
        )

    def find(self, source: ParsedSource) -> AnimationParser | None:
        # Magic-byte checks first; extension fallback after them.
        ordered = sorted(self.parsers, key=lambda p: p.suffix == source.suffix, reverse=True)
        for parser in ordered:
            if parser.matches(source):
                return parser
        return None

    def parse_file(self, path: str | Path) -> ParsedAnimation:
        file_path = Path(path)
        if not file_path.is_file():
            raise AnimationParseError(f"Animation file not found: {path}")
        data = file_path.read_bytes()
        source = ParsedSource(
            path=file_path,
            data=data,
            suffix=file_path.suffix.lower(),
        )
        parser = self.find(source)
        if parser is None:
            raise AnimationParseError(
                f"Unsupported animation format: {file_path.suffix or '(unknown)'}. "
                "Supported formats: .anim, .json, .vmd, .vpd, .fbx, .bvh"
            )
        return parser.parse(source)


DEFAULT_PARSER_REGISTRY = AnimationParserRegistry()

