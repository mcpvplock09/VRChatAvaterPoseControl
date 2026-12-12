from __future__ import annotations

import os
import shutil
import sqlite3

from apc.formats import parse_animation
from apc.library import (
    AnimationRepository,
    LibraryIndexStore,
    filter_categories_by_query,
    library_signature,
    scan_all_source_tabs,
    scan_categories,
)
from apc.library.scanner import SUPPORTED_POSE_EXTENSIONS
from apc.ui.library_types import (
    LibrarySortMode,
    sort_categories,
    sort_poses,
)


def test_scan_unified_category_splits_by_extension(tmp_path):
    folder = tmp_path / "Shared"
    folder.mkdir()
    for filename in (
        "unity.anim",
        "unity.json",
        "mmd.vmd",
        "mmd.vpd",
        "ignored.fbx",
        "ignored.bvh",
        "legacy.dae",
    ):
        (folder / filename).write_bytes(b"x")

    tabs = scan_all_source_tabs(str(tmp_path))
    assert set(tabs) == {"UnityAnim", "MMDAnim"}
    unity_entries = [
        entry
        for category in tabs["UnityAnim"]
        if not category.is_all_bucket
        for entry in category.entries
    ]
    assert sorted(entry.display_name for entry in unity_entries) == ["unity", "unity"]
    assert {
        entry.filepath.rsplit(".", 1)[-1]
        for entry in unity_entries
    } == {"anim", "json"}
    assert {
        entry.filepath.rsplit(".", 1)[-1]
        for category in tabs["MMDAnim"]
        if not category.is_all_bucket
        for entry in category.entries
    } == {"vmd", "vpd"}
    for tab, categories in tabs.items():
        assert categories and categories[0].is_all_bucket
        assert all(entry.source_tab == tab for cat in categories for entry in cat.entries)
        assert [
            cat.category_name for cat in categories if not cat.is_all_bucket
        ] == ["Shared"]
    assert not any(
        entry.filepath.endswith((".fbx", ".bvh", ".dae"))
        for categories in tabs.values()
        for category in categories
        for entry in category.entries
    )
    assert ".dae" not in SUPPORTED_POSE_EXTENSIONS


def test_scan_legacy_source_folders_is_transparent(tmp_path):
    unity_folder = tmp_path / "UnityAnim" / "SetA"
    mmd_folder = tmp_path / "MMDAnim" / "SetA"
    ignored_folder = tmp_path / "AdobeMixamo" / "SetA"
    for folder in (unity_folder, mmd_folder, ignored_folder):
        folder.mkdir(parents=True)
    (unity_folder / "1.anim").write_bytes(b"x")
    (mmd_folder / "1.vmd").write_bytes(b"x")
    (mmd_folder / "2.vpd").write_bytes(b"x")
    (ignored_folder / "old.fbx").write_bytes(b"x")

    tabs = scan_all_source_tabs(str(tmp_path))
    unity_categories = [c for c in tabs["UnityAnim"] if not c.is_all_bucket]
    mmd_categories = [c for c in tabs["MMDAnim"] if not c.is_all_bucket]
    assert [c.category_name for c in unity_categories] == ["SetA"]
    assert [c.category_name for c in mmd_categories] == ["SetA"]
    assert [e.display_name for e in unity_categories[0].entries] == ["1"]
    assert [e.display_name for e in mmd_categories[0].entries] == ["1", "2"]
    assert not any(
        entry.filepath.endswith(".fbx")
        for categories in tabs.values()
        for category in categories
        for entry in category.entries
    )


def test_library_index_cache_roundtrip_tracks_root_and_signature(tmp_path):
    folder = tmp_path / "Cached"
    folder.mkdir()
    (folder / "1.anim").write_bytes(b"x")
    (folder / "2.vmd").write_bytes(b"x")
    tabs = scan_all_source_tabs(str(tmp_path))
    store = LibraryIndexStore(str(tmp_path))
    assert store.save(tabs)

    loaded = store.load()
    assert loaded is not None
    assert library_signature(loaded) == library_signature(tabs)
    assert [
        entry.display_name
        for entry in loaded["UnityAnim"][0].entries
    ] == ["1"]
    assert [
        entry.display_name
        for entry in loaded["MMDAnim"][0].entries
    ] == ["2"]

    other_root = tmp_path / "Other"
    other_root.mkdir()
    assert LibraryIndexStore(str(other_root)).load() is None


def test_pose_thumbnail_schema_migrates_nullable_fast_metadata(tmp_path):
    from apc.rendering import ApcPoseDatabase

    cache_dir = tmp_path / ".apc_cache"
    cache_dir.mkdir()
    db_path = cache_dir / "apc_pose_library.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE pose_thumbnails (
                cache_key TEXT PRIMARY KEY,
                norm_path TEXT,
                vrm_sig TEXT,
                width INTEGER,
                height INTEGER,
                is_dark INTEGER,
                png_blob BLOB,
                updated_at REAL
            )
            """
        )
    database = ApcPoseDatabase()
    database.get_db_path(str(tmp_path))
    with sqlite3.connect(db_path) as conn:
        columns = {
            str(row[1])
            for row in conn.execute("PRAGMA table_info(pose_thumbnails)")
        }
    assert {
        "source_mtime_ns",
        "source_size",
        "vrm_mtime_ns",
        "vrm_size",
    }.issubset(columns)


def test_repository_hit_and_miss_are_identical(tmp_path):
    fixture_dir = tmp_path / "UnityAnim" / "cat"
    fixture_dir.mkdir(parents=True)
    fixture = fixture_dir / "pose.anim"
    shutil.copyfile("tests/fixtures/inputs/unity_cute_peace.anim", fixture)

    repository = AnimationRepository(parse_fn=parse_animation, base_dir=str(tmp_path))
    fresh = repository.load(str(fixture), pose_root=str(tmp_path))
    assert repository.cache_misses == 1
    assert fresh == repository.load(str(fixture), pose_root=str(tmp_path))
    assert repository.cache_hits == 1

    repository.clear()
    assert repository.load(str(fixture), pose_root=str(tmp_path)) == fresh


def test_repository_recovers_from_corrupt_disk_cache(tmp_path):
    fixture_dir = tmp_path / "UnityAnim" / "cat"
    fixture_dir.mkdir(parents=True)
    fixture = fixture_dir / "pose.anim"
    shutil.copyfile("tests/fixtures/inputs/unity_cute_peace.anim", fixture)

    repository = AnimationRepository(parse_fn=parse_animation, base_dir=str(tmp_path))
    repository.load(str(fixture), pose_root=str(tmp_path))
    cache_file = repository.get_cache_filepath(str(fixture), pose_root=str(tmp_path))
    with open(cache_file, "wb") as stream:
        stream.write(b"corrupt")

    parsed = repository.load(str(fixture), pose_root=str(tmp_path))
    assert len(parsed.curves) > 0


def test_filter_categories_by_query():
    from apc.library.models import CategoryInfo, PoseFileEntry

    categories = [
        CategoryInfo(
            "Hands",
            "/tmp/Hands",
            [PoseFileEntry("Peace", "/tmp/Hands/Peace.anim", "Hands")],
        ),
        CategoryInfo(
            "Sitting",
            "/tmp/Sitting",
            [PoseFileEntry("Relaxed", "/tmp/Sitting/Relaxed.anim", "Sitting")],
        ),
    ]
    assert [c.category_name for c in filter_categories_by_query(categories, "peace")] == ["Hands"]


def test_sort_helpers_order_naturally_and_by_metadata():
    from apc.library.models import CategoryInfo, PoseFileEntry

    entries = [
        PoseFileEntry("Pose 10", "/p/10.anim", "Cat", modified_ns=300),
        PoseFileEntry("Pose 2", "/p/2.anim", "Cat", modified_ns=100),
        PoseFileEntry("Pose 1", "/p/1.vmd", "Cat", modified_ns=200),
    ]
    assert [e.display_name for e in sort_poses(entries, LibrarySortMode.NAME)] == [
        "Pose 1",
        "Pose 2",
        "Pose 10",
    ]
    assert sort_poses(entries, LibrarySortMode.MODIFIED_TIME, descending=True)[0].display_name == "Pose 10"
    assert sort_poses(entries, LibrarySortMode.FORMAT)[0].format_badge == "ANIM"

    categories = [
        CategoryInfo("B", "/b", [], modified_ns=3),
        CategoryInfo("A", "/a", [PoseFileEntry("x", "/a/x.anim", "A")], modified_ns=1),
    ]
    assert sort_categories(categories, LibrarySortMode.POSE_COUNT, descending=True)[0].category_name == "A"

