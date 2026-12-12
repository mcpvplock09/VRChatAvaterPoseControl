"""Stage-first main window."""

from __future__ import annotations

import os
import re
from typing import Optional

from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtGui import (
    QAction,
    QCloseEvent,
    QGuiApplication,
    QIcon,
    QKeySequence,
    QShortcut,
)
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QSlider,
    QSplitter,
    QStatusBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from apc.ui.controller import MainController
from apc.ui.docks import WorkbenchDock
from apc.ui.gizmo_overlay import StageSurface
from apc.ui.library_pane import PoseLibraryPane
from apc.ui.stage import StageSoftwareViewport
from apc.ui.theme import build_stylesheet, resolve_palette
from apc.ui.windows.gaze_studio import GazeStudioWindow
from apc.ui.windows.hand_studio import HandStudioWindow
from apc.ui.windows.pose_studio import PoseStudioWindow
from apc.paths import get_resource_path


class MainWindow(QMainWindow):
    def __init__(self, controller: MainController) -> None:
        super().__init__()
        self.controller = controller
        self.palette = resolve_palette(controller.settings.ui.theme)
        self.resize(1380, 910)
        self.setMinimumSize(1024, 720)
        logo_path = get_resource_path("apc_logo.png")
        if logo_path.is_file():
            self.setWindowIcon(QIcon(str(logo_path)))
        try:
            geometry = controller.settings.ui.window_geometry
            match = re.fullmatch(r"(\d+)x(\d+)([+-]\d+)([+-]\d+)", geometry or "")
            if match:
                width, height, x, y = [int(part) for part in match.groups()]
                candidate = self.geometry().__class__(x, y, width, height)
                if any(screen.availableGeometry().intersects(candidate) for screen in QGuiApplication.screens()):
                    self.setGeometry(candidate)
        except Exception:
            pass
        controller.settings.ui.migrate_workspace_layout(max(1024, self.width() - 20))
        self.setStyleSheet(build_stylesheet(self.palette))

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(8, 8, 8, 4)
        root.setSpacing(6)

        header = QFrame()
        header.setObjectName("Panel")
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(12, 7, 12, 7)
        header_row.setSpacing(8)
        self.brand_label = QLabel("VRChatAvaterPoseControl")
        self.brand_label.setObjectName("BrandChip")
        self.pose_label = QLabel()
        self.pose_label.setObjectName("ActivePoseChip")
        header_row.addWidget(self.brand_label)
        header_row.addWidget(self.pose_label, 1)
        self.language_button = QToolButton()
        self.language_button.setObjectName("CompactButton")
        self.language_button.clicked.connect(self._toggle_language)
        self.theme_button = QToolButton()
        self.theme_button.setObjectName("CompactButton")
        self.theme_button.clicked.connect(self._toggle_theme)
        self.osc_label = QLabel()
        self.osc_label.setObjectName("HeaderChip")
        header_row.addWidget(self.language_button)
        header_row.addWidget(self.theme_button)
        header_row.addWidget(self.osc_label)
        root.addWidget(header)

        self.stream_bar = QFrame()
        self.stream_bar.setObjectName("Panel")
        self._build_stream_bar()
        root.addWidget(self.stream_bar)

        horizontal = QSplitter(Qt.Orientation.Horizontal)
        horizontal.setObjectName("MainWorkspaceSplitter")
        horizontal.setChildrenCollapsible(False)
        self._main_splitter = horizontal
        self._vertical_splitter = None
        self.library_pane = PoseLibraryPane(
            controller.translator,
            controller.settings,
            self.palette,
        )
        self.library_pane.setMinimumWidth(340)
        horizontal.addWidget(self.library_pane)

        self.stage_holder = QFrame()
        self.stage_holder.setObjectName("Card")
        self.stage_holder.setMinimumWidth(440)
        stage_layout = QVBoxLayout(self.stage_holder)
        stage_layout.setContentsMargins(0, 0, 0, 0)
        stage_layout.setSpacing(0)
        self.stage_toolbar = QFrame()
        self.stage_toolbar.setObjectName("StageToolbar")
        self._build_stage_toolbar()
        stage_layout.addWidget(self.stage_toolbar)
        saved_vrm_path = str(controller.settings.render.vrm_path or "").strip()
        if saved_vrm_path and os.path.isfile(saved_vrm_path):
            try:
                from apc.rendering import GLOBAL_POSE_THUMB_SERVICE

                GLOBAL_POSE_THUMB_SERVICE.renderer.reload_vrm_model(saved_vrm_path)
            except Exception:
                pass
        self.stage_surface = StageSurface(
            controller.engine,
            self._on_camera,
            on_fit=self._fit_stage,
            on_play_pause=self._toggle_play_pause,
            sensitivity=controller.settings.stage.tuning_sensitivity,
        )
        self.stage = self.stage_surface.viewport
        self.gizmo = self.stage_surface.gizmo
        self.gizmo.set_gizmo_enabled(controller.settings.stage.gizmo)
        self.stage.include_joints = controller.settings.stage.gizmo
        self.gizmo.gizmo_visibility_changed.connect(self._on_gizmo_visibility_changed)
        self.stage_backend = "opengl"
        self._stage_dirty = True
        stage_layout.addWidget(self.stage_surface, 1)
        horizontal.addWidget(self.stage_holder)
        horizontal.setStretchFactor(0, 0)
        horizontal.setStretchFactor(1, 1)
        horizontal.setSizes(controller.settings.ui.main_split_sizes)
        root.addWidget(horizontal, 1)

        self.workbench_bar = QFrame()
        self.workbench_bar.setObjectName("WorkbenchBar")
        workbench_bar_layout = QHBoxLayout(self.workbench_bar)
        workbench_bar_layout.setContentsMargins(8, 3, 8, 3)
        workbench_bar_layout.setSpacing(8)
        self.workbench_toggle_button = QPushButton()
        self.workbench_toggle_button.setObjectName("WorkbenchToggle")
        self.workbench_toggle_button.clicked.connect(self._toggle_workbench)
        workbench_bar_layout.addWidget(self.workbench_toggle_button)
        workbench_bar_layout.addStretch(1)
        root.addWidget(self.workbench_bar)

        self.playback_bar = QFrame()
        self.playback_bar.setObjectName("Panel")
        self._build_playback_bar()
        root.addWidget(self.playback_bar)

        self.workbench_drawer = QFrame(central)
        self.workbench_drawer.setObjectName("WorkbenchDrawer")
        self.workbench_drawer.setMinimumHeight(240)
        drawer_layout = QVBoxLayout(self.workbench_drawer)
        drawer_layout.setContentsMargins(10, 8, 10, 10)
        drawer_layout.setSpacing(7)
        drawer_header = QHBoxLayout()
        drawer_header.setSpacing(8)
        self.workbench_title = QLabel()
        self.workbench_title.setObjectName("SectionTitle")
        self.workbench_close_button = QPushButton()
        self.workbench_close_button.setObjectName("CompactButton")
        self.workbench_close_button.clicked.connect(self._close_workbench)
        drawer_header.addWidget(self.workbench_title)
        drawer_header.addStretch(1)
        drawer_header.addWidget(self.workbench_close_button)
        drawer_layout.addLayout(drawer_header)
        self.dock = WorkbenchDock(
            controller.translator,
            controller.settings,
            self.workbench_drawer,
        )
        self.dock.setMinimumHeight(205)
        drawer_layout.addWidget(self.dock, 1)
        shadow = QGraphicsDropShadowEffect(self.workbench_drawer)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, -5)
        shadow.setColor(Qt.GlobalColor.black)
        self.workbench_drawer.setGraphicsEffect(shadow)
        self.workbench_drawer.hide()

        status = QStatusBar()
        self.setStatusBar(status)
        self.status_state_label = QLabel()
        self.status_state_label.setObjectName("HeaderChip")
        self.status_pose_label = QLabel()
        self.status_pose_label.setObjectName("Secondary")
        status.addWidget(self.status_state_label)
        status.addWidget(self.status_pose_label, 1)
        self._wire()
        self.retranslate_ui()
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(80)
        self._resize_timer.timeout.connect(self._render_after_resize)
        self._geometry_save_timer = QTimer(self)
        self._geometry_save_timer.setSingleShot(True)
        self._geometry_save_timer.setInterval(500)
        self._geometry_save_timer.timeout.connect(self._save_geometry)
        self._main_splitter.splitterMoved.connect(lambda *_args: self._geometry_save_timer.start())
        self.library_pane.splitter_changed.connect(self._geometry_save_timer.start)
        self.stage_surface.resized.connect(self._on_stage_resized)
        self.gizmo.selection_changed.connect(self._on_gizmo_selection_changed)
        self._pose_studio_ref: Optional[PoseStudioWindow] = None
        self._hand_studio_ref: Optional[HandStudioWindow] = None
        self._gaze_studio_ref: Optional[GazeStudioWindow] = None
        QShortcut(QKeySequence("P"), self, self._open_pose_studio)
        self.hand_studio_shortcut = QShortcut(
            QKeySequence("H"),
            self,
            self._open_hand_studio,
        )
        QShortcut(QKeySequence("E"), self, self._open_gaze_studio)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self._close_workbench)

        self.frame_timer = QTimer(self)
        self.frame_timer.setInterval(22)
        self.frame_timer.timeout.connect(self._tick)
        self.frame_timer.start()

        QTimer.singleShot(250, self._verify_stage_context)
        QTimer.singleShot(0, self._update_library_layout)
        QTimer.singleShot(0, self._position_workbench_drawer)
        self.controller.scan()

    def _build_stream_bar(self) -> None:
        layout = QHBoxLayout(self.stream_bar)
        layout.setContentsMargins(12, 5, 12, 5)
        layout.setSpacing(8)
        self.active_pose_tag = QLabel()
        self.active_pose_tag.setObjectName("ActivePoseChip")
        layout.addWidget(self.active_pose_tag)
        layout.addStretch(1)
        self.enable_stream_button = QPushButton()
        self.enable_stream_button.setObjectName("Primary")
        self.enable_stream_button.setCheckable(True)
        self.enable_stream_button.toggled.connect(self.controller.set_stream_enabled)
        self.freeze_button = QPushButton()
        self.freeze_button.setCheckable(True)
        self.freeze_button.toggled.connect(self.controller.set_freeze)
        self.mirror_stream_button = QPushButton()
        self.mirror_stream_button.setProperty("role", "accent")
        self.mirror_stream_button.setCheckable(True)
        self.mirror_stream_button.toggled.connect(self.controller.set_mirror)
        self.resend_button = QPushButton()
        self.resend_button.clicked.connect(self.controller.force_resend)
        self.hand_studio_button = QPushButton()
        self.hand_studio_button.clicked.connect(self._open_hand_studio)
        self.gaze_studio_button = QPushButton()
        self.gaze_studio_button.clicked.connect(self._open_gaze_studio)
        self.pose_studio_button = QPushButton()
        self.pose_studio_button.clicked.connect(self._open_pose_studio)
        for widget in (
            self.enable_stream_button,
            self.freeze_button,
            self.mirror_stream_button,
            self.resend_button,
            self.hand_studio_button,
            self.gaze_studio_button,
            self.pose_studio_button,
        ):
            layout.addWidget(widget)

    def _build_stage_toolbar(self) -> None:
        layout = QHBoxLayout(self.stage_toolbar)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(6)
        self.live_3d_button = QPushButton()
        self.live_3d_button.setCheckable(True)
        self.live_3d_button.setChecked(self.controller.settings.stage.live_3d)
        self.live_3d_button.toggled.connect(self.controller.set_live_3d)
        self.gizmo_button = QPushButton()
        self.gizmo_button.setCheckable(True)
        self.gizmo_button.setChecked(self.controller.settings.stage.gizmo)
        self.gizmo_button.toggled.connect(self._on_gizmo_toolbar_toggled)
        self.stage_options_button = QToolButton()
        self.stage_options_button.setObjectName("CompactButton")
        self.stage_options_button.setText("⋯")
        self.stage_options_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.stage_options_menu = QMenu(self.stage_options_button)
        self.overflow_gpu_action = QAction("GPU", self)
        self.overflow_gpu_action.setCheckable(True)
        self.stage_options_menu.addAction(self.overflow_gpu_action)
        self.overflow_mirror_action = QAction("Mirror Cam", self)
        self.overflow_mirror_action.setCheckable(True)
        self.stage_options_menu.addAction(self.overflow_mirror_action)
        resolution_menu = self.stage_options_menu.addMenu("Resolution")
        self.resolution_menu = resolution_menu
        self.resolution_actions = {}
        for code, label in (
            ("auto", "Auto"),
            ("fast", "Fast"),
            ("balanced", "Balanced"),
            ("native", "Native"),
            ("ultra_crisp", "Ultra"),
        ):
            action = QAction(label, self)
            action.setCheckable(True)
            action.triggered.connect(
                lambda _checked=False, value=code: self._set_resolution_preset(value)
            )
            resolution_menu.addAction(action)
            self.resolution_actions[code] = action
        self.stage_options_menu.addSeparator()
        self.overflow_fit_action = self.stage_options_menu.addAction("Fit", self._fit_stage)
        self.overflow_reset_action = self.stage_options_menu.addAction(
            "Reset",
            lambda: self.gizmo.reset_view(),
        )
        self.overflow_vrm_action = self.stage_options_menu.addAction("VRM", self._choose_vrm)
        self.stage_options_button.setMenu(self.stage_options_menu)
        self.gpu_button = QPushButton()
        self.gpu_button.setCheckable(True)
        self.gpu_button.setChecked(self.controller.settings.render.gpu_acceleration)
        self.gpu_button.toggled.connect(self.controller.set_gpu_acceleration)
        self.gpu_button.toggled.connect(self.overflow_gpu_action.setChecked)
        self.overflow_gpu_action.toggled.connect(self.gpu_button.setChecked)
        self.mirror_camera_button = QPushButton()
        self.mirror_camera_button.setCheckable(True)
        self.mirror_camera_button.setChecked(self.controller.settings.stage.mirror_camera)
        self.mirror_camera_button.toggled.connect(self.controller.set_mirror_camera)
        self.mirror_camera_button.toggled.connect(self.overflow_mirror_action.setChecked)
        self.overflow_mirror_action.toggled.connect(self.mirror_camera_button.setChecked)
        self.resolution_combo = QComboBox()
        for code, label in (
            ("auto", "Auto"),
            ("fast", "Fast"),
            ("balanced", "Balanced"),
            ("native", "Native"),
            ("ultra_crisp", "Ultra"),
        ):
            self.resolution_combo.addItem(label, code)
        index = self.resolution_combo.findData(self.controller.settings.stage.resolution)
        self.resolution_combo.setCurrentIndex(index if index >= 0 else 0)
        self.resolution_combo.currentIndexChanged.connect(
            lambda: self._apply_resolution_from_combo()
        )
        self.fit_button = QPushButton()
        self.fit_button.clicked.connect(self._fit_stage)
        self.reset_view_button = QPushButton()
        self.reset_view_button.clicked.connect(lambda: self.gizmo.reset_view())
        self.vrm_button = QPushButton()
        self.vrm_button.clicked.connect(self._choose_vrm)
        for widget in (
            self.live_3d_button,
            self.gizmo_button,
            self.stage_options_button,
            self.gpu_button,
            self.mirror_camera_button,
            self.resolution_combo,
            self.fit_button,
            self.reset_view_button,
            self.vrm_button,
        ):
            layout.addWidget(widget)
        self.stage_options_button.hide()
        self.overflow_gpu_action.setChecked(self.gpu_button.isChecked())
        self.overflow_mirror_action.setChecked(self.mirror_camera_button.isChecked())
        self._sync_resolution_actions()
        layout.addStretch(1)
        self.stage_hint_label = QLabel()
        self.stage_hint_label.setObjectName("Secondary")
        layout.addWidget(self.stage_hint_label)

    def _build_playback_bar(self) -> None:
        layout = QHBoxLayout(self.playback_bar)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(8)
        self.play_button = QPushButton()
        self.play_button.setObjectName("Primary")
        self.play_button.clicked.connect(self.controller.play)
        self.pause_button = QPushButton()
        self.pause_button.clicked.connect(self.controller.pause)
        self.stop_button = QPushButton()
        self.stop_button.clicked.connect(self.controller.stop)
        self.timeline_slider = QSlider(Qt.Orientation.Horizontal)
        self.timeline_slider.setRange(0, 1000)
        self.timeline_slider.valueChanged.connect(self._on_timeline_changed)
        self.time_label = QLabel("0.00s / 0.00s")
        self.time_label.setObjectName("SubtleBadge")
        self.loop_check = QCheckBox()
        self.loop_check.setChecked(self.controller.engine.loop)
        self.loop_check.toggled.connect(self._on_loop_changed)
        self.height_slider = QSlider(Qt.Orientation.Horizontal)
        self.height_slider.setRange(0, 100)
        self.height_slider.setValue(50)
        self.height_slider.valueChanged.connect(
            lambda value: self.controller.set_menu_height(value / 100.0)
        )
        self.height_label = QLabel("50%")
        self.height_label.setObjectName("SubtleBadge")
        self.root_labels = {}
        for channel, label in (
            (90, "P"),
            (91, "R"),
            (92, "Y"),
            (93, "H"),
        ):
            value_label = QLabel(f"{label} 0")
            self.root_labels[channel] = value_label
            layout.addWidget(value_label)
        for widget in (
            self.play_button,
            self.pause_button,
            self.stop_button,
            self.timeline_slider,
            self.time_label,
            self.loop_check,
            self.height_slider,
            self.height_label,
        ):
            layout.addWidget(widget)
        layout.setStretchFactor(self.timeline_slider, 3)
        layout.setStretchFactor(self.height_slider, 1)

    def _position_workbench_drawer(self) -> None:
        if not hasattr(self, "workbench_drawer"):
            return
        central = self.centralWidget()
        if central is None:
            return
        target_height = min(
            520,
            max(240, int(self.controller.settings.ui.dock_height or 300)),
        )
        playback_top = self.playback_bar.geometry().top()
        if playback_top <= 0:
            playback_top = central.height()
        target_y = max(8, playback_top - target_height - 8)
        self.workbench_drawer.setGeometry(
            8,
            target_y,
            max(320, central.width() - 16),
            max(240, playback_top - target_y - 8),
        )

    def _toggle_workbench(self) -> None:
        if self.workbench_drawer.isVisible():
            self._close_workbench()
        else:
            self._position_workbench_drawer()
            self.workbench_drawer.show()
            self.workbench_drawer.raise_()
            self.workbench_toggle_button.setFocus(Qt.FocusReason.ShortcutFocusReason)
            self._update_workbench_text()

    def _close_workbench(self) -> None:
        if hasattr(self, "workbench_drawer"):
            self.workbench_drawer.hide()
            self._update_workbench_text()

    def _update_workbench_text(self) -> None:
        if not hasattr(self, "workbench_toggle_button"):
            return
        open_text = self.controller.tr(
            "v4.workbench.open",
            "Workbench ▲",
        )
        close_text = self.controller.tr(
            "v4.workbench.close",
            "Workbench ▼",
        )
        self.workbench_toggle_button.setText(
            close_text if self.workbench_drawer.isVisible() else open_text
        )
        self.workbench_toggle_button.setToolTip(
            self.controller.tr(
                "v4.workbench.toggle_tip",
                "Open or collapse the tuning, library and settings panel",
            )
        )

    def _update_pose_readouts(self) -> None:
        has_pose = bool(
            self.controller.current_pose_path
            and self.controller.current_pose_name
        )
        no_pose_text = self.controller.tr("v4.header.no_pose", "Not selected")
        display_name = (
            self.controller.current_pose_name if has_pose else no_pose_text
        )
        self.pose_label.setText(display_name)
        self.active_pose_tag.setText(
            self.controller.tr(
                "v4.stream.selected_pose",
                "Selected: {name}",
                name=self.controller.current_pose_name,
            )
            if has_pose
            else no_pose_text
        )
        if hasattr(self, "status_pose_label"):
            self.status_pose_label.setText(
                self.controller.tr(
                    "v4.status.active_pose",
                    "Active: {name}",
                    name=self.controller.current_pose_name,
                )
                if has_pose
                else self.controller.tr(
                    "v4.status.no_pose",
                    "Active pose: Not selected",
                )
            )
        self._update_playback_controls()

    def _update_playback_controls(self) -> None:
        has_animation = self.controller.engine.anim is not None
        for widget in (
            self.play_button,
            self.pause_button,
            self.stop_button,
            self.timeline_slider,
            self.loop_check,
        ):
            widget.setEnabled(has_animation)
        if not has_animation:
            self.timeline_slider.blockSignals(True)
            self.timeline_slider.setValue(0)
            self.timeline_slider.blockSignals(False)
            self.time_label.setText("0.00s / 0.00s")

    def _on_timeline_changed(self, value: int) -> None:
        if self.controller.engine.anim:
            duration = max(0.0167, self.controller.engine.anim.duration)
            self.controller.engine.current_time = duration * value / 1000.0
            self.controller.engine.evaluate_frame(self.controller.engine.current_time)
            self._stage_dirty = True

    def _on_gizmo_toolbar_toggled(self, enabled: bool) -> None:
        self.controller.settings.stage.gizmo = bool(enabled)
        self.controller.config_store.save()
        self.gizmo.set_gizmo_enabled(enabled)
        self.stage.include_joints = enabled

    def _choose_vrm(self) -> None:
        from PyQt6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select VRM model",
            "",
            "VRM / GLB (*.vrm *.glb)",
        )
        if not path:
            return
        try:
            from apc.rendering import GLOBAL_POSE_THUMB_SERVICE

            GLOBAL_POSE_THUMB_SERVICE.renderer.reload_vrm_model(path)
            self.controller.settings.render.vrm_path = path
            self.controller.config_store.save()
            self._stage_dirty = True
        except Exception as exc:
            self.statusBar().showMessage(str(exc), 5000)

    def _wire(self) -> None:
        controller = self.controller
        controller.frame_ready.connect(self._on_frame)
        controller.library_ready.connect(self.library_pane.set_tabs)
        controller.library_scan_state.connect(self._on_library_scan_state)
        controller.pose_changed.connect(self._on_pose_changed)
        controller.status.connect(lambda text: self.statusBar().showMessage(text))
        controller.language_changed.connect(self._on_language_changed)
        self.library_pane.tab_changed.connect(controller.set_source_tab)
        self.library_pane.refresh_requested.connect(controller.scan)
        self.library_pane.category_selected.connect(controller.record_category_used)
        self.library_pane.cover_changed.connect(lambda _folder: controller.scan())
        self.library_pane.status_message.connect(lambda text: self.statusBar().showMessage(text, 4000))
        self.library_pane.natural_rest_changed.connect(controller.set_natural_rest)
        self.library_pane.pose_selected.connect(
            lambda path: controller.load_pose(path, autoplay=True)
        )
        self.dock.play_requested.connect(controller.play)
        self.dock.pause_requested.connect(controller.pause)
        self.dock.stop_requested.connect(controller.stop)
        self.dock.loop_changed.connect(self._on_loop_changed)
        self.dock.speed_changed.connect(self._on_speed_changed)
        self.dock.stream_toggled.connect(controller.set_stream_enabled)
        self.dock.mirror_toggled.connect(controller.set_mirror)
        self.dock.target_changed.connect(controller.set_target)
        self.dock.offset_changed.connect(controller.set_offset)
        self.dock.offsets_reset.connect(controller.reset_offsets)
        self.dock.cache_cleared.connect(controller.scan)
        self.dock.settings_changed.connect(self._apply_settings)
        self.dock.root_edit.setText(controller.library_root)

    def _open_pose_studio(self) -> None:
        if self._pose_studio_ref is not None:
            self._pose_studio_ref.show()
            self._pose_studio_ref.raise_()
            self._pose_studio_ref.sync_from_engine()
            return
        self._pose_studio_ref = PoseStudioWindow(
            self.controller,
            geometry=self.controller.settings.ui.pose_studio_geometry,
            parent=self,
        )
        self._pose_studio_ref.selection_changed.connect(
            lambda joint: self.gizmo.set_selected_joint(joint)
        )
        self._pose_studio_ref.geometry_saved.connect(
            lambda geometry: self._save_tool_geometry("pose_studio_geometry", geometry)
        )
        self._pose_studio_ref.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._pose_studio_ref.destroyed.connect(self._on_pose_studio_destroyed)
        if self.gizmo.selected_joint:
            self._pose_studio_ref.set_selected_joint(self.gizmo.selected_joint)
        self._pose_studio_ref.show()

    def _open_hand_studio(self) -> None:
        if self._hand_studio_ref is not None:
            self._hand_studio_ref.show()
            self._hand_studio_ref.raise_()
            self._hand_studio_ref.activateWindow()
            return
        self._hand_studio_ref = HandStudioWindow(
            self.controller,
            geometry=self.controller.settings.ui.hand_studio_geometry,
            parent=self,
        )
        self._hand_studio_ref.geometry_saved.connect(
            lambda geometry: self._save_tool_geometry(
                "hand_studio_geometry",
                geometry,
            )
        )
        self._hand_studio_ref.setAttribute(
            Qt.WidgetAttribute.WA_DeleteOnClose,
            True,
        )
        self._hand_studio_ref.destroyed.connect(
            self._on_hand_studio_destroyed
        )
        self._hand_studio_ref.show()

    def _on_library_scan_state(self, state: str, payload: object) -> None:
        scanning = state == "scanning"
        self.library_pane.set_scanning(scanning)
        if scanning:
            self.statusBar().showMessage(
                self.controller.tr(
                    "v4.status.library_scanning",
                    "Updating pose library in the background…",
                )
            )
            return
        if state == "ready":
            changed = isinstance(payload, dict) and bool(payload.get("changed"))
            self.statusBar().showMessage(
                self.controller.tr(
                    "v4.status.library_updated"
                    if changed
                    else "v4.status.library_unchanged",
                    "Pose library updated"
                    if changed
                    else "Pose library is up to date",
                ),
                2500,
            )

    def _open_gaze_studio(self) -> None:
        if self._gaze_studio_ref is not None:
            self._gaze_studio_ref.show()
            self._gaze_studio_ref.raise_()
            return
        self._gaze_studio_ref = GazeStudioWindow(
            self.controller,
            geometry=self.controller.settings.ui.gaze_geometry,
            parent=self,
        )
        self._gaze_studio_ref.geometry_saved.connect(
            lambda geometry: self._save_tool_geometry("gaze_geometry", geometry)
        )
        self._gaze_studio_ref.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._gaze_studio_ref.destroyed.connect(self._on_gaze_studio_destroyed)
        self._gaze_studio_ref.show()

    def _on_pose_studio_destroyed(self) -> None:
        self._pose_studio_ref = None

    def _on_hand_studio_destroyed(self) -> None:
        self._hand_studio_ref = None

    def _on_gaze_studio_destroyed(self) -> None:
        self._gaze_studio_ref = None

    def _on_gizmo_selection_changed(self, joint: str) -> None:
        if self._pose_studio_ref is not None and joint:
            self._pose_studio_ref.set_selected_joint(joint)

    def _save_tool_geometry(self, key: str, geometry: str) -> None:
        setattr(self.controller.settings.ui, key, geometry)
        self.controller.config_store.save()

    def _on_language_changed(self, _language: str) -> None:
        self.palette = resolve_palette(self.controller.settings.ui.theme)
        self.setStyleSheet(build_stylesheet(self.palette))
        self.library_pane.set_palette(self.palette)
        self.retranslate_ui()
        if self._pose_studio_ref is not None:
            self._pose_studio_ref.retranslate_ui()
        if self._hand_studio_ref is not None:
            self._hand_studio_ref.retranslate_ui()
        if self._gaze_studio_ref is not None:
            self._gaze_studio_ref.retranslate_ui()
        self.statusBar().showMessage(self.controller.tr("v4.status.language_changed", "Language changed"), 3000)

    def _toggle_language(self) -> None:
        current = self.controller.translator.language
        self.controller.set_language("en_US" if current == "zh_TW" else "zh_TW")

    def _toggle_theme(self) -> None:
        settings = self.controller.settings
        settings.ui.theme = "light" if self.palette.is_dark else "dark"
        self.palette = resolve_palette(settings.ui.theme)
        self.setStyleSheet(build_stylesheet(self.palette))
        self.library_pane.set_palette(self.palette)
        self._apply_tool_window_theme()
        self.controller.config_store.save()
        self.retranslate_ui()

    def _on_loop_changed(self, enabled: bool) -> None:
        self.controller.engine.loop = bool(enabled)
        self.controller.settings.playback.loop = bool(enabled)
        self.controller.config_store.save()

    def _on_speed_changed(self, speed: float) -> None:
        self.controller.engine.playback_speed = float(speed)
        self.controller.settings.playback.speed = float(speed)
        self.controller.config_store.save()

    def retranslate_ui(self) -> None:
        self.setWindowTitle(
            self.controller.tr(
                "v4.app.title",
                "VRChatAvaterPoseControl · Pose Stage",
            )
        )
        self.brand_label.setText(
            self.controller.tr(
                "app.brand_badge",
                "VRChatAvaterPoseControl",
            )
        )
        self.osc_label.setText(
            self.controller.tr(
                "v4.header.osc",
                "OSC {host}:{port}",
                host=self.controller.settings.osc.host,
                port=self.controller.settings.osc.port,
            )
        )
        self.language_button.setText(
            "中文" if self.controller.translator.language == "zh_TW" else "EN"
        )
        self.language_button.setToolTip(
            self.controller.tr("v4.header.switch_language", "Switch language")
        )
        self.theme_button.setText(
            self.controller.tr(
                "v4.header.dark",
                "DARK",
            )
            if self.palette.is_dark
            else self.controller.tr("v4.header.light", "LIGHT")
        )
        self.theme_button.setToolTip(
            self.controller.tr("v4.header.switch_theme", "Switch theme")
        )
        self.library_pane.retranslate_ui()
        self.dock.retranslate_ui()
        self.workbench_title.setText(
            self.controller.tr("v4.workbench.title", "Workbench")
        )
        self.workbench_close_button.setText(
            self.controller.tr("v4.workbench.collapse", "Collapse")
        )
        self._update_workbench_text()
        self.enable_stream_button.setText(self.controller.tr("v4.stream.enable", "Enable Stream"))
        self.freeze_button.setText(self.controller.tr("v4.stream.freeze", "Freeze"))
        self.mirror_stream_button.setText(self.controller.tr("v4.stream.mirror", "Mirror"))
        self.resend_button.setText(self.controller.tr("v4.stream.resend", "Resend All"))
        self.hand_studio_button.setText(
            self.controller.tr("v4.header.hand", "Hand Control")
        )
        self.gaze_studio_button.setText(
            self.controller.tr("v4.header.gaze", "Gaze Control")
        )
        self.pose_studio_button.setText(self.controller.tr("v4.stream.pose_studio", "Pose Studio"))
        self.live_3d_button.setText(self.controller.tr("v4.stage.live_3d", "Live 3D"))
        self.gizmo_button.setText(self.controller.tr("v4.stage.gizmo", "Gizmo"))
        self.gpu_button.setText(self.controller.tr("v4.stage.gpu", "GPU"))
        self.mirror_camera_button.setText(self.controller.tr("v4.stage.mirror_camera", "Mirror Cam"))
        self.fit_button.setText(self.controller.tr("v4.stage.fit", "Fit"))
        self.reset_view_button.setText(self.controller.tr("v4.stage.reset_view", "Reset"))
        self.vrm_button.setText(self.controller.tr("v4.stage.vrm", "VRM"))
        self.stage_hint_label.setText(
            self.controller.tr(
                "v4.stage.short_mouse_hint",
                "LMB ring · RMB orbit · MMB pan",
            )
        )
        self.stage_options_button.setToolTip(
            self.controller.tr("v4.stage.more_options", "More stage options")
        )
        self.overflow_gpu_action.setText(self.controller.tr("v4.stage.gpu", "GPU"))
        self.overflow_mirror_action.setText(
            self.controller.tr("v4.stage.mirror_camera", "Mirror Cam")
        )
        self.resolution_menu.setTitle(
            self.controller.tr("v4.stage.resolution", "Resolution")
        )
        quality_labels = {
            "auto": self.controller.tr("v4.theme.auto", "Auto"),
            "fast": "Fast",
            "balanced": "Balanced",
            "native": "Native",
            "ultra_crisp": "Ultra",
        }
        for code, action in self.resolution_actions.items():
            action.setText(quality_labels.get(code, code))
        self.overflow_fit_action.setText(self.controller.tr("v4.stage.fit", "Fit"))
        self.overflow_reset_action.setText(self.controller.tr("v4.stage.reset_view", "Reset"))
        self.overflow_vrm_action.setText(self.controller.tr("v4.stage.vrm", "VRM"))
        self.play_button.setText(self.controller.tr("v4.playback.play", "Play"))
        self.pause_button.setText(self.controller.tr("v4.playback.pause", "Pause"))
        self.stop_button.setText(self.controller.tr("v4.playback.stop", "Stop"))
        self.loop_check.setText(self.controller.tr("v4.playback.loop", "Loop"))
        self.status_state_label.setText(
            self.controller.tr(
                "v4.status.streaming",
                "● STREAMING",
            )
        )
        self._update_pose_readouts()
        self.statusBar().showMessage(self.controller.tr("v4.status.ready", "Ready"))

    def _on_frame(self, image, joints) -> None:
        self.stage_surface.display_frame(image, joints)

    def _on_camera(self, payload) -> None:
        self._camera = payload
        if self.stage_backend == "opengl":
            self.stage_surface.set_camera(payload)
            self.stage.update()
        else:
            self.controller.request_frame(payload)
        self._stage_dirty = False

    def _request_render(self) -> None:
        payload = self.gizmo.camera_payload(
            max(1, self.stage.width()),
            max(1, self.stage.height()),
        )
        self._camera = payload
        if self.stage_backend == "opengl":
            self.stage_surface.set_camera(payload)
            self.stage.update()
        else:
            self.controller.request_frame(payload)
        self._stage_dirty = False

    def _tick(self) -> None:
        if getattr(self.stage, "native_error", None):
            self._verify_stage_context()
        engine = self.controller.engine
        if engine.anim:
            duration = max(0.0167, engine.anim.duration)
            if not self.timeline_slider.isSliderDown():
                self.timeline_slider.blockSignals(True)
                self.timeline_slider.setValue(int(round(engine.current_time / duration * 1000)))
                self.timeline_slider.blockSignals(False)
            self.time_label.setText(f"{engine.current_time:.2f}s / {duration:.2f}s")
        else:
            self.timeline_slider.blockSignals(True)
            self.timeline_slider.setValue(0)
            self.timeline_slider.blockSignals(False)
            self.time_label.setText("0.00s / 0.00s")
        self.height_label.setText(f"{int(self.height_slider.value())}%")
        for channel, label in (
            (90, "P"), (91, "R"), (92, "Y"), (93, "H"),
        ):
            value = engine.current_values.get(channel, 0.0)
            text = f"{value * 1.5:+.2f}m" if channel == 93 else f"{value * 180:+.0f}°"
            self.root_labels[channel].setText(f"{label} {text}")
        if hasattr(self, "status_state_label"):
            state_key = "v4.status.streaming" if engine.pose_enabled else "v4.status.idle"
            state_default = "● STREAMING" if engine.pose_enabled else "○ STREAM PAUSED"
            self.status_state_label.setText(self.controller.tr(state_key, state_default))
        if self.controller.engine.is_playing or self._stage_dirty:
            self._request_render()

    def _on_pose_changed(self, _name: str) -> None:
        self._update_pose_readouts()
        self.library_pane.refresh_pose_sort()
        self._stage_dirty = True
        self._request_render()

    def _on_stage_resized(self) -> None:
        self._update_stage_toolbar_density()
        if hasattr(self, "_resize_timer"):
            self._resize_timer.start()

    def _update_stage_toolbar_density(self) -> None:
        if not hasattr(self, "stage_options_button"):
            return
        width = self.stage_holder.width()
        compact = width < 760
        self.stage_options_button.setVisible(compact)
        for widget in (
            self.gpu_button,
            self.mirror_camera_button,
            self.resolution_combo,
        ):
            widget.setVisible(not compact)
        self.stage_hint_label.setVisible(width >= 1080)

    def _apply_resolution_from_combo(self) -> None:
        preset = str(self.resolution_combo.currentData() or "auto")
        self.controller.set_resolution(preset)
        self._sync_resolution_actions()

    def _set_resolution_preset(self, preset: str) -> None:
        index = self.resolution_combo.findData(preset)
        if index < 0:
            return
        if self.resolution_combo.currentIndex() == index:
            self._apply_resolution_from_combo()
        else:
            self.resolution_combo.setCurrentIndex(index)

    def _sync_resolution_actions(self) -> None:
        current = str(self.resolution_combo.currentData() or "auto")
        for code, action in self.resolution_actions.items():
            action.blockSignals(True)
            action.setChecked(code == current)
            action.blockSignals(False)

    def _render_after_resize(self) -> None:
        self._stage_dirty = True
        self._request_render()

    def _fit_stage(self) -> None:
        try:
            from apc.rendering import GLOBAL_POSE_THUMB_SERVICE

            GLOBAL_POSE_THUMB_SERVICE.renderer.reset_stage_camera_anchor()
        except Exception:
            pass
        self._stage_dirty = True
        self._request_render()

    def _toggle_play_pause(self) -> None:
        if self.controller.engine.is_playing:
            self.controller.pause()
        else:
            self.controller.play()
        self._stage_dirty = True

    def _on_gizmo_visibility_changed(self, enabled: bool) -> None:
        self.stage.include_joints = bool(enabled)
        self.controller.settings.stage.gizmo = bool(enabled)
        self.controller.config_store.save()
        self._stage_dirty = True

    def _apply_settings(self, values: dict) -> None:
        settings = self.controller.settings
        settings.ui.theme = values["theme"]
        settings.stage.resolution = values["resolution"]
        settings.stage.quality_cap = values["quality_cap"]
        settings.stage.target_fps = values["target_fps"]
        settings.stage.live_3d = values["live_3d"]
        settings.stage.gizmo = values["gizmo"]
        settings.stage.tuning_sensitivity = float(values.get("tuning_sensitivity", 0.5))
        self.controller.quality.enabled = values["resolution"] == "auto"
        self.controller.quality.cap = values["quality_cap"]
        self.controller.quality.target_fps = values["target_fps"]
        self.gizmo.set_sensitivity(settings.stage.tuning_sensitivity)
        self.gizmo.set_gizmo_enabled(settings.stage.gizmo)
        self.stage.include_joints = settings.stage.gizmo
        self.controller.config_store.save()
        if values.get("language") and values["language"] != settings.ui.language:
            self.controller.set_language(values["language"])
        self.palette = resolve_palette(settings.ui.theme)
        self.setStyleSheet(build_stylesheet(self.palette))
        self.library_pane.set_palette(self.palette)
        self._apply_tool_window_theme()
        self.retranslate_ui()

    def _apply_tool_window_theme(self) -> None:
        style = build_stylesheet(self.palette)
        for window in (self._pose_studio_ref, self._gaze_studio_ref):
            if window is not None:
                if hasattr(window, "set_palette"):
                    window.set_palette(self.palette)
                else:
                    window.setStyleSheet(style)
        if self._gaze_studio_ref is not None:
            self._gaze_studio_ref.pad.set_palette_dark(self.palette.is_dark)

    def _verify_stage_context(self) -> None:
        if self.stage.context_valid and not getattr(self.stage, "native_error", None):
            self.controller.native_stage = True
            self._stage_dirty = True
            return
        self.controller.native_stage = False
        replacement = StageSoftwareViewport()
        self.stage_surface.set_viewport(replacement)
        self.stage = replacement
        self.stage_backend = "software"
        self._stage_dirty = True

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_library_layout()
        self._position_workbench_drawer()
        if hasattr(self, "_resize_timer"):
            self._resize_timer.start()

    def _update_library_layout(self) -> None:
        if not hasattr(self, "library_pane"):
            return
        wide = self.width() >= 1320
        self.library_pane.setMinimumWidth(580 if wide else 340)
        self.stage_holder.setMinimumWidth(520 if wide else 420)
        self.library_pane.set_wide(wide)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self._save_geometry()
        self.library_pane.shutdown()
        self.controller.shutdown()
        super().closeEvent(event)

    def _save_geometry(self) -> None:
        settings = self.controller.settings
        settings.ui.window_geometry = (
            f"{self.width()}x{self.height()}+{self.x()}+{self.y()}"
        )
        settings.ui.main_split_sizes = list(
            getattr(self, "_main_splitter", None).sizes()
            if getattr(self, "_main_splitter", None)
            else [self.library_pane.width(), self.stage_holder.width()]
        )
        settings.ui.library_split_sizes = self.library_pane.library_split_sizes()
        if len(settings.ui.library_split_sizes) >= 2:
            settings.ui.library_width = int(sum(settings.ui.library_split_sizes))
            settings.ui.gallery_width = int(settings.ui.library_split_sizes[1])
        settings.ui.dock_height = int(self.workbench_drawer.height() or 300)
        settings.ui.workspace_layout_revision = 2
        self.controller.config_store.save()


def run_app(qt_app: QApplication) -> int:
    from apc.config import ConfigStore

    controller = MainController(ConfigStore())
    window = MainWindow(controller)
    window.show()
    return qt_app.exec()

