"""Pose library scanning, caching and persistence (no PyQt)."""

from apc.library.models import CategoryInfo, PoseFileEntry, resolve_category_cover_path
from apc.library.database import AnimationDatabase
from apc.library.index_cache import LibraryIndexStore, library_signature
from apc.library.repository import AnimationRepository, default_repository
from apc.library.scanner import (
    POSE_SOURCE_TAB_KEYS,
    SUPPORTED_POSE_EXTENSIONS,
    filter_categories_by_query,
    infer_pose_source_tab,
    scan_all_source_tabs,
    scan_categories,
    scan_directory,
)

__all__ = [
    "AnimationRepository",
    "AnimationDatabase",
    "CategoryInfo",
    "LibraryIndexStore",
    "PoseFileEntry",
    "POSE_SOURCE_TAB_KEYS",
    "SUPPORTED_POSE_EXTENSIONS",
    "default_repository",
    "filter_categories_by_query",
    "infer_pose_source_tab",
    "library_signature",
    "resolve_category_cover_path",
    "scan_all_source_tabs",
    "scan_categories",
    "scan_directory",
]

