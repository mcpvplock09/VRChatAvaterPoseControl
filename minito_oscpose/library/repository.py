"""Three-tier animation cache repository: RAM, SQLite-ready, disk."""

from __future__ import annotations

import hashlib
import os
import threading
from typing import Callable, Dict, Optional, Tuple

from minito_oscpose.core.animation import ParsedAnimation
from minito_oscpose.library.database import AnimationDatabase
from minito_oscpose.library.serialize import dumps_animation, loads_animation


CACHE_DIR_NAME = ".minito_cache"


class AnimationRepository:
    """Parse once, then serve identical ``ParsedAnimation`` objects from cache."""

    def __init__(
        self,
        parse_fn: Callable[[str], ParsedAnimation],
        base_dir: Optional[str] = None,
        database: Optional[AnimationDatabase] = None,
    ) -> None:
        self.parse_fn = parse_fn
        self.base_dir = os.path.abspath(base_dir or os.getcwd())
        self.database = database or AnimationDatabase(self.base_dir)
        self._lock = threading.RLock()
        self._ram: Dict[str, Tuple[int, int, ParsedAnimation]] = {}
        self.cache_hits = 0
        self.cache_misses = 0

    @staticmethod
    def _file_signature(path: str) -> Tuple[int, int]:
        st = os.stat(path)
        mtime_ns = int(getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9)))
        return mtime_ns, int(st.st_size)

    @staticmethod
    def _path_hash(path: str) -> str:
        norm = os.path.normcase(os.path.abspath(path))
        return hashlib.sha1(norm.encode("utf-8", errors="ignore")).hexdigest()

    def get_cache_filepath(self, filepath: str, pose_root: Optional[str] = None) -> str:
        cache_root = pose_root or self.base_dir
        return os.path.join(cache_root, CACHE_DIR_NAME, "anims", f"{self._path_hash(filepath)}.mcache")

    def load(self, filepath: str, pose_root: Optional[str] = None) -> ParsedAnimation:
        norm = os.path.normcase(os.path.abspath(filepath))
        mtime_ns, size = self._file_signature(filepath)
        with self._lock:
            hit = self._ram.get(norm)
            if hit is not None and hit[:2] == (mtime_ns, size):
                self.cache_hits += 1
                return hit[2]

        db_hit = self.database.get(norm, mtime_ns, size, pose_root=pose_root)
        if db_hit is not None:
            with self._lock:
                self._ram[norm] = (mtime_ns, size, db_hit)
                self.cache_hits += 1
            return db_hit

        cache_file = self.get_cache_filepath(filepath, pose_root=pose_root)
        if os.path.isfile(cache_file):
            try:
                with open(cache_file, "rb") as stream:
                    blob = stream.read()
                cached = loads_animation(blob, mtime_ns, size)
            except OSError:
                cached = None
            if cached is not None:
                try:
                    self.database.put(
                        norm,
                        filepath,
                        os.path.basename(os.path.dirname(filepath)),
                        cached.name,
                        mtime_ns,
                        size,
                        cached,
                        blob,
                        pose_root=pose_root,
                    )
                except Exception:
                    pass
                with self._lock:
                    self._ram[norm] = (mtime_ns, size, cached)
                    self.cache_hits += 1
                return cached

        parsed = self.parse_fn(filepath)
        blob = dumps_animation(parsed, mtime_ns, size)
        with self._lock:
            self._ram[norm] = (mtime_ns, size, parsed)
            self.cache_misses += 1
        try:
            self.database.put(
                norm,
                filepath,
                os.path.basename(os.path.dirname(filepath)),
                parsed.name,
                mtime_ns,
                size,
                parsed,
                blob,
                pose_root=pose_root,
            )
            os.makedirs(os.path.dirname(cache_file), exist_ok=True)
            tmp = f"{cache_file}.tmp.{threading.get_ident()}"
            with open(tmp, "wb") as stream:
                stream.write(blob)
            os.replace(tmp, cache_file)
        except Exception:
            pass
        return parsed

    def clear(self) -> None:
        with self._lock:
            self._ram.clear()
            self.cache_hits = 0
            self.cache_misses = 0
        self.database.clear()

    def close(self) -> None:
        self.database.close()


def _default_parse_fn(filepath: str) -> ParsedAnimation:
    from minito_oscpose.formats.registry import DEFAULT_PARSER_REGISTRY

    return DEFAULT_PARSER_REGISTRY.parse_file(filepath)


default_repository = AnimationRepository(parse_fn=_default_parse_fn)

