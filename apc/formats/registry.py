"""Format detection and dispatch registry."""

from __future__ import annotations

from pathlib import Path
from typing import List, Sequence

from apc.core.animation import ParsedAnimation
from apc.formats.base import AnimationParseError, AnimationParser, ParsedSource
from apc.formats.mmd import VmdParser, VpdParser
from apc.formats.unity import UnityAnimParser, UnityJsonParser


SUPPORTED_SUFFIXES = (".anim", ".json", ".vmd", ".vpd")


class AnimationParserRegistry:
    def __init__(self, parsers: Sequence[AnimationParser] | None = None) -> None:
        self.parsers: List[AnimationParser] = list(
            parsers
            if parsers is not None
            else [
                VmdParser(),
                VpdParser(),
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
        if source.suffix and source.suffix not in SUPPORTED_SUFFIXES:
            raise AnimationParseError(
                f"Unsupported animation format: {source.suffix}. "
                "Supported formats: .anim, .json, .vmd, .vpd"
            )
        parser = self.find(source)
        if parser is None:
            raise AnimationParseError(
                f"Unsupported animation format: {file_path.suffix or '(unknown)'}. "
                "Supported formats: .anim, .json, .vmd, .vpd"
            )
        return parser.parse(source)


DEFAULT_PARSER_REGISTRY = AnimationParserRegistry()

