"""SQLite WAL animation cache (one long-lived connection per thread)."""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from typing import Dict, Optional, Tuple

from minito_oscpose.library.serialize import loads_animation


DB_FILENAME = "minito_pose_library.db"


class AnimationDatabase:
    def __init__(self, base_dir: str) -> None:
        self.base_dir = os.path.abspath(base_dir)
        self._lock = threading.RLock()
        self._connections: Dict[Tuple[int, str], sqlite3.Connection] = {}
        self._initialized: set = set()

    def get_db_path(self, pose_root: Optional[str] = None) -> str:
        root = os.path.abspath(pose_root or self.base_dir)
        cache_dir = os.path.join(root, ".minito_cache")
        os.makedirs(cache_dir, exist_ok=True)
        return os.path.join(cache_dir, DB_FILENAME)

    def _connect(self, db_path: str) -> sqlite3.Connection:
        key = (threading.get_ident(), db_path)
        conn = self._connections.get(key)
        if conn is None:
            conn = sqlite3.connect(db_path, timeout=10.0, check_same_thread=False)
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA temp_store=MEMORY;")
            self._connections[key] = conn
        return conn

    def _ensure_schema(self, db_path: str) -> None:
        if db_path in self._initialized:
            return
        conn = self._connect(db_path)
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS animations (
                norm_path TEXT PRIMARY KEY,
                filepath TEXT,
                category_name TEXT,
                display_name TEXT,
                mtime_ns INTEGER,
                file_size INTEGER,
                duration REAL,
                sample_rate REAL,
                source_format TEXT,
                curve_count INTEGER,
                mcache_blob BLOB,
                updated_at REAL
            );
            CREATE INDEX IF NOT EXISTS idx_animations_cat ON animations(category_name);
            """
        )
        self._initialized.add(db_path)

    def get(
        self,
        norm_path: str,
        expected_mtime_ns: int,
        expected_size: int,
        pose_root: Optional[str] = None,
    ):
        db_path = self.get_db_path(pose_root)
        self._ensure_schema(db_path)
        with self._lock:
            conn = self._connect(db_path)
            row = conn.execute(
                "SELECT mtime_ns, file_size, mcache_blob FROM animations WHERE norm_path = ?",
                (norm_path,),
            ).fetchone()
        if (
            row
            and int(row[0]) == int(expected_mtime_ns)
            and int(row[1]) == int(expected_size)
            and row[2]
        ):
            return loads_animation(bytes(row[2]), expected_mtime_ns, expected_size)
        return None

    def put(
        self,
        norm_path: str,
        filepath: str,
        category_name: str,
        display_name: str,
        mtime_ns: int,
        file_size: int,
        parsed,
        blob: bytes,
        pose_root: Optional[str] = None,
    ) -> None:
        db_path = self.get_db_path(pose_root)
        self._ensure_schema(db_path)
        with self._lock:
            conn = self._connect(db_path)
            conn.execute(
                """
                INSERT OR REPLACE INTO animations
                (norm_path, filepath, category_name, display_name, mtime_ns, file_size,
                 duration, sample_rate, source_format, curve_count, mcache_blob, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    norm_path,
                    filepath,
                    category_name,
                    display_name,
                    int(mtime_ns),
                    int(file_size),
                    float(parsed.duration),
                    float(parsed.sample_rate),
                    parsed.source_format,
                    len(parsed.curves),
                    blob,
                    time.time(),
                ),
            )
            conn.commit()

    def clear(self, pose_root: Optional[str] = None) -> None:
        db_path = self.get_db_path(pose_root)
        self._ensure_schema(db_path)
        with self._lock:
            conn = self._connect(db_path)
            conn.execute("DELETE FROM animations")
            conn.commit()

    def close(self) -> None:
        with self._lock:
            for conn in self._connections.values():
                try:
                    conn.close()
                except Exception:
                    pass
            self._connections.clear()

