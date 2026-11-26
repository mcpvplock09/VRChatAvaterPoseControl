"""VRChatAvaterPoseControl v4 application package."""

from apc.core.animation import AnimCurve, Keyframe, ParsedAnimation
from apc.core.models import MuscleDef
from apc.formats import parse_animation, parse_unity_anim_file
from apc.version import __version__

__all__ = [
    "AnimCurve",
    "Keyframe",
    "MuscleDef",
    "ParsedAnimation",
    "__version__",
    "parse_animation",
    "parse_unity_anim_file",
]

