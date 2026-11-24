"""View modes, sort modes and ordering helpers for the pose library."""

from __future__ import annotations

import os
import re
from enum import Enum
from typing import Callable, Iterable, List, Sequence

from minito_oscpose.library.models import CategoryInfo, PoseFileEntry


class LibraryViewMode(str, Enum):
    LIST = "list"
    ICON_GRID = "icon_grid"
    IMAGE_TOP = "image_top"


class LibrarySortMode(str, Enum):
    NAME = "name"
    MODIFIED_TIME = "modified"
    FORMAT = "format"
    POSE_COUNT = "pose_count"
    RECENTLY_USED = "recent"


_NUMBER = re.compile(r"(\d+)")
FORMAT_RANK = {
    "ANIM": 0,
    "JSON": 1,
    "VMD": 2,
    "VPD": 3,
    "FBX": 4,
    "BVH": 5,
}


def natural_key(value: str) -> list:
    return [
        (int(part) if part.isdigit() else part.casefold())
        for part in _NUMBER.split(str(value))
    ]


def _entry_sort_key(
    entry: PoseFileEntry,
    mode: LibrarySortMode,
    recent_paths: frozenset,
) -> tuple:
    path = os.path.normcase(os.path.abspath(entry.filepath))
    recent = 0 if path in recent_paths else 1
    if mode == LibrarySortMode.MODIFIED_TIME:
        return (entry.modified_ns, natural_key(entry.display_name))
    if mode == LibrarySortMode.FORMAT:
        return (FORMAT_RANK.get(entry.format_badge, 99), natural_key(entry.display_name))
    if mode == LibrarySortMode.RECENTLY_USED:
        return (recent, entry.modified_ns, natural_key(entry.display_name))
    return (natural_key(entry.display_name),)


def _category_sort_key(
    category: CategoryInfo,
    mode: LibrarySortMode,
    recent_paths: frozenset,
) -> tuple:
    if category.is_all_bucket:
        name_key: list = []
    else:
        name_key = natural_key(category.category_name)
    path = os.path.normcase(os.path.abspath(category.folder_path))
    recent = 0 if path in recent_paths else 1
    if mode == LibrarySortMode.MODIFIED_TIME:
        return (category.modified_ns, name_key)
    if mode == LibrarySortMode.POSE_COUNT:
        return (len(category.entries), name_key)
    if mode == LibrarySortMode.RECENTLY_USED:
        return (recent, category.modified_ns, name_key)
    if mode == LibrarySortMode.FORMAT:
        badges = {entry.format_badge for entry in category.entries}
        rank = min((FORMAT_RANK.get(badge, 99) for badge in badges), default=99)
        return (rank, name_key)
    return (name_key,)


def sort_categories(
    categories: Iterable[CategoryInfo],
    mode: str | LibrarySortMode,
    descending: bool = False,
    recent_paths: Sequence[str] = (),
) -> List[CategoryInfo]:
    mode_value = LibrarySortMode(mode)
    recent = frozenset(
        os.path.normcase(os.path.abspath(path)) for path in recent_paths if path
    )
    ordered = sorted(
        categories,
        key=lambda category: _category_sort_key(category, mode_value, recent),
        reverse=descending,
    )
    if mode_value == LibrarySortMode.NAME:
        all_bucket = [c for c in ordered if c.is_all_bucket]
        rest = [c for c in ordered if not c.is_all_bucket]
        ordered = all_bucket + (list(reversed(rest)) if descending else rest)
    return ordered


def sort_poses(
    entries: Iterable[PoseFileEntry],
    mode: str | LibrarySortMode,
    descending: bool = False,
    recent_paths: Sequence[str] = (),
) -> List[PoseFileEntry]:
    mode_value = LibrarySortMode(mode)
    recent = frozenset(
        os.path.normcase(os.path.abspath(path)) for path in recent_paths if path
    )
    return sorted(
        entries,
        key=lambda entry: _entry_sort_key(entry, mode_value, recent),
        reverse=descending,
    )


def resolve_view_mode(value: str) -> LibraryViewMode:
    try:
        return LibraryViewMode(value)
    except ValueError:
        return LibraryViewMode.LIST


def resolve_sort_mode(value: str) -> LibrarySortMode:
    try:
        return LibrarySortMode(value)
    except ValueError:
        return LibrarySortMode.NAME

