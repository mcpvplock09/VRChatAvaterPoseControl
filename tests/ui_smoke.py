"""Offscreen Qt smoke test for the stage-first UI.

Run with an interpreter that has PyQt6, for example:
``.build_venv\\Scripts\\python -m unittest tests.ui_smoke -v``
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("APC_DISABLE_POSE_THUMB_GENERATION", "1")

try:
    from PyQt6.QtTest import QTest
    from PyQt6.QtCore import QPoint, QPointF, QRect, Qt
    from PyQt6.QtGui import QColor, QImage, QWheelEvent
    from PyQt6.QtWidgets import QApplication, QStyleOptionViewItem
except ImportError:  # pragma: no cover - skipped on headless-only environments
    QApplication = None


@unittest.skipIf(QApplication is None, "PyQt6 not installed")
class StageFirstUiSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.app = QApplication.instance() or QApplication([])

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_window_builds_loads_static_pose_and_unity_handles(self):
        from apc.config import ConfigStore
        from apc.core.models import MUSCLE_TABLE
        from apc.ui.controller import MainController
        from apc.ui.main_window import MainWindow
        from apc.ui.joints import MAJOR_JOINT_SPEC_BY_KEY

        store = ConfigStore(Path(self._tmp.name) / "settings.json")
        store.load()
        fixture_pose = (
            Path(__file__).resolve().parent
            / "fixtures"
            / "inputs"
            / "unity_cute_peace.anim"
        )
        store.data.library.recent_pose_paths = [str(fixture_pose)]
        store.save()
        controller = MainController(store)
        window = MainWindow(controller)
        window.show()
        QTest.qWait(500)
        self.assertTrue(hasattr(window, "stream_bar"))
        self.assertTrue(hasattr(window, "stage_toolbar"))
        self.assertTrue(hasattr(window, "playback_bar"))
        self.assertFalse(window.workbench_drawer.isVisible())
        self.assertFalse(hasattr(window, "tweak_summary_label"))
        self.assertIsNone(controller.current_pose_path)
        self.assertIsNone(controller.engine.anim)
        self.assertFalse(window.play_button.isEnabled())
        self.assertTrue(window.enable_stream_button.isEnabled())
        self.assertTrue(
            all(
                controller.engine.current_values[muscle.channel_id] == muscle.rest_value
                for muscle in MUSCLE_TABLE
            )
        )
        window._toggle_workbench()
        self.app.processEvents()
        self.assertTrue(window.workbench_drawer.isVisible())
        self.assertIn("▼", window.workbench_toggle_button.text())
        window._close_workbench()
        self.assertFalse(window.workbench_drawer.isVisible())
        self.assertTrue(hasattr(window, "gaze_studio_button"))
        window._open_gaze_studio()
        QTest.qWait(100)
        self.assertIsNotNone(window._gaze_studio_ref)
        self.assertTrue(hasattr(window._gaze_studio_ref, "lock_button"))
        self.assertTrue(hasattr(window._gaze_studio_ref, "force_check"))
        self.assertTrue(hasattr(window._gaze_studio_ref, "lume_check"))
        self.assertTrue(hasattr(window._gaze_studio_ref, "preview"))
        self.assertTrue(window._gaze_studio_ref.preview_timer.isActive())
        self.assertTrue(window._gaze_studio_ref.detection_timer.isActive())
        self.assertAlmostEqual(
            window._gaze_studio_ref.preview_yaw_limit_slider.value(),
            100,
        )
        self.assertAlmostEqual(
            window._gaze_studio_ref.preview_pitch_limit_slider.value(),
            100,
        )
        from apc.core.gaze import MAX_EYE_PITCH_DEG, MAX_EYE_YAW_DEG
        from apc.ui.windows.gaze_studio import pointer_to_gaze_angles

        self.assertEqual(
            pointer_to_gaze_angles(1.0, 1.0),
            (MAX_EYE_YAW_DEG, MAX_EYE_PITCH_DEG),
        )
        window._gaze_studio_ref.close()
        QTest.qWait(50)
        self.assertTrue(hasattr(window, "hand_studio_button"))
        self.assertEqual(
            window.hand_studio_shortcut.key().toString(),
            "H",
        )
        stream_layout = window.stream_bar.layout()
        self.assertEqual(
            stream_layout.indexOf(window.gaze_studio_button),
            stream_layout.indexOf(window.hand_studio_button) + 1,
        )
        hand_frame_sides = []
        controller.hand_frame_ready.connect(
            lambda side, _image, _joints: hand_frame_sides.append(side)
        )
        window._open_hand_studio()
        QTest.qWait(500)
        self.assertIsNotNone(window._hand_studio_ref)
        hand_studio = window._hand_studio_ref
        self.assertTrue(hand_studio.isVisible())
        self.assertEqual(hand_studio.windowTitle(), "APC · 手部精細控制")
        self.assertEqual(
            hand_studio._action_buttons["reset_hand"].text(),
            "重設作用中手部",
        )
        self.assertEqual(hand_studio.left_pane.side, "left")
        self.assertEqual(hand_studio.right_pane.side, "right")
        self.assertEqual(
            len(hand_studio.left_pane.gizmo.profile.specs),
            16,
        )
        self.assertEqual(
            len(hand_studio.right_pane.gizmo.profile.specs),
            16,
        )
        hand_studio.left_pane.gizmo.yaw = 12.0
        hand_studio.right_pane.gizmo.yaw = -7.0
        self.assertEqual(
            hand_studio.left_pane._camera_payload()["focus_hand"],
            "left",
        )
        self.assertEqual(
            hand_studio.right_pane._camera_payload()["focus_hand"],
            "right",
        )
        self.assertNotEqual(
            hand_studio.left_pane._camera_payload()["yaw"],
            hand_studio.right_pane._camera_payload()["yaw"],
        )
        controller.request_hand_frame(
            "left",
            hand_studio.left_pane._camera_payload(),
        )
        controller.request_hand_frame(
            "right",
            hand_studio.right_pane._camera_payload(),
        )
        QTest.qWait(600)
        self.assertIn("left", hand_frame_sides)
        self.assertIn("right", hand_frame_sides)
        hand_studio._set_active_side("right")
        self.assertEqual(hand_studio.active_side, "right")
        hand_studio.resize(1000, 650)
        hand_studio.close()
        QTest.qWait(50)
        self.assertEqual(
            controller.settings.ui.hand_studio_geometry,
            "1000x650",
        )
        category_model = window.library_pane.category_panel.view.model()
        self.assertGreater(category_model.rowCount(), 0)
        self.assertIsNotNone(window.library_pane.category_panel.delegate.palette)
        self.assertIsNotNone(window.library_pane.gallery_panel.delegate.palette)
        first_index = category_model.index(0)
        painted = QImage(190, 226, QImage.Format.Format_ARGB32)
        painted.fill(Qt.GlobalColor.transparent)
        from PyQt6.QtGui import QPainter

        painter = QPainter(painted)
        option = QStyleOptionViewItem()
        option.rect = QRect(0, 0, 190, 226)
        window.library_pane.category_panel.delegate.paint(
            painter,
            option,
            first_index,
        )
        painter.end()
        self.assertNotEqual(painted.pixelColor(95, 113).alpha(), 0)

        window.library_pane._on_category_view_changed("icon_grid")
        self.assertEqual(controller.settings.ui.categories_view_mode, "icon_grid")
        self.assertEqual(controller.settings.ui.gallery_view_mode, "image_top")
        window.library_pane._on_gallery_sort_changed("format", True)
        self.assertEqual(controller.settings.ui.gallery_sort_mode, "format")
        self.assertTrue(controller.settings.ui.gallery_sort_descending)

        def wheel(modifiers, delta=120):
            position = QPointF(20, 20)
            event = QWheelEvent(
                position,
                position,
                QPoint(),
                QPoint(0, delta),
                Qt.MouseButton.NoButton,
                modifiers,
                Qt.ScrollPhase.NoScrollPhase,
                False,
            )
            QApplication.sendEvent(
                window.library_pane.category_panel.view.viewport(),
                event,
            )

        wheel(Qt.KeyboardModifier.NoModifier)
        self.assertEqual(controller.settings.ui.categories_zoom, 1.0)
        wheel(Qt.KeyboardModifier.ControlModifier)
        self.assertGreater(controller.settings.ui.categories_zoom, 1.0)
        self.assertEqual(controller.settings.ui.gallery_zoom, 1.0)
        for _ in range(20):
            wheel(Qt.KeyboardModifier.ControlModifier)
        self.assertLessEqual(controller.settings.ui.categories_zoom, 1.8)
        self.assertAlmostEqual(
            window.library_pane.category_panel.delegate.content_zoom,
            controller.settings.ui.categories_zoom,
        )
        for _ in range(30):
            wheel(Qt.KeyboardModifier.ControlModifier, -120)
        self.assertGreaterEqual(controller.settings.ui.categories_zoom, 0.7)
        category_zoom = controller.settings.ui.categories_zoom
        gallery_event = QWheelEvent(
            QPointF(20, 20),
            QPointF(20, 20),
            QPoint(),
            QPoint(0, 120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.ControlModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(
            window.library_pane.gallery_panel.view.viewport(),
            gallery_event,
        )
        self.assertGreater(controller.settings.ui.gallery_zoom, 1.0)
        self.assertEqual(controller.settings.ui.categories_zoom, category_zoom)

        controller.set_language("zh_TW")
        self.app.processEvents()
        self.assertEqual(window.brand_label.text(), "VRChatAvaterPoseControl")
        self.assertEqual(window.hand_studio_button.text(), "手部控制")
        self.assertEqual(window.gaze_studio_button.text(), "視線控制")
        self.assertEqual(window.pose_label.text(), "未選擇")
        self.assertEqual(window.active_pose_tag.text(), "未選擇")
        self.assertEqual(
            set(window.library_pane.source_buttons),
            {"UnityAnim", "MMDAnim"},
        )
        self.assertEqual(window.library_pane.title_label.text(), "姿勢資料庫")
        self.assertEqual(window.dock.tabText(0), "姿勢微調")

        invalid_recent = str(Path(self._tmp.name) / "missing-pose.anim")
        controller.settings.library.recent_pose_paths = [invalid_recent]
        status_messages = []
        controller.status.connect(status_messages.append)
        controller.load_pose(invalid_recent, autoplay=False)
        self.assertTrue(status_messages)
        window.controller.load_pose(
            str(fixture_pose),
            autoplay=False,
        )
        QTest.qWait(1200)
        self.assertEqual(window.pose_label.text(), "unity_cute_peace")
        self.assertEqual(window.active_pose_tag.text(), "已選擇：unity_cute_peace")
        self.assertTrue(window.play_button.isEnabled())
        self.assertGreaterEqual(len(window.gizmo.projected), 19)
        self.assertIsNone(window.gizmo.selected_joint)
        self.assertNotIn(invalid_recent, controller.settings.library.recent_pose_paths)

        head = window.gizmo._joint_point("head")
        self.assertIsNotNone(head)
        QTest.mouseClick(
            window.gizmo,
            Qt.MouseButton.LeftButton,
            pos=head.toPoint(),
        )
        QTest.qWait(100)
        self.assertEqual(window.gizmo.selected_joint, "head")
        rings = window.gizmo._rings()
        self.assertEqual(set(rings), {"x", "y", "z"})
        center = window.gizmo._joint_point("head")
        self.assertIsNotNone(center)

        hx, hy = rings["y"]["handle_pos"]
        start_offset = controller.engine.get_channel_offset(MAJOR_JOINT_SPEC_BY_KEY["head"].axes[1].channel_id)
        import math

        radius = math.hypot(hx - center.x(), hy - center.y())
        start_angle = math.atan2(hy - center.y(), hx - center.x())
        target_angle = start_angle + math.radians(20.0)
        target = center + QPointF(
            math.cos(target_angle) * radius,
            math.sin(target_angle) * radius,
        )
        QTest.mousePress(window.gizmo, Qt.MouseButton.LeftButton, pos=QPointF(hx, hy).toPoint())
        QTest.mouseMove(window.gizmo, target.toPoint(), delay=10)
        QTest.mouseRelease(window.gizmo, Qt.MouseButton.LeftButton, pos=target.toPoint())
        tuned = controller.engine.get_channel_offset(MAJOR_JOINT_SPEC_BY_KEY["head"].axes[1].channel_id)
        self.assertNotAlmostEqual(tuned, start_offset)
        self.assertLess(abs(tuned - start_offset), 0.6)

        old_yaw = window.gizmo.yaw
        QTest.mousePress(window.gizmo, Qt.MouseButton.RightButton, pos=center.toPoint())
        QTest.mouseMove(window.gizmo, (center + QPointF(35, 12)).toPoint(), delay=10)
        QTest.mouseRelease(window.gizmo, Qt.MouseButton.RightButton, pos=(center + QPointF(35, 12)).toPoint())
        self.assertNotAlmostEqual(window.gizmo.yaw, old_yaw)
        QTest.qWait(900)
        before_pan = window.gizmo._joint_point("head")

        old_pan = (window.gizmo.pan_x, window.gizmo.pan_y)
        QTest.mousePress(window.gizmo, Qt.MouseButton.MiddleButton, pos=center.toPoint())
        QTest.mouseMove(window.gizmo, (center + QPointF(24, 18)).toPoint(), delay=10)
        QTest.mouseRelease(window.gizmo, Qt.MouseButton.MiddleButton, pos=(center + QPointF(24, 18)).toPoint())
        self.assertNotEqual((window.gizmo.pan_x, window.gizmo.pan_y), old_pan)
        QTest.qWait(900)
        after_pan = window.gizmo._joint_point("head")
        self.assertGreater(abs(after_pan.x() - before_pan.x()), 5.0)
        self.assertGreater(abs(after_pan.y() - before_pan.y()), 4.0)

        window._open_hand_studio()
        QTest.qWait(900)
        hand_studio = window._hand_studio_ref
        self.assertGreaterEqual(len(hand_studio.left_pane.gizmo.projected), 49)
        finger = hand_studio.left_pane.gizmo._joint_point(
            "leftIndexProximal"
        )
        self.assertIsNotNone(finger)
        QTest.mouseClick(
            hand_studio.left_pane.gizmo,
            Qt.MouseButton.LeftButton,
            pos=finger.toPoint(),
        )
        QTest.qWait(80)
        self.assertEqual(
            hand_studio.left_pane.gizmo.selected_joint,
            "leftIndexProximal",
        )
        self.assertEqual(hand_studio.active_side, "left")
        self.assertEqual(
            set(hand_studio.left_pane.gizmo._rings()),
            {"x", "y"},
        )
        hand_rings = hand_studio.left_pane.gizmo._rings()
        hand_center = hand_studio.left_pane.gizmo._joint_point(
            "leftIndexProximal"
        )
        hx, hy = hand_rings["x"]["handle_pos"]
        radius = math.hypot(hx - hand_center.x(), hy - hand_center.y())
        start_angle = math.atan2(hy - hand_center.y(), hx - hand_center.x())
        target_angle = start_angle + math.radians(15.0)
        target = hand_center + QPointF(
            math.cos(target_angle) * radius,
            math.sin(target_angle) * radius,
        )
        start_finger = controller.engine.get_channel_offset(54)
        QTest.mousePress(
            hand_studio.left_pane.gizmo,
            Qt.MouseButton.LeftButton,
            pos=QPointF(hx, hy).toPoint(),
        )
        QTest.mouseMove(
            hand_studio.left_pane.gizmo,
            target.toPoint(),
            delay=10,
        )
        QTest.mouseRelease(
            hand_studio.left_pane.gizmo,
            Qt.MouseButton.LeftButton,
            pos=target.toPoint(),
        )
        self.assertNotAlmostEqual(
            controller.engine.get_channel_offset(54),
            start_finger,
        )
        hand_studio.close()
        QTest.qWait(50)

        window._open_pose_studio()
        self.assertIsNotNone(window._pose_studio_ref)
        self.assertTrue(window._pose_studio_ref.isVisible())
        studio = window._pose_studio_ref
        QTest.qWait(700)
        studio._on_stage_camera(
            studio.gizmo.camera_payload(
                max(1, studio.stage.width()),
                max(1, studio.stage.height()),
            )
        )
        QTest.qWait(900)
        self.assertEqual(studio.windowTitle(), "APC · 姿勢工作台")
        self.assertEqual(studio.tabs.tabText(0), "頭部 / 手腕")
        self.assertEqual(studio._action_buttons["reset_joint"].text(), "重設關節")
        self.assertGreaterEqual(len(studio.gizmo.projected), 19)
        self.assertEqual(studio.gizmo.selected_joint, "head")

        turn_sliders = studio._sliders[15]
        self.assertGreaterEqual(len(turn_sliders), 2)
        turn_sliders[0].setValue(20)
        QTest.qWait(50)
        self.assertAlmostEqual(controller.engine.get_channel_offset(15), 0.2)
        self.assertTrue(all(slider.value() == 20 for slider in turn_sliders))
        turn_sliders[0].setValue(0)

        neck_index = studio.joint_combo.findData("neck")
        studio.joint_combo.setCurrentIndex(neck_index)
        QTest.qWait(50)
        self.assertEqual(studio.gizmo.selected_joint, "neck")
        self.assertEqual(window.gizmo.selected_joint, "neck")

        controller.set_language("en_US")
        QTest.qWait(50)
        self.assertEqual(studio.windowTitle(), "APC · Pose Studio")
        self.assertEqual(studio.tabs.tabText(0), "Head / Wrists")
        self.assertEqual(studio._action_buttons["reset_joint"].text(), "Reset Joint")
        controller.set_language("zh_TW")
        QTest.qWait(50)

        studio.close()
        QTest.qWait(50)
        window.resize(1200, 900)
        QTest.qWait(100)
        self.assertFalse(window.library_pane._wide)
        self.assertEqual(window.library_pane.tab_widget.count(), 2)
        window.resize(1400, 900)
        QTest.qWait(100)
        self.assertTrue(window.library_pane._wide)

        window.library_pane.set_library_split_sizes([210, 430])
        QTest.qWait(80)
        window._save_geometry()
        self.assertEqual(controller.settings.ui.library_split_sizes, [210, 430])
        reloaded = ConfigStore(store.path).load()
        self.assertEqual(reloaded.ui.library_split_sizes, [210, 430])
        self.assertEqual(reloaded.ui.categories_view_mode, "icon_grid")
        self.assertEqual(reloaded.ui.gallery_sort_mode, "format")
        self.assertTrue(reloaded.ui.gallery_sort_descending)
        self.assertGreaterEqual(reloaded.ui.categories_zoom, 0.7)
        self.assertGreater(reloaded.ui.gallery_zoom, 1.0)

        controller.shutdown()
        window.close()
        self.app.processEvents()

    def test_stage_geometry_maps_letterboxed_image(self):
        from PyQt6.QtCore import QRectF, QSize
        from PyQt6.QtWidgets import QWidget
        from apc.ui.stage import StageGeometry, StageViewport

        widget = QWidget()
        widget.resize(400, 200)
        geometry = StageGeometry.fitted_image(widget, QSize(200, 400))
        self.assertEqual(geometry.display_rect, QRectF(150, 0, 100, 200))
        center = geometry.to_widget(0.5, 0.5)
        self.assertAlmostEqual(center.x(), 200.0)
        self.assertAlmostEqual(center.y(), 100.0)
        front_depth = StageViewport.depth_from_camera_z(1.0, 0.0, 2.0)
        back_depth = StageViewport.depth_from_camera_z(-1.0, 0.0, 2.0)
        self.assertLess(front_depth, back_depth)

    def test_cached_library_index_is_emitted_before_slow_scan(self):
        import shutil
        import time
        from unittest.mock import patch

        from apc.config import ConfigStore
        from apc.library import LibraryIndexStore, scan_all_source_tabs
        from apc.ui.controller import MainController

        library = Path(self._tmp.name) / "cached-index" / "AvaterPose"
        category = library / "Demo"
        category.mkdir(parents=True)
        shutil.copyfile(
            Path(__file__).resolve().parent / "fixtures" / "inputs" / "unity_cute_peace.anim",
            category / "Cached.anim",
        )
        tabs = scan_all_source_tabs(str(library))
        LibraryIndexStore(str(library)).save(tabs)

        store = ConfigStore(Path(self._tmp.name) / "cached-index-settings.json")
        store.load()
        store.data.library.root = str(library)
        store.save()
        controller = MainController(store)
        ready = []
        states = []
        controller.library_ready.connect(ready.append)
        controller.library_scan_state.connect(
            lambda state, payload: states.append((state, payload))
        )
        scan_calls = []
        try:
            def slow_scan(_root):
                scan_calls.append(_root)
                time.sleep(0.4)
                return tabs

            with patch(
                "apc.ui.controller.scan_all_source_tabs",
                side_effect=slow_scan,
            ):
                started = time.perf_counter()
                controller.scan()
                controller.scan()
                elapsed = time.perf_counter() - started
                self.assertLess(elapsed, 0.5)
                self.assertTrue(ready)
                self.assertEqual(
                    ready[0]["UnityAnim"][0].entries[0].display_name,
                    "Cached",
                )
                self.assertEqual(states[0][0], "scanning")
                deadline = time.monotonic() + 2.5
                while sum(state == "ready" for state, _ in states) < 2 and time.monotonic() < deadline:
                    QTest.qWait(25)
                self.assertEqual(len(scan_calls), 2)
                self.assertEqual(sum(state == "ready" for state, _ in states), 2)
        finally:
            controller.shutdown()

    def test_fast_thumbnail_cache_requires_matching_source_identity(self):
        import io
        import shutil
        import time
        from PIL import Image

        from apc.rendering import GLOBAL_POSE_DB, PoseThumbnailService

        library = Path(self._tmp.name) / "fast-thumb" / "AvaterPose"
        category = library / "Demo"
        category.mkdir(parents=True)
        pose = category / "Pose.anim"
        shutil.copyfile(
            Path(__file__).resolve().parent / "fixtures" / "inputs" / "unity_cute_peace.anim",
            pose,
        )
        vrm = Path(__file__).resolve().parents[1] / "VRM" / "8590256991748008892.vrm"
        source_stat = pose.stat()
        vrm_stat = vrm.stat()
        service = PoseThumbnailService()
        service.renderer.vrm_path = str(vrm)
        image = Image.new("RGBA", (180, 136), (30, 40, 50, 255))
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        cache_key = "pose_v29_fast_path_test.png"
        GLOBAL_POSE_DB.put_pose_thumbnail_blob(
            cache_key,
            str(pose),
            "vrm",
            180,
            136,
            True,
            buffer.getvalue(),
            pose_root=str(library),
            source_mtime_ns=source_stat.st_mtime_ns,
            source_size=source_stat.st_size,
            vrm_mtime_ns=vrm_stat.st_mtime_ns,
            vrm_size=vrm_stat.st_size,
        )
        original_signature = service._stable_file_signature
        service._stable_file_signature = lambda _path: (_ for _ in ()).throw(
            AssertionError("fast cache must not hash pose contents")
        )
        try:
            fast = service.get_cached_pose_qpixmap_fast(
                str(pose),
                is_dark=True,
                pose_root=str(library),
                width=180,
                height=136,
            )
            self.assertIsNotNone(fast)
            self.assertIsNone(
                service.get_cached_pose_qpixmap_fast(
                    str(pose),
                    is_dark=False,
                    pose_root=str(library),
                    width=180,
                    height=136,
                )
            )
            service.clear_memory_cache()
            future = time.time_ns() + 1_000_000_000
            os.utime(pose, ns=(future, future))
            self.assertIsNone(
                service.get_cached_pose_qpixmap_fast(
                    str(pose),
                    is_dark=True,
                    pose_root=str(library),
                    width=180,
                    height=136,
                )
            )
        finally:
            service._stable_file_signature = original_signature
            service.clear_memory_cache()

    def test_gallery_preserves_original_numeric_filename(self):
        from apc.i18n import Translator
        from apc.library.models import CategoryInfo, PoseFileEntry
        from apc.ui.library_pane import PoseLibraryPane

        pane = PoseLibraryPane(Translator(language="zh_TW"))
        entries = [
            PoseFileEntry("1", "/tmp/category/1.anim", "Category"),
            PoseFileEntry("2", "/tmp/category/2.vmd", "Category"),
        ]
        category = CategoryInfo("Category", "/tmp/category", entries)
        pane.tabs = {"UnityAnim": [category]}
        pane.active_tab = "UnityAnim"
        pane._selected_category = category
        pane._apply_filter("")
        model = pane.gallery_panel.model
        self.assertEqual(
            model.data(model.index(0), Qt.ItemDataRole.UserRole).title,
            "1",
        )
        pane.deleteLater()

    def test_pose_load_auto_sends_when_stream_is_enabled(self):
        import shutil

        from apc.config import ConfigStore
        from apc.core.osc import ApcOSCClient
        from apc.ui.controller import MainController

        class RecordingTransport:
            def __init__(self):
                self.packets = []
                self.sock = None

            def send_packet(self, packet, target=None):
                self.packets.append(packet)

        transport = RecordingTransport()
        controller = MainController(
            ConfigStore(Path(self._tmp.name) / "osc-settings.json"),
            osc_client=ApcOSCClient(transport=transport),
        )
        numeric_pose = Path(self._tmp.name) / "1.anim"
        shutil.copyfile(
            Path(__file__).resolve().parent
            / "fixtures"
            / "inputs"
            / "unity_cute_peace.anim",
            numeric_pose,
        )
        try:
            self.assertIsNone(controller.engine.anim)
            controller.set_stream_enabled(True)
            QTest.qWait(100)
            self.assertTrue(transport.packets)
            transport.packets.clear()
            controller.load_pose(str(numeric_pose), autoplay=False)
            QTest.qWait(100)
            self.assertTrue(transport.packets)
            self.assertEqual(controller.current_pose_name, "1")
        finally:
            controller.shutdown()

    def test_library_thumbnail_task_generates_missing_preview(self):
        import shutil

        from PyQt6.QtWidgets import QApplication
        from apc.ui.library_pane import (
            _ThumbnailBridge,
            _ThumbnailTask,
        )

        library = Path(self._tmp.name) / "thumbnail-library"
        category = library / "UnityAnim" / "Generated"
        category.mkdir(parents=True)
        pose_path = category / "Generated.anim"
        shutil.copyfile(
            Path(__file__).resolve().parent / "fixtures" / "inputs" / "unity_cute_peace.anim",
            pose_path,
        )
        previous = os.environ.pop("APC_DISABLE_POSE_THUMB_GENERATION", None)
        results = []
        try:
            bridge = _ThumbnailBridge()
            bridge.loaded.connect(
                lambda _generation, path, is_dark, payload: results.append(
                    (path, is_dark, payload)
                )
            )
            _ThumbnailTask(
                bridge,
                0,
                str(pose_path),
                True,
                str(library),
            ).run()
            self.assertTrue(results)
            self.assertIsNotNone(results[0][2])
        finally:
            if previous is not None:
                os.environ["APC_DISABLE_POSE_THUMB_GENERATION"] = previous

    def test_library_renders_real_cover_image(self):
        import shutil

        from apc.config import ConfigStore
        from apc.ui.controller import MainController
        from apc.ui.main_window import MainWindow

        library = Path(self._tmp.name) / "covered-library" / "AvaterPose"
        category = library / "UnityAnim" / "Covered"
        category.mkdir(parents=True)
        shutil.copyfile(
            Path(__file__).resolve().parent / "fixtures" / "inputs" / "unity_cute_peace.anim",
            category / "Peace.anim",
        )
        cover = QImage(96, 96, QImage.Format.Format_RGB32)
        cover.fill(QColor("#33aa88"))
        self.assertTrue(cover.save(str(category / "cover.jpg"), "JPEG"))

        settings_path = Path(self._tmp.name) / "covered-settings.json"
        store = ConfigStore(settings_path)
        store.load()
        store.data.library.root = str(library)
        store.save()

        controller = MainController(store)
        window = MainWindow(controller)
        window.show()
        QTest.qWait(700)
        category_model = window.library_pane.category_panel.view.model()
        self.assertGreater(category_model.rowCount(), 0)
        first_row = category_model.data(
            category_model.index(0),
            Qt.ItemDataRole.UserRole,
        )
        cover = window.library_pane._provider.category_icon(
            first_row,
            window.library_pane.category_panel.view.iconSize(),
            window.library_pane.palette,
        )
        self.assertFalse(cover.isNull())
        controller.shutdown()
        window.close()
        self.app.processEvents()


if __name__ == "__main__":
    unittest.main()

