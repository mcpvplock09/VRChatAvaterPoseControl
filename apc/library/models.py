"""Library data types shared by scanner, cache and UI."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class PoseFileEntry:
    display_name: str
    filepath: str
    category: str
    source_tab: str = "UnityAnim"
    modified_ns: int = 0

    @property
    def format_badge(self) -> str:
        ext = os.path.splitext(self.filepath)[1].lower().lstrip(".")
        return ext.upper() if ext else "ANIM"


@dataclass
class CategoryInfo:
    category_name: str
    folder_path: str
    entries: List[PoseFileEntry] = field(default_factory=list)
    cover_path: Optional[str] = None
    is_all_bucket: bool = False
    source_tab: str = "UnityAnim"
    modified_ns: int = 0

    @property
    def has_custom_cover(self) -> bool:
        return bool(self.cover_path and os.path.isfile(self.cover_path))


def resolve_category_cover_path(folder_path: str) -> Optional[str]:
    if not folder_path or not os.path.isdir(folder_path):
        return None
    exact_jpg = os.path.join(folder_path, "cover.jpg")
    if os.path.isfile(exact_jpg) and os.path.getsize(exact_jpg) > 0:
        return exact_jpg
    try:
        files = os.listdir(folder_path)
    except OSError:
        return None
    lower_map = {f.lower(): f for f in files}
    for candidate in ("cover.jpg", "cover.jpeg", "cover.png"):
        if candidate in lower_map:
            full = os.path.join(folder_path, lower_map[candidate])
            if os.path.isfile(full) and os.path.getsize(full) > 0:
                return full
    return None

