"""Parser contract shared by every animation format."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from minito_oscpose.core.animation import ParsedAnimation


class AnimationParseError(ValueError):
    """Raised for malformed or unsupported animation input."""


@dataclass(frozen=True)
class ParsedSource:
    path: Path
    data: bytes
    suffix: str

    @property
    def name(self) -> str:
        return self.path.stem


class AnimationParser(Protocol):
    """A single file format parser."""

    suffix: str
    format_id: str

    def matches(self, source: ParsedSource) -> bool: ...

    def parse(self, source: ParsedSource) -> ParsedAnimation: ...

