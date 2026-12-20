"""Scroll-path behaviour of the pose library thumbnail pipeline."""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("APC_DISABLE_POSE_THUMB_GENERATION", "1")

try:
    from PyQt6.QtCore import QModelIndex, QSize, Qt
    from PyQt6.QtWidgets import QApplication
except ImportError:  # pragma: no cover - headless-only environments
    QApplication = None


@unittest.skipIf(QApplication is None, "PyQt6 not installed")
class LibraryThumbnailPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _provider(self):
        from apc.ui.library_pane import _LibraryIconProvider

        return _LibraryIconProvider(os.getcwd())

    @staticmethod
    def _row(path: str):
        from apc.library.models import PoseFileEntry
        from apc.ui.library_pane import _LibraryRow

        entry = PoseFileEntry(
            display_name=os.path.splitext(os.path.basename(path))[0],
            filepath=path,
            category="Cat",
            source_tab="UnityAnim",
            modified_ns=0,
        )
        return _LibraryRow(
            key=path,
            kind="pose",
            title=entry.display_name,
            subtitle="",
            badge="ANIM",
            payload=entry,
        )

    def test_paint_path_never_hits_disk_or_sqlite(self):
        from apc.rendering import GLOBAL_POSE_THUMB_SERVICE
        from apc.ui.theme import DARK

        provider = self._provider()
        try:
            service = GLOBAL_POSE_THUMB_SERVICE
            original = service.get_cached_pose_qpixmap_fast

            def boom(*_a, **_k):
                raise AssertionError("pose_icon must not do synchronous lookups")

            service.get_cached_pose_qpixmap_fast = boom
            try:
                pixmap = provider.pose_icon(
                    self._row(os.path.join(os.getcwd(), "missing.anim")),
                    QSize(64, 64),
                    DARK,
                )
            finally:
                service.get_cached_pose_qpixmap_fast = original
            self.assertFalse(pixmap.isNull())
        finally:
            provider.shutdown()

    def test_thumbnail_arrival_invalidates_only_its_own_icons(self):
        from apc.ui.library_pane import _norm_path
        from apc.ui.theme import DARK

        provider = self._provider()
        try:
            a = self._row(os.path.join(os.getcwd(), "a.anim"))
            b = self._row(os.path.join(os.getcwd(), "b.anim"))
            size = QSize(48, 48)
            provider.pose_icon(a, size, DARK)
            provider.pose_icon(b, size, DARK)
            self.assertEqual(len(provider._cache), 2)

            ready = []
            provider.thumbnail_ready.connect(ready.append)
            payload = (2, 2, 8, bytes([255, 0, 0, 255]) * 4)
            provider._on_thumbnail_loaded(
                provider._generation,
                _norm_path(a.key),
                True,
                payload,
            )
            keys = {key[1] for key in provider._cache}
            self.assertNotIn(_norm_path(a.key), keys)
            self.assertIn(_norm_path(b.key), keys)
            self.assertEqual(ready, [_norm_path(a.key)])
        finally:
            provider.shutdown()

    def test_skipped_task_is_not_marked_missing(self):
        from apc.ui.library_pane import _THUMB_SKIPPED, _norm_path

        provider = self._provider()
        try:
            path = _norm_path(os.path.join(os.getcwd(), "later.anim"))
            provider._on_thumbnail_loaded(
                provider._generation,
                path,
                True,
                _THUMB_SKIPPED,
            )
            self.assertNotIn((path, True), provider._missing)
        finally:
            provider.shutdown()

    def test_worker_prefers_visible_rows_over_prefetch(self):
        provider = self._provider()
        try:
            keys = [(f"p{i}", True) for i in range(5)]
            provider._stopping = True  # never spawn the worker in this test
            with provider._cond:
                provider._wanted = list(keys)
                provider._wanted_set = set(keys)
                self.assertEqual(provider._pick_locked(), keys[0])
                provider._inflight.add(keys[0])
                self.assertEqual(provider._pick_locked(), keys[1])
                provider._done.add(keys[1])
                self.assertEqual(provider._pick_locked(), keys[2])
        finally:
            provider.shutdown()

    def test_gate_drops_rows_that_scrolled_away(self):
        provider = self._provider()
        try:
            keep = ("keep", True)
            drop = ("drop", True)
            with provider._cond:
                provider._wanted = [keep]
                provider._wanted_set = {keep}
            self.assertTrue(provider._generation_gate(keep, provider._generation))
            self.assertFalse(provider._generation_gate(drop, provider._generation))
        finally:
            provider.shutdown()

    def test_model_refresh_path_updates_single_row(self):
        from apc.ui.library_pane import LibraryListModel

        model = LibraryListModel()
        rows = [self._row(os.path.join(os.getcwd(), f"{i}.anim")) for i in range(50)]
        model.set_rows(rows)
        changed = []
        model.dataChanged.connect(lambda top, bottom, roles: changed.append((top.row(), bottom.row())))
        model.refresh_path(rows[37].key.upper() if os.name == "nt" else rows[37].key)
        self.assertEqual(changed, [(37, 37)])

    def test_visible_range_is_logarithmic_and_correct(self):
        from apc.ui.library_pane import _LibraryPanel
        from apc.ui.library_types import LibraryViewMode
        from apc.ui.theme import DARK

        provider = self._provider()
        try:
            panel = _LibraryPanel("pose", provider, LibraryViewMode.LIST, DARK)
            panel.resize(320, 480)
            rows = [
                self._row(os.path.join(os.getcwd(), f"{i:05d}.anim"))
                for i in range(5000)
            ]
            panel.set_rows(rows)
            panel.show()
            self.app.processEvents()

            first, last = panel._visible_row_range()
            self.assertEqual(first, 0)
            self.assertGreater(last, first)
            self.assertLess(last, 40)

            panel.view.verticalScrollBar().setValue(panel.view.verticalScrollBar().maximum() // 2)
            self.app.processEvents()
            first, last = panel._visible_row_range()
            self.assertGreater(first, 1000)
            rect = panel.view.visualRect(panel.model.index(first))
            self.assertGreaterEqual(rect.bottom(), 0)
            before = panel.view.visualRect(panel.model.index(first - 1))
            self.assertLess(before.bottom(), 0)
            panel.close()
        finally:
            provider.shutdown()


if __name__ == "__main__":
    unittest.main()
