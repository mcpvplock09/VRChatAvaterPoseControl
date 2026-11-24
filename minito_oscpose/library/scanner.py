"""Pose library scanning without side effects or GUI dependencies."""

from __future__ import annotations

import os
from typing import Dict, List, Optional, Tuple

from minito_oscpose.library.models import CategoryInfo, PoseFileEntry, resolve_category_cover_path


SUPPORTED_POSE_EXTENSIONS: Tuple[str, ...] = (
    ".anim",
    ".json",
    ".vmd",
    ".vpd",
    ".fbx",
    ".bvh",
)

POSE_SOURCE_TAB_KEYS: Tuple[str, ...] = ("UnityAnim", "MMDAnim", "AdobeMixamo")

POSE_SOURCE_TAB_EXTENSIONS: Dict[str, Tuple[str, ...]] = {
    "UnityAnim": (".anim", ".json"),
    "MMDAnim": (".vmd", ".vpd"),
    "AdobeMixamo": (".fbx", ".bvh"),
}

ROOT_CATEGORY_LABEL = "[Root Directory]"
ALL_POSES_LABEL = "All Poses"


def infer_pose_source_tab(filepath: str, root_dir: str) -> str:
    try:
        rel = os.path.relpath(os.path.abspath(filepath), os.path.abspath(root_dir))
        first_part = rel.replace("\\", "/").split("/", 1)[0].lower()
        if first_part == "unityanim":
            return "UnityAnim"
        if first_part == "mmdanim":
            return "MMDAnim"
        if first_part == "adobemixamo":
            return "AdobeMixamo"
    except ValueError:
        pass
    ext = os.path.splitext(filepath)[1].lower()
    if ext in (".vmd", ".vpd"):
        return "MMDAnim"
    if ext in (".fbx", ".bvh"):
        return "AdobeMixamo"
    return "UnityAnim"


def scan_directory(
    root_dir: str,
    source_tab: Optional[str] = None,
) -> Dict[str, List[PoseFileEntry]]:
    categories: Dict[str, List[PoseFileEntry]] = {}
    if not os.path.isdir(root_dir):
        return categories

    scan_base = root_dir
    if source_tab in POSE_SOURCE_TAB_KEYS:
        sub_candidate = os.path.join(root_dir, source_tab)
        if os.path.isdir(sub_candidate):
            scan_base = sub_candidate

    walk_rows: List[Tuple[str, List[str]]] = []
    for dirpath, dirnames, filenames in os.walk(scan_base):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        walk_rows.append((dirpath, filenames))

    if source_tab == "UnityAnim" and os.path.abspath(scan_base) != os.path.abspath(root_dir):
        reserved = {k.lower() for k in POSE_SOURCE_TAB_KEYS}
        for d_entry in sorted(os.listdir(root_dir)):
            if d_entry.startswith(".") or d_entry.lower() in reserved:
                continue
            legacy_dir = os.path.join(root_dir, d_entry)
            if os.path.isdir(legacy_dir):
                for dirpath, dirnames, filenames in os.walk(legacy_dir):
                    dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
                    walk_rows.append((dirpath, filenames))

    for dirpath, filenames in walk_rows:
        rel_dir = os.path.relpath(dirpath, scan_base)
        category_name = ROOT_CATEGORY_LABEL if rel_dir == "." else rel_dir.replace("\\", " / ")
        pose_files = sorted(
            f for f in filenames if f.lower().endswith(SUPPORTED_POSE_EXTENSIONS)
        )
        if not pose_files:
            continue
        entries: List[PoseFileEntry] = []
        for fname in pose_files:
            full_path = os.path.join(dirpath, fname)
            tab_key = (
                source_tab
                if source_tab in POSE_SOURCE_TAB_KEYS
                else infer_pose_source_tab(full_path, root_dir)
            )
            entries.append(
                PoseFileEntry(
                    display_name=os.path.splitext(fname)[0],
                    filepath=full_path,
                    category=category_name,
                    source_tab=tab_key,
                    modified_ns=os.stat(full_path).st_mtime_ns,
                )
            )
        if entries:
            categories[category_name] = entries
    return categories


def scan_categories(
    root_dir: str,
    source_tab: Optional[str] = None,
) -> List[CategoryInfo]:
    scan_base = root_dir
    eff_tab = source_tab or "UnityAnim"
    if source_tab in POSE_SOURCE_TAB_KEYS and os.path.isdir(os.path.join(root_dir, source_tab)):
        scan_base = os.path.join(root_dir, source_tab)

    raw_map = scan_directory(root_dir, source_tab=source_tab)
    all_entries: List[PoseFileEntry] = []
    category_infos: List[CategoryInfo] = []
    for cat_name, entries in raw_map.items():
        if not entries:
            continue
        all_entries.extend(entries)
        folder_path = (
            scan_base
            if cat_name == ROOT_CATEGORY_LABEL
            else os.path.join(scan_base, *cat_name.split(" / "))
        )
        folder_modified = 0
        try:
            folder_modified = os.stat(folder_path).st_mtime_ns
        except OSError:
            folder_modified = max((entry.modified_ns for entry in entries), default=0)
        category_infos.append(
            CategoryInfo(
                category_name=cat_name,
                folder_path=folder_path,
                entries=entries,
                cover_path=resolve_category_cover_path(folder_path),
                is_all_bucket=False,
                source_tab=eff_tab,
                modified_ns=folder_modified,
            )
        )

    root_cover = resolve_category_cover_path(scan_base) or resolve_category_cover_path(root_dir)
    return [
        CategoryInfo(
            category_name=ALL_POSES_LABEL,
            folder_path=scan_base,
            entries=all_entries,
            cover_path=root_cover,
            is_all_bucket=True,
            source_tab=eff_tab,
            modified_ns=max((entry.modified_ns for entry in all_entries), default=0),
        ),
        *category_infos,
    ]


def scan_all_three_source_tabs(root_dir: str) -> Dict[str, List[CategoryInfo]]:
    return {
        tab_key: scan_categories(root_dir, source_tab=tab_key)
        for tab_key in POSE_SOURCE_TAB_KEYS
    }


def filter_categories_by_query(
    categories: List[CategoryInfo],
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

