"""Minito_OSCPOSE v4 application package."""

from minito_oscpose.core.animation import AnimCurve, Keyframe, ParsedAnimation
from minito_oscpose.core.models import MuscleDef
from minito_oscpose.formats import parse_animation, parse_unity_anim_file
from minito_oscpose.version import __version__

__all__ = [
    "AnimCurve",
    "Keyframe",
    "MuscleDef",
    "ParsedAnimation",
    "__version__",
    "parse_animation",
    "parse_unity_anim_file",
]

