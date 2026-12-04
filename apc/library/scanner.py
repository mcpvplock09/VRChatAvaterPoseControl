"""Pose library scanning without side effects or GUI dependencies."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

from apc.library.models import CategoryInfo, PoseFileEntry, resolve_category_cover_path


SUPPORTED_POSE_EXTENSIONS: Tuple[str, ...] = (
    ".anim",
    ".json",
    ".vmd",
    ".vpd",
)

POSE_SOURCE_TAB_KEYS: Tuple[str, ...] = ("UnityAnim", "MMDAnim")

POSE_SOURCE_TAB_EXTENSIONS: Dict[str, Tuple[str, ...]] = {
    "UnityAnim": (".anim", ".json"),
    "MMDAnim": (".vmd", ".vpd"),
}

LEGACY_SOURCE_CONTAINERS = frozenset(
    ("unityanim", "mmdanim", "adobemixamo")
)

ROOT_CATEGORY_LABEL = "[Root Directory]"
ALL_POSES_LABEL = "All Poses"


@dataclass
class _ScannedCategory:
    entries: List[PoseFileEntry] = field(default_factory=list)
    fallback_folder: str = ""


def infer_pose_source_tab(
    filepath: str,
    root_dir: Optional[str] = None,
) -> Optional[str]:
    """Infer the APC source tab from the extension, not its directory."""
    del root_dir
    ext = os.path.splitext(filepath)[1].lower()
    if ext in POSE_SOURCE_TAB_EXTENSIONS["UnityAnim"]:
        return "UnityAnim"
    if ext in POSE_SOURCE_TAB_EXTENSIONS["MMDAnim"]:
        return "MMDAnim"
    return None


def _relative_category_parts(root_dir: str, dirpath: str) -> Tuple[str, ...]:
    relative = os.path.relpath(dirpath, root_dir)
    if relative == ".":
        return ()
    parts = tuple(part for part in relative.replace("\\", "/").split("/") if part)
    if parts and parts[0].lower() in LEGACY_SOURCE_CONTAINERS:
        return parts[1:]
    return parts


def _category_name(parts: Tuple[str, ...]) -> str:
    return ROOT_CATEGORY_LABEL if not parts else " / ".join(parts)


def _scan_root(
    root_dir: str,
) -> Dict[str, Dict[str, _ScannedCategory]]:
    groups: Dict[str, Dict[str, _ScannedCategory]] = {
        tab: {} for tab in POSE_SOURCE_TAB_KEYS
    }
    if not os.path.isdir(root_dir):
        return groups

    for dirpath, dirnames, filenames in os.walk(root_dir):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        category_name = _category_name(_relative_category_parts(root_dir, dirpath))
        for filename in sorted(filenames):
            filepath = os.path.join(dirpath, filename)
            tab = infer_pose_source_tab(filepath)
            if tab is None:
                continue
            group = groups[tab].setdefault(category_name, _ScannedCategory())
            if not group.fallback_folder:
                group.fallback_folder = dirpath
            try:
                modified_ns = os.stat(filepath).st_mtime_ns
            except OSError:
                modified_ns = 0
            group.entries.append(
                PoseFileEntry(
                    display_name=os.path.splitext(filename)[0],
                    filepath=filepath,
                    category=category_name,
                    source_tab=tab,
                    modified_ns=modified_ns,
                )
            )

    for tab_groups in groups.values():
        for group in tab_groups.values():
            group.entries.sort(key=lambda entry: entry.display_name.casefold())
    return groups


def _category_folder(
    root_dir: str,
    tab: str,
    category_name: str,
    fallback_folder: str,
) -> str:
    if category_name == ROOT_CATEGORY_LABEL:
        return root_dir
    parts = category_name.split(" / ")
    unified = os.path.join(root_dir, *parts)
    if os.path.isdir(unified):
        return unified
    legacy = os.path.join(root_dir, tab, *parts)
    if os.path.isdir(legacy):
        return legacy
    return fallback_folder


def _scan_directory_from_groups(
    groups: Dict[str, _ScannedCategory],
) -> Dict[str, List[PoseFileEntry]]:
    return {
        category_name: list(group.entries)
        for category_name, group in groups.items()
        if group.entries
    }


def scan_directory(
    root_dir: str,
    source_tab: Optional[str] = None,
) -> Dict[str, List[PoseFileEntry]]:
    """Return category entries for one tab, or a merged view when omitted."""
    groups = _scan_root(root_dir)
    if source_tab in POSE_SOURCE_TAB_KEYS:
        return _scan_directory_from_groups(groups[source_tab])

    merged: Dict[str, List[PoseFileEntry]] = {}
    for tab in POSE_SOURCE_TAB_KEYS:
        for category_name, entries in _scan_directory_from_groups(groups[tab]).items():
            merged.setdefault(category_name, []).extend(entries)
    for entries in merged.values():
        entries.sort(key=lambda entry: (entry.display_name.casefold(), entry.source_tab))
    return merged


def _categories_for_tab(
    root_dir: str,
    tab: str,
    groups: Dict[str, _ScannedCategory],
) -> List[CategoryInfo]:
    all_entries: List[PoseFileEntry] = []
    category_infos: List[CategoryInfo] = []
    for category_name, group in sorted(groups.items()):
        if not group.entries:
            continue
        all_entries.extend(group.entries)
        folder_path = _category_folder(
            root_dir,
            tab,
            category_name,
            group.fallback_folder,
        )
        try:
            folder_modified = os.stat(folder_path).st_mtime_ns
        except OSError:
            folder_modified = max(
                (entry.modified_ns for entry in group.entries),
                default=0,
            )
        category_infos.append(
            CategoryInfo(
                category_name=category_name,
                folder_path=folder_path,
                entries=list(group.entries),
                cover_path=resolve_category_cover_path(folder_path),
                is_all_bucket=False,
                source_tab=tab,
                modified_ns=folder_modified,
            )
        )

    root_cover = resolve_category_cover_path(root_dir)
    return [
        CategoryInfo(
            category_name=ALL_POSES_LABEL,
            folder_path=root_dir,
            entries=all_entries,
            cover_path=root_cover,
            is_all_bucket=True,
            source_tab=tab,
            modified_ns=max(
                (entry.modified_ns for entry in all_entries),
                default=0,
            ),
        ),
        *category_infos,
    ]


def scan_categories(
    root_dir: str,
    source_tab: Optional[str] = None,
) -> List[CategoryInfo]:
    tab = source_tab if source_tab in POSE_SOURCE_TAB_KEYS else "UnityAnim"
    groups = _scan_root(root_dir)
    return _categories_for_tab(root_dir, tab, groups[tab])


def scan_all_source_tabs(root_dir: str) -> Dict[str, List[CategoryInfo]]:
    groups = _scan_root(root_dir)
    return {
        tab: _categories_for_tab(root_dir, tab, groups[tab])
        for tab in POSE_SOURCE_TAB_KEYS
    }


def filter_categories_by_query(
    categories: Iterable[CategoryInfo],
    query: str,
) -> List[CategoryInfo]:
    non_empty = [c for c in categories if c.is_all_bucket or c.entries]
    q = query.strip().lower()
    if not q:
        return non_empty
    matched: List[CategoryInfo] = []
    for cat in non_empty:
        if q in cat.category_name.lower():
            matched.append(cat)
            continue
        filtered = [
            entry
            for entry in cat.entries
            if q in entry.display_name.lower() or q in entry.category.lower()
        ]
        if filtered:
            matched.append(
                CategoryInfo(
                    category_name=cat.category_name,
                    folder_path=cat.folder_path,
                    entries=filtered,
                    cover_path=cat.cover_path,
                    is_all_bucket=cat.is_all_bucket,
                    source_tab=cat.source_tab,
                    modified_ns=cat.modified_ns,
                )
            )
    return matched
