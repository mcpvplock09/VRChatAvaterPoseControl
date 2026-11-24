"""Non-modal full-body pose tuning window."""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

from PyQt6.QtCore import QTimer, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from minito_oscpose.core.models import MUSCLE_TABLE
from minito_oscpose.core.stream import (
    CH_HEAD_NOD,
    CH_HEAD_TILT,
    CH_HEAD_TURN,
    CH_L_FOREARM_TWIST,
    CH_L_WRIST_DOWN_UP,
    CH_L_WRIST_IN_OUT,
    CH_NECK_NOD,
    CH_NECK_TILT,
    CH_NECK_TURN,
    CH_R_FOREARM_TWIST,
    CH_R_WRIST_DOWN_UP,
    CH_R_WRIST_IN_OUT,
)
from minito_oscpose.ui.gizmo_overlay import StageSurface
from minito_oscpose.ui.joints import MAJOR_JOINT_GIZMO_SPECS, MAJOR_JOINT_SPEC_BY_KEY
from minito_oscpose.ui.stage import StageSoftwareViewport
from minito_oscpose.ui.theme import build_stylesheet, resolve_palette


class PoseStudioWindow(QDialog):
    selection_changed = pyqtSignal(str)
    geometry_saved = pyqtSignal(str)

    def __init__(
        self,
        controller,
        geometry: str = "980x680",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.controller = controller
        self._t = controller.tr
        self.setObjectName("PoseStudio")
        self.setStyleSheet(build_stylesheet(resolve_palette(controller.settings.ui.theme)))
        self.resize(*self._parse_geometry(geometry))
        self._sliders: Dict[int, list[QSlider]] = {}
        self._value_labels: Dict[int, list[QLabel]] = {}
        self._channel_labels: Dict[int, list[QLabel]] = {}
        self._action_buttons: Dict[str, QPushButton] = {}
        self._suppress = False

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)
        self.header_label = QLabel()
        self.header_label.setObjectName("Header")
        root.addWidget(self.header_label)

        body = QSplitter(Qt.Orientation.Horizontal)
        body.setChildrenCollapsible(False)
        root.addWidget(body, 1)

        left = QFrame()
        left.setObjectName("Card")
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(8, 8, 8, 8)
        left_layout.setSpacing(7)

        self.stage_surface = StageSurface(
            controller.engine,
            self._on_stage_camera,
            on_fit=self._fit_stage,
            on_play_pause=self._toggle_play_pause,
            sensitivity=controller.settings.stage.tuning_sensitivity,
            parent=left,
        )
        self.stage_surface.setMinimumSize(360, 300)
        self.stage = self.stage_surface.viewport
        self.gizmo = self.stage_surface.gizmo
        self.gizmo.set_gizmo_enabled(controller.settings.stage.gizmo)
        self.stage.include_joints = controller.settings.stage.gizmo
        self.gizmo.selection_changed.connect(self._on_gizmo_joint_selected)
        left_layout.addWidget(self.stage_surface, 1)

        joint_row = QHBoxLayout()
        self.joint_label = QLabel()
        self.joint_label.setObjectName("Secondary")
        self.joint_combo = QComboBox()
        for spec in MAJOR_JOINT_GIZMO_SPECS:
            self.joint_combo.addItem(spec.fallback_en, spec.joint_key)
        self.joint_combo.currentIndexChanged.connect(self._on_joint_selected)
        joint_row.addWidget(self.joint_label)
        joint_row.addWidget(self.joint_combo, 1)
        left_layout.addLayout(joint_row)

        axis_row = QHBoxLayout()
        self.axis_lock = "free"
        self.axis_buttons: Dict[str, QPushButton] = {}
        for key in ("free", "x", "y", "z"):
            button = QPushButton(key.upper())
            button.setCheckable(True)
            button.clicked.connect(lambda _=False, k=key: self._set_axis_lock(k))
            self.axis_buttons[key] = button
            axis_row.addWidget(button)
        self.axis_buttons["free"].setChecked(True)
        left_layout.addLayout(axis_row)

        self.neck_coupled = QCheckBox()
        self.neck_coupled.setChecked(controller.engine.coupled_head_neck)
        self.neck_coupled.toggled.connect(self._set_neck_coupled)
        self.keep_offsets = QCheckBox()
        self.keep_offsets.setChecked(controller.engine.keep_offsets_on_pose_switch)
        self.keep_offsets.toggled.connect(controller.set_keep_offsets)
        left_layout.addWidget(self.neck_coupled)
        left_layout.addWidget(self.keep_offsets)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(7)
        actions = QHBoxLayout()
        actions.setSpacing(5)
        for key, callback in (
            ("reset_joint", self._reset_joint),
            ("reset_head", self._reset_head),
            ("reset_wrists", self._reset_wrists),
            ("mirror_lr", lambda: self._mirror_limbs("left")),
            ("mirror_rl", lambda: self._mirror_limbs("right")),
            ("reset_all", self._reset_all),
            ("export", self._export_anim),
        ):
            button = QPushButton()
            button.clicked.connect(callback)
            actions.addWidget(button)
            self._action_buttons[key] = button
        right_layout.addLayout(actions)

        self.tabs = QTabWidget()
        tab_channels = (
            [
                CH_HEAD_TURN,
                CH_HEAD_NOD,
                CH_HEAD_TILT,
                CH_NECK_TURN,
                CH_NECK_NOD,
                CH_NECK_TILT,
                CH_L_WRIST_DOWN_UP,
                CH_L_WRIST_IN_OUT,
                CH_L_FOREARM_TWIST,
                CH_R_WRIST_DOWN_UP,
                CH_R_WRIST_IN_OUT,
                CH_R_FOREARM_TWIST,
            ],
            list(range(32, 50)),
            list(range(1, 16)) + list(range(90, 94)),
            list(range(16, 32)),
            list(range(1, 94)),
        )
        for channels in tab_channels:
            self.tabs.addTab(self._build_channel_page(channels), "")
        right_layout.addWidget(self.tabs, 1)

        body.addWidget(left)
        body.addWidget(right)
        body.setSizes([450, 540])

        self.stage_timer = QTimer(self)
        self.stage_timer.setInterval(
            max(16, round(1000.0 / max(15, int(controller.settings.stage.target_fps))))
        )
        self.stage_timer.timeout.connect(self._tick_stage)
        self.stage_timer.start()
        controller.pose_changed.connect(self._on_pose_changed)
        controller.frame_ready.connect(self._on_software_frame)
        controller.language_changed.connect(self.retranslate_ui)
        QTimer.singleShot(350, self._verify_stage_backend)
        self.retranslate_ui()
        self.sync_from_engine()

    @staticmethod
    def _parse_geometry(value: str) -> tuple[int, int]:
        try:
            width, height, *_ = [
                int(part) for part in str(value).replace("+", "x").split("x")
            ]
            return max(820, width), max(580, height)
        except Exception:
            return 980, 680

    def _build_channel_page(self, channels) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(8, 7, 8, 7)
        layout.setSpacing(5)
        for channel_id in channels:
            if not 1 <= channel_id <= 93:
                continue
            muscle = MUSCLE_TABLE[channel_id - 1]
            row = QHBoxLayout()
            label = QLabel(container)
            label.setObjectName("ChannelLabel")
            label.setMinimumWidth(230)
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(-100, 100)
            slider.valueChanged.connect(
                lambda value, cid=channel_id: self._on_slider(cid, value / 100.0)
            )
            value_label = QLabel("+0.000")
            value_label.setObjectName("SubtleBadge")
            value_label.setMinimumWidth(62)
            row.addWidget(label)
            row.addWidget(slider, 1)
            row.addWidget(value_label)
            layout.addLayout(row)
            label.show()
            self._sliders.setdefault(channel_id, []).append(slider)
            self._value_labels.setdefault(channel_id, []).append(value_label)
            self._channel_labels.setdefault(channel_id, []).append(label)
        layout.addStretch(1)
        scroll.setWidget(container)
        return scroll

    def _on_stage_camera(self, payload: Dict[str, float]) -> None:
        if isinstance(self.stage, StageSoftwareViewport):
            self.controller.request_frame(payload)
        else:
            self.stage_surface.set_camera(payload)
            self.stage.update()

    def _fit_stage(self) -> None:
        try:
            from minito_oscpose.rendering import GLOBAL_POSE_THUMB_SERVICE

            GLOBAL_POSE_THUMB_SERVICE.renderer.reset_stage_camera_anchor()
        except Exception:
            pass
        self.stage.update()

    def _toggle_play_pause(self) -> None:
        if self.controller.engine.is_playing:
            self.controller.pause()
        else:
            self.controller.play()
        self.stage.update()

    def _tick_stage(self) -> None:
        if self.controller.engine.is_playing:
            if isinstance(self.stage, StageSoftwareViewport):
                self._on_stage_camera(
                    self.gizmo.camera_payload(
                        max(1, self.stage.width()),
                        max(1, self.stage.height()),
                    )
                )
            else:
                self.stage.update()

    def _verify_stage_backend(self) -> None:
        if getattr(self.stage, "context_valid", False) and not getattr(
            self.stage,
            "native_error",
            None,
        ):
            return
        replacement = StageSoftwareViewport()
        self.stage_surface.set_viewport(replacement)
        self.stage = replacement
        self._on_stage_camera(
            self.gizmo.camera_payload(
                max(1, self.stage.width()),
                max(1, self.stage.height()),
            )
        )

    def _on_software_frame(self, image, joints: Dict[str, Any]) -> None:
        if isinstance(self.stage, StageSoftwareViewport):
            self.stage_surface.display_frame(image, joints)

    def _set_neck_coupled(self, enabled: bool) -> None:
        self.controller.engine.coupled_head_neck = bool(enabled)
        self.stage.update()

    def _on_slider(self, channel_id: int, value: float) -> None:
        if self._suppress:
            return
        self.controller.engine.set_channel_offset(channel_id, value, transmit_now=True)
        self._set_channel_display(channel_id, value, source_slider=None)
        self.controller._mark_dirty()
        self.stage.update()

    def _set_channel_display(
        self,
        channel_id: int,
        value: float,
        source_slider: Optional[QSlider] = None,
    ) -> None:
        for label in self._value_labels.get(channel_id, []):
            label.setText(f"{value:+.3f}")
        for slider in self._sliders.get(channel_id, []):
            if slider is source_slider:
                continue
            slider.blockSignals(True)
            slider.setValue(int(round(value * 100)))
            slider.blockSignals(False)

    def _on_joint_selected(self, _index: int = 0) -> None:
        joint = self.joint_combo.currentData()
        if not joint:
            return
        self.gizmo.selected_joint = str(joint)
        self.gizmo._ring_cache.clear()
        self.gizmo.update()
        self.selection_changed.emit(str(joint))

    def _on_gizmo_joint_selected(self, joint: str) -> None:
        self.set_selected_joint(joint)
        if joint:
            self.selection_changed.emit(joint)

    def _set_axis_lock(self, key: str) -> None:
        self.axis_lock = key
        for axis, button in self.axis_buttons.items():
            button.setChecked(axis == key)
        self.gizmo.axis_lock = key
        self.gizmo._ring_cache.clear()
        self.gizmo.update()

    def set_selected_joint(self, joint: str) -> None:
        if not joint:
            return
        index = self.joint_combo.findData(joint)
        if index >= 0:
            self.joint_combo.blockSignals(True)
            self.joint_combo.setCurrentIndex(index)
            self.joint_combo.blockSignals(False)
        self.gizmo.selected_joint = joint
        self.gizmo._ring_cache.clear()
        self.gizmo.update()

    def sync_from_engine(self) -> None:
        self._suppress = True
        try:
            for channel_id, sliders in self._sliders.items():
                value = self.controller.engine.get_channel_offset(channel_id)
                for slider in sliders:
                    slider.setValue(int(round(value * 100)))
                self._set_channel_display(channel_id, value)
            self.neck_coupled.setChecked(self.controller.engine.coupled_head_neck)
            self.keep_offsets.setChecked(self.controller.engine.keep_offsets_on_pose_switch)
        finally:
            self._suppress = False
        self.stage.update()

    def _on_pose_changed(self, _name: str) -> None:
        self.sync_from_engine()

    def _reset_joint(self) -> None:
        joint = self.joint_combo.currentData()
        spec = MAJOR_JOINT_SPEC_BY_KEY.get(joint)
        if spec:
            self.controller.engine.reset_channel_offsets(
                spec.all_channel_ids,
                transmit_now=True,
            )
            self.sync_from_engine()

    def _reset_head(self) -> None:
        self.controller.engine.reset_channel_offsets(
            [
                CH_HEAD_TURN,
                CH_HEAD_NOD,
                CH_HEAD_TILT,
                CH_NECK_TURN,
                CH_NECK_NOD,
                CH_NECK_TILT,
            ],
            transmit_now=True,
        )
        self.sync_from_engine()

    def _reset_wrists(self) -> None:
        self.controller.engine.reset_channel_offsets(
            [
                CH_L_WRIST_DOWN_UP,
                CH_L_WRIST_IN_OUT,
                CH_L_FOREARM_TWIST,
                CH_R_WRIST_DOWN_UP,
                CH_R_WRIST_IN_OUT,
                CH_R_FOREARM_TWIST,
            ],
            transmit_now=True,
        )
        self.sync_from_engine()

    def _reset_all(self) -> None:
        self.controller.engine.reset_channel_offsets(None, transmit_now=True)
        self.sync_from_engine()

    def _mirror_limbs(self, side: str) -> None:
        self.controller.engine.mirror_limb_offsets(side, "all", transmit_now=True)
        self.sync_from_engine()

    def _export_anim(self) -> None:
        anim = self.controller.engine.anim
        pose_name = anim.name if anim is not None else "Pose"
        safe_name = "".join(
            char if char not in '<>:"/\\|?*' else "_"
            for char in pose_name
        )
        path, _ = QFileDialog.getSaveFileName(
            self,
            self._t("v4.pose_studio.export_dialog", "Export tweaked pose"),
            f"{safe_name}_Tweaked.anim",
            "Unity Animation (*.anim)",
        )
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += ".anim"
        self.controller.engine.export_current_pose_to_anim_file(path)

    def retranslate_ui(self, _language: str = "") -> None:
        self.setWindowTitle(
            self._t("v4.pose_studio.window_title", "Minito_OSCPOSE // Pose Studio")
        )
        self.header_label.setText(
            self._t(
                "v4.pose_studio.header",
                "POSE STUDIO // Full-body joint tuning",
            )
        )
        self.joint_label.setText(self._t("v4.pose_studio.joint", "Joint"))
        current_joint = self.joint_combo.currentData()
        self.joint_combo.blockSignals(True)
        for index, spec in enumerate(MAJOR_JOINT_GIZMO_SPECS):
            self.joint_combo.setItemText(
                index,
                self._t(spec.label_key, spec.fallback_en),
            )
        if current_joint:
            index = self.joint_combo.findData(current_joint)
            if index >= 0:
                self.joint_combo.setCurrentIndex(index)
        self.joint_combo.blockSignals(False)
        self.axis_buttons["free"].setText(
            self._t("v4.pose_studio.axis_free", "Free")
        )
        for axis in ("x", "y", "z"):
            self.axis_buttons[axis].setText(axis.upper())
        self.neck_coupled.setText(
            self._t(
                "v4.pose_studio.neck_coupled",
                "Coupled neck & upper chest",
            )
        )
        self.keep_offsets.setText(
            self._t(
                "v4.pose_studio.keep_offsets",
                "Keep offsets when switching poses",
            )
        )
        action_labels = {
            "reset_joint": ("v4.pose_studio.reset_joint", "Reset Joint"),
            "reset_head": ("v4.pose_studio.reset_head", "Reset Head"),
            "reset_wrists": ("v4.pose_studio.reset_wrists", "Reset Wrists"),
            "mirror_lr": ("v4.pose_studio.mirror_lr", "L→R"),
            "mirror_rl": ("v4.pose_studio.mirror_rl", "R→L"),
            "reset_all": ("v4.pose_studio.reset_all", "Reset All"),
            "export": ("v4.pose_studio.export", "Export .anim"),
        }
        for key, (translation_key, default) in action_labels.items():
            self._action_buttons[key].setText(self._t(translation_key, default))
        tab_labels = {
            0: ("v4.pose_studio.tab_head_wrists", "Head / Wrists"),
            1: ("v4.pose_studio.tab_arms", "Arms"),
            2: ("v4.pose_studio.tab_torso", "Torso"),
            3: ("v4.pose_studio.tab_legs", "Legs"),
            4: ("v4.pose_studio.tab_all", "All 93"),
        }
        for index, (translation_key, default) in tab_labels.items():
            if index < self.tabs.count():
                self.tabs.setTabText(index, self._t(translation_key, default))
        for channel_id, labels in self._channel_labels.items():
            muscle = MUSCLE_TABLE[channel_id - 1]
            text = self._t(
                "v4.pose_studio.channel_label",
                "CH{channel:02d} {name}",
                channel=channel_id,
                name=muscle.human_name,
            )
            for label in labels:
                label.setText(text)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.geometry_saved.emit(f"{self.width()}x{self.height()}")
        super().closeEvent(event)
