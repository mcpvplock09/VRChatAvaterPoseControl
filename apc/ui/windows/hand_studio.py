"""Side-by-side precision hand pose studio."""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

from PyQt6.QtCore import QEvent, QTimer, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from apc.ui.gizmo_overlay import StageSurface
from apc.ui.joints import (
    hand_gizmo_profile,
    hand_joint_channel_ids,
)
from apc.ui.stage import StageSoftwareViewport, StageViewport
from apc.ui.theme import build_stylesheet, resolve_palette


class HandStagePane(QFrame):
    """One independently framed hand viewport and its local controls."""

    activated = pyqtSignal(str)
    selection_changed = pyqtSignal(str, str)

    def __init__(
        self,
        controller,
        side: str,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.controller = controller
        self._t = controller.tr
        self.side = "left" if str(side).lower().startswith("l") else "right"
        self.setObjectName("HandPane")
        self.setMinimumSize(390, 410)

        root = QVBoxLayout(self)
        root.setContentsMargins(7, 7, 7, 7)
        root.setSpacing(6)

        header = QHBoxLayout()
        self.title_label = QLabel()
        self.title_label.setObjectName("SectionTitle")
        self.status_label = QLabel()
        self.status_label.setObjectName("SubtleBadge")
        self.fit_button = QPushButton()
        self.fit_button.clicked.connect(self._fit)
        self.reset_view_button = QPushButton()
        self.reset_view_button.clicked.connect(self._reset_view)
        header.addWidget(self.title_label)
        header.addWidget(self.status_label)
        header.addStretch(1)
        header.addWidget(self.fit_button)
        header.addWidget(self.reset_view_button)
        root.addLayout(header)

        self.stage_surface = StageSurface(
            controller.engine,
            self._on_camera,
            on_fit=self._fit,
            on_play_pause=self._toggle_play_pause,
            sensitivity=controller.settings.stage.tuning_sensitivity,
            profile=hand_gizmo_profile(self.side),
            label_resolver=self._resolve_label,
            parent=self,
        )
        self.stage_surface.setMinimumSize(360, 300)
        self.stage = self.stage_surface.viewport
        self.gizmo = self.stage_surface.gizmo
        self.gizmo.set_gizmo_enabled(True)
        self.stage.include_joints = True
        self.gizmo.selection_changed.connect(self._on_joint_selected)
        self.gizmo.gizmo_visibility_changed.connect(self._on_gizmo_visibility_changed)
        self.gizmo.installEventFilter(self)
        root.addWidget(self.stage_surface, 1)

        self.hint_label = QLabel()
        self.hint_label.setObjectName("Secondary")
        self.hint_label.setWordWrap(True)
        root.addWidget(self.hint_label)

        if hasattr(self.stage, "joints_ready"):
            self.stage.joints_ready.connect(self._on_joints_ready)
        QTimer.singleShot(80, self.refresh_camera)
        QTimer.singleShot(450, self._verify_stage_backend)

    def eventFilter(self, watched, event):  # noqa: N802
        if watched is self.gizmo and event.type() == QEvent.Type.MouseButtonPress:
            self.activated.emit(self.side)
        return super().eventFilter(watched, event)

    def _on_joint_selected(self, joint: str) -> None:
        self.activated.emit(self.side)
        self.selection_changed.emit(self.side, joint)

    def _on_gizmo_visibility_changed(self, enabled: bool) -> None:
        self.stage.include_joints = bool(enabled)
        self.stage.update()

    def _resolve_label(self, key: str, default: str) -> str:
        parts = key.split(".")
        if len(parts) == 4 and parts[0] == "hand" and parts[1] in ("left", "right"):
            side = self._t(f"hand.side.{parts[1]}", parts[1].title())
            finger = self._t(
                f"hand.finger.{parts[2]}",
                parts[2].title(),
            )
            segment = self._t(
                f"hand.segment.{parts[3]}",
                parts[3].title(),
            )
            return f"{side} · {finger} {segment}"
        return self._t(key, default)

    def _camera_payload(self) -> Dict[str, float]:
        payload = self.gizmo.camera_payload(
            max(1, self.stage.width()),
            max(1, self.stage.height()),
        )
        payload["focus_hand"] = self.side
        return payload

    def _on_camera(self, payload: Dict[str, float]) -> None:
        camera = dict(payload)
        camera["focus_hand"] = self.side
        self.activated.emit(self.side)
        if isinstance(self.stage, StageSoftwareViewport):
            self.controller.request_hand_frame(self.side, camera)
        else:
            self.stage_surface.set_camera(camera)
            self.stage.update()

    def refresh_camera(self) -> None:
        self._on_camera(self._camera_payload())

    def _fit(self) -> None:
        self.refresh_camera()
        self.stage.update()

    def _reset_view(self) -> None:
        self.gizmo.reset_view()
        self.refresh_camera()

    def _toggle_play_pause(self) -> None:
        if self.controller.engine.is_playing:
            self.controller.pause()
        else:
            self.controller.play()
        self.stage.update()

    def _verify_stage_backend(self) -> None:
        if isinstance(self.stage, StageSoftwareViewport):
            return
        if isinstance(self.stage, StageViewport) and getattr(
            self.stage,
            "context_valid",
            False,
        ) and not getattr(
            self.stage,
            "native_error",
            None,
        ):
            return
        replacement = StageSoftwareViewport()
        self.stage_surface.set_viewport(replacement)
        self.stage = replacement
        self.refresh_camera()

    def tick(self) -> None:
        if not self.controller.engine.is_playing:
            return
        if isinstance(self.stage, StageSoftwareViewport):
            self._on_camera(self._camera_payload())
        else:
            self.stage.update()

    def display_frame(self, image, joints: Dict[str, Any]) -> None:
        if isinstance(self.stage, StageSoftwareViewport):
            self.stage_surface.display_frame(image, joints)
            self._update_joint_status(joints)

    def _on_joints_ready(self, joints: Dict[str, Any]) -> None:
        self._update_joint_status(joints)

    def _update_joint_status(self, joints: Dict[str, Any]) -> None:
        count = sum(
            1
            for joint in self.gizmo.profile.pickable_joints
            if joint in joints
        )
        expected = len(self.gizmo.profile.pickable_joints)
        self.status_label.setText(
            self._t(
                "hand.status_joints",
                "{count}/{expected} joints",
                count=count,
                expected=expected,
            )
        )
        if count < expected:
            self.status_label.setToolTip(
                self._t(
                    "hand.missing_bones",
                    "This avatar does not provide every Humanoid hand bone.",
                )
            )
        else:
            self.status_label.setToolTip("")

    def retranslate_ui(self) -> None:
        side_label = self._t(
            f"hand.side.{self.side}",
            "Left Hand" if self.side == "left" else "Right Hand",
        )
        self.title_label.setText(
            self._t("hand.pane_title", "{side} · Precision Hand", side=side_label)
        )
        self.fit_button.setText(self._t("v4.stage.fit", "Fit"))
        self.reset_view_button.setText(
            self._t("v4.stage.reset_view", "Reset")
        )
        self.hint_label.setText(
            self._t(
                "hand.stage_hint",
                "Click a phalanx · drag rings to curl/spread · R orbit · MMB pan · wheel zoom",
            )
        )
        self._update_joint_status(self.gizmo.projected)
        self.gizmo.update()


class HandStudioWindow(QDialog):
    geometry_saved = pyqtSignal(str)

    def __init__(
        self,
        controller,
        geometry: str = "1200x760",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.controller = controller
        self._t = controller.tr
        self.active_side = "left"
        self.setObjectName("HandStudio")
        self.setStyleSheet(
            build_stylesheet(resolve_palette(controller.settings.ui.theme))
        )
        width, height = self._parse_geometry(geometry)
        self.resize(width, height)
        self.setMinimumSize(960, 620)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)
        self.header_label = QLabel()
        self.header_label.setObjectName("Header")
        root.addWidget(self.header_label)

        body = QSplitter(Qt.Orientation.Horizontal)
        body.setChildrenCollapsible(False)
        self.left_pane = HandStagePane(controller, "left", self)
        self.right_pane = HandStagePane(controller, "right", self)
        self.panes = {"left": self.left_pane, "right": self.right_pane}
        for pane in self.panes.values():
            pane.activated.connect(self._set_active_side)
            pane.selection_changed.connect(self._on_selection_changed)
            body.addWidget(pane)
        body.setSizes([600, 600])
        root.addWidget(body, 1)

        actions = QHBoxLayout()
        actions.setSpacing(6)
        self._action_buttons: Dict[str, QPushButton] = {}
        for key, callback in (
            ("reset_joint", self._reset_selected_joint),
            ("reset_hand", self._reset_active_hand),
            ("left_to_right", lambda: self._copy_hand("left")),
            ("right_to_left", lambda: self._copy_hand("right")),
            ("reset_both", self._reset_both_hands),
            ("export", self._export_anim),
        ):
            button = QPushButton()
            button.clicked.connect(callback)
            actions.addWidget(button)
            self._action_buttons[key] = button
        actions.addStretch(1)
        root.addLayout(actions)

        self.stage_timer = QTimer(self)
        self.stage_timer.setInterval(
            max(
                16,
                round(
                    1000.0
                    / max(15, int(controller.settings.stage.target_fps))
                ),
            )
        )
        self.stage_timer.timeout.connect(self._tick_stages)
        self.stage_timer.start()

        controller.hand_frame_ready.connect(self._on_software_frame)
        controller.pose_changed.connect(self._on_pose_changed)
        controller.language_changed.connect(self.retranslate_ui)
        self._set_active_side("left")
        self.retranslate_ui()

    @staticmethod
    def _parse_geometry(value: str) -> tuple[int, int]:
        try:
            width, height, *_ = [
                int(part)
                for part in str(value).replace("+", "x").split("x")
            ]
            return max(960, width), max(620, height)
        except Exception:
            return 1200, 760

    def _set_active_side(self, side: str) -> None:
        hand_side = "left" if str(side).lower().startswith("l") else "right"
        self.active_side = hand_side
        for key, pane in self.panes.items():
            pane.title_label.setObjectName(
                "SectionTitle" if key == hand_side else "Secondary"
            )
            pane.title_label.style().unpolish(pane.title_label)
            pane.title_label.style().polish(pane.title_label)

    def _on_selection_changed(self, side: str, _joint: str) -> None:
        self._set_active_side(side)

    def _tick_stages(self) -> None:
        for pane in self.panes.values():
            pane.tick()

    def _on_software_frame(self, side: str, image, joints: Dict[str, Any]) -> None:
        pane = self.panes.get(str(side).lower())
        if pane is not None:
            pane.display_frame(image, joints)

    def _on_pose_changed(self, _name: str) -> None:
        for pane in self.panes.values():
            pane.refresh_camera()
            pane.stage.update()

    def _active_pane(self) -> HandStagePane:
        return self.panes[self.active_side]

    def _reset_selected_joint(self) -> None:
        pane = self._active_pane()
        spec = pane.gizmo._selected_spec()
        if spec is None:
            return
        self.controller.engine.reset_channel_offsets(
            spec.all_channel_ids,
            transmit_now=True,
        )
        pane.stage.update()

    def _reset_active_hand(self) -> None:
        self.controller.engine.reset_channel_offsets(
            list(hand_joint_channel_ids(self.active_side)),
            transmit_now=True,
        )
        for pane in self.panes.values():
            pane.stage.update()

    def _copy_hand(self, source_side: str) -> None:
        self.controller.engine.mirror_limb_offsets(
            source_side,
            "hand",
            transmit_now=True,
        )
        for pane in self.panes.values():
            pane.stage.update()

    def _reset_both_hands(self) -> None:
        channels = (
            list(hand_joint_channel_ids("left"))
            + list(hand_joint_channel_ids("right"))
        )
        self.controller.engine.reset_channel_offsets(
            channels,
            transmit_now=True,
        )
        for pane in self.panes.values():
            pane.stage.update()

    def _export_anim(self) -> None:
        anim = self.controller.engine.anim
        pose_name = anim.name if anim is not None else "Pose"
        safe_name = "".join(
            char if char not in '<>:"/\\|?*' else "_"
            for char in pose_name
        )
        path, _ = QFileDialog.getSaveFileName(
            self,
            self._t("hand.export_dialog", "Export hand-tuned pose"),
            f"{safe_name}_HandTuned.anim",
            "Unity Animation (*.anim)",
        )
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += ".anim"
        self.controller.engine.export_current_pose_to_anim_file(path)

    def retranslate_ui(self, _language: str = "") -> None:
        self.setWindowTitle(
            self._t("hand.window_title", "APC · Precision Hand Studio")
        )
        self.header_label.setText(
            self._t(
                "hand.header",
                "HAND POSE STUDIO · Independent left/right precision control",
            )
        )
        for pane in self.panes.values():
            pane.retranslate_ui()
        labels = {
            "reset_joint": ("hand.reset_joint", "Reset Selected Joint"),
            "reset_hand": ("hand.reset_hand", "Reset Active Hand"),
            "left_to_right": ("hand.copy_lr", "Left → Right"),
            "right_to_left": ("hand.copy_rl", "Right → Left"),
            "reset_both": ("hand.reset_both", "Reset Both Hands"),
            "export": ("hand.export", "Export .anim"),
        }
        for key, (translation_key, default) in labels.items():
            self._action_buttons[key].setText(
                self._t(translation_key, default)
            )
        self._set_active_side(self.active_side)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.geometry_saved.emit(f"{self.width()}x{self.height()}")
        super().closeEvent(event)
