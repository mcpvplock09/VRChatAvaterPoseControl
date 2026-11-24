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
        cls._tmp = tempfile.TemporaryDirectory()
        cls.app = QApplication.instance() or QApplication([])

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_window_builds_loads_static_pose_and_unity_handles(self):
        from minito_oscpose.config import ConfigStore
        from minito_oscpose.ui.controller import MainController
        from minito_oscpose.ui.main_window import MainWindow
        from minito_oscpose.ui.joints import MAJOR_JOINT_SPEC_BY_KEY

        store = ConfigStore(Path(self._tmp.name) / "settings.json")
        controller = MainController(store)
        window = MainWindow(controller)
        window.show()
        QTest.qWait(500)
        self.assertTrue(hasattr(window, "stream_bar"))
        self.assertTrue(hasattr(window, "stage_toolbar"))
        self.assertTrue(hasattr(window, "playback_bar"))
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
        self.assertEqual(window.library_pane.title_label.text(), "姿勢資料庫")
        self.assertEqual(window.dock.tabText(0), "姿勢微調")

        invalid_recent = str(Path(self._tmp.name) / "missing-pose.anim")
        controller.settings.library.recent_pose_paths = [invalid_recent]
        status_messages = []
        controller.status.connect(status_messages.append)
        controller.load_pose(invalid_recent, autoplay=False)
        self.assertTrue(status_messages)
        fixture_pose = Path(__file__).resolve().parent / "fixtures" / "inputs" / "unity_cute_peace.anim"
        window.controller.load_pose(
            str(fixture_pose),
            autoplay=False,
        )
        QTest.qWait(1200)
        self.assertEqual(window.pose_label.text(), "Cute_Peace_Pose")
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
        self.assertEqual(studio.windowTitle(), "Minito_OSCPOSE // 姿勢工作台")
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
        self.assertEqual(studio.windowTitle(), "Minito_OSCPOSE // Pose Studio")
        self.assertEqual(studio.tabs.tabText(0), "Head / Wrists")
        self.assertEqual(studio._action_buttons["reset_joint"].text(), "Reset Joint")
        controller.set_language("zh_TW")
        QTest.qWait(50)

        studio.close()
        QTest.qWait(50)
        window._open_face_studio()
        self.assertIsNotNone(window._face_studio_ref)
        self.assertTrue(window._face_studio_ref.isVisible())
        self.assertEqual(
            window._face_studio_ref.windowTitle(),
            "Minito_OSCPOSE // 臉部工作台",
        )
        self.assertEqual(window._face_studio_ref.coming_label.text(), "即將推出")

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
        from minito_oscpose.ui.stage import StageGeometry, StageViewport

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

    def test_library_renders_real_cover_image(self):
        import shutil

        from minito_oscpose.config import ConfigStore
        from minito_oscpose.ui.controller import MainController
        from minito_oscpose.ui.main_window import MainWindow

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

