"""Multi-format animation parsers."""

from __future__ import annotations

from pathlib import Path

from minito_oscpose.core.animation import ParsedAnimation
from minito_oscpose.formats.base import AnimationParseError, ParsedSource
from minito_oscpose.formats.registry import (
    DEFAULT_PARSER_REGISTRY,
    SUPPORTED_SUFFIXES,
    AnimationParserRegistry,
)


def parse_animation(
    path: str | Path,
    *,
    registry: AnimationParserRegistry | None = None,
) -> ParsedAnimation:
    """Parse any supported animation file with an explicit registry."""
    return (registry or DEFAULT_PARSER_REGISTRY).parse_file(path)


def parse_unity_anim_file(filepath: str, use_cache: bool = True) -> ParsedAnimation:
    """Compatibility entry point kept for existing callers."""
    if use_cache:
        from minito_oscpose.library.repository import default_repository

        return default_repository.load(filepath)
    return DEFAULT_PARSER_REGISTRY.parse_file(filepath)


__all__ = [
    "AnimationParseError",
    "AnimationParserRegistry",
    "DEFAULT_PARSER_REGISTRY",
    "ParsedSource",
    "SUPPORTED_SUFFIXES",
    "parse_animation",
    "parse_unity_anim_file",
]

