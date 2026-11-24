from __future__ import annotations

import os
import shutil

from minito_oscpose.formats import parse_animation
from minito_oscpose.library import (
    AnimationRepository,
    filter_categories_by_query,
    scan_all_three_source_tabs,
    scan_categories,
)
from minito_oscpose.library.scanner import SUPPORTED_POSE_EXTENSIONS
from minito_oscpose.ui.library_types import (
    LibrarySortMode,
    sort_categories,
    sort_poses,
)


def test_scan_preserves_source_tab_and_excludes_dae(tmp_path):
    for tab, ext in (
        ("UnityAnim", ".anim"),
        ("MMDAnim", ".vmd"),
        ("AdobeMixamo", ".fbx"),
    ):
        folder = tmp_path / tab / "cat"
        folder.mkdir(parents=True)
        (folder / f"pose{ext}").write_bytes(b"x")
    (tmp_path / "UnityAnim" / "legacy.dae").write_bytes(b"<COLLADA/>")

    tabs = scan_all_three_source_tabs(str(tmp_path))
    assert set(tabs) == {"UnityAnim", "MMDAnim", "AdobeMixamo"}
    for tab, categories in tabs.items():
        assert categories and categories[0].is_all_bucket
        assert all(entry.source_tab == tab for cat in categories for entry in cat.entries)
    assert ".dae" not in SUPPORTED_POSE_EXTENSIONS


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
    from minito_oscpose.library.models import CategoryInfo, PoseFileEntry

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
    from minito_oscpose.library.models import CategoryInfo, PoseFileEntry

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

