"""Persistent pose-library index cache."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from apc.library.models import CategoryInfo, PoseFileEntry
from apc.paths import get_application_base_dir


DB_FILENAME = "apc_pose_library.db"
INDEX_META_KEY = "pose_library_index"
INDEX_VERSION = 1


def _entry_payload(entry: PoseFileEntry) -> Dict[str, Any]:
    return {
        "display_name": entry.display_name,
        "filepath": entry.filepath,
        "category": entry.category,
        "source_tab": entry.source_tab,
        "modified_ns": entry.modified_ns,
    }


def _category_payload(category: CategoryInfo) -> Dict[str, Any]:
    return {
        "category_name": category.category_name,
        "folder_path": category.folder_path,
        "entries": [_entry_payload(entry) for entry in category.entries],
        "cover_path": category.cover_path,
        "is_all_bucket": category.is_all_bucket,
        "source_tab": category.source_tab,
        "modified_ns": category.modified_ns,
    }


def _tabs_payload(tabs: Dict[str, List[CategoryInfo]]) -> Dict[str, List[Dict[str, Any]]]:
    return {
        tab: [_category_payload(category) for category in categories]
        for tab, categories in tabs.items()
    }


def _category_from_payload(payload: Dict[str, Any]) -> CategoryInfo:
    return CategoryInfo(
        category_name=str(payload.get("category_name", "")),
        folder_path=str(payload.get("folder_path", "")),
        entries=[
            PoseFileEntry(
                display_name=str(entry.get("display_name", "")),
                filepath=str(entry.get("filepath", "")),
                category=str(entry.get("category", "")),
                source_tab=str(entry.get("source_tab", "")),
                modified_ns=int(entry.get("modified_ns", 0) or 0),
            )
            for entry in payload.get("entries", [])
            if isinstance(entry, dict)
        ],
        cover_path=payload.get("cover_path") or None,
        is_all_bucket=bool(payload.get("is_all_bucket", False)),
        source_tab=str(payload.get("source_tab", "")),
        modified_ns=int(payload.get("modified_ns", 0) or 0),
    )


def library_signature(tabs: Dict[str, List[CategoryInfo]]) -> str:
    payload = json.dumps(
        _tabs_payload(tabs),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


class LibraryIndexStore:
    """Store the last complete library scan in the shared APC SQLite cache."""

    def __init__(self, library_root: str) -> None:
        self.library_root = os.path.abspath(library_root)
        self._lock = threading.RLock()

    def _get_db_path(self) -> Path:
        cache_dir = Path(self.library_root) / ".apc_cache"
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            cache_dir = get_application_base_dir() / ".apc_cache"
            cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir / DB_FILENAME

    @staticmethod
    def _connect(db_path: Path) -> sqlite3.Connection:
        conn = sqlite3.connect(str(db_path), timeout=2.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _ensure_schema(self, db_path: Path) -> None:
        with self._connect(db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS meta_index (
                    meta_key TEXT PRIMARY KEY,
                    tree_sig_json TEXT,
                    payload_json TEXT,
                    updated_at REAL
                )
                """
            )

    def load(self) -> Optional[Dict[str, List[CategoryInfo]]]:
        normalized_root = os.path.normcase(self.library_root)
        db_path = self._get_db_path()
        try:
            with self._lock:
                self._ensure_schema(db_path)
                with self._connect(db_path) as conn:
                    row = conn.execute(
                        """
                        SELECT tree_sig_json, payload_json
                        FROM meta_index
                        WHERE meta_key = ?
                        """,
                        (INDEX_META_KEY,),
                    ).fetchone()
        except (OSError, sqlite3.Error):
            return None
        if not row or not row[0] or not row[1]:
            return None
        try:
            metadata = json.loads(row[0])
            if (
                int(metadata.get("version", 0)) != INDEX_VERSION
                or str(metadata.get("root", "")) != normalized_root
            ):
                return None
            payload = json.loads(row[1])
            tabs_payload = payload.get("tabs", {})
            if not isinstance(tabs_payload, dict):
                return None
            return {
                str(tab): [
                    _category_from_payload(category)
                    for category in categories
                    if isinstance(category, dict)
                ]
                for tab, categories in tabs_payload.items()
                if isinstance(categories, list)
            }
        except (TypeError, ValueError, json.JSONDecodeError):
            return None

    def save(self, tabs: Dict[str, List[CategoryInfo]]) -> bool:
        normalized_root = os.path.normcase(self.library_root)
        metadata = json.dumps(
            {
                "version": INDEX_VERSION,
                "root": normalized_root,
                "signature": library_signature(tabs),
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        payload = json.dumps(
            {"tabs": _tabs_payload(tabs)},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        db_path = self._get_db_path()
        try:
            with self._lock:
                self._ensure_schema(db_path)
                with self._connect(db_path) as conn:
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO meta_index
                        (meta_key, tree_sig_json, payload_json, updated_at)
                        VALUES (?, ?, ?, julianday('now'))
                        """,
                        (INDEX_META_KEY, metadata, payload),
                    )
            return True
        except (OSError, sqlite3.Error):
            return False
