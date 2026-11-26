"""Persistent, local-only VRChat eye gaze lock window."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from apc.core.gaze import (
    MAX_EYE_PITCH_DEG,
    MAX_EYE_YAW_DEG,
    GazeCapability,
    GazeSafetyReport,
    clamp_gaze_angles,
)
from apc.ui.theme import build_stylesheet, resolve_palette


def pointer_to_gaze_angles(dx: float, dy: float) -> tuple[float, float]:
    """Map normalized pointer coordinates to VRChat yaw/pitch.

    Positive X is to the right. Positive Y is down, matching both VRChat OSC
    and the on-screen pupil/crosshair direction.
    """
    return clamp_gaze_angles(
        max(-1.0, min(1.0, float(dx))) * MAX_EYE_YAW_DEG,
        max(-1.0, min(1.0, float(dy))) * MAX_EYE_PITCH_DEG,
    )


class GazePad(QWidget):
    angles_changed = pyqtSignal(float, float)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(320, 240)
        self._yaw = 0.0
        self._pitch = 0.0
        self._pressed = False
        self._dark = True

    def set_palette_dark(self, dark: bool) -> None:
        self._dark = bool(dark)
        self.update()

    def angles(self) -> tuple[float, float]:
        return self._yaw, self._pitch

    def set_angles(self, yaw_deg: float, pitch_deg: float) -> None:
        self._yaw, self._pitch = clamp_gaze_angles(yaw_deg, pitch_deg)
        self.update()

    def _apply_position(self, pos: QPointF) -> None:
        radius = max(1.0, min(self.width(), self.height()) * 0.42)
        dx = (pos.x() - self.width() * 0.5) / radius
        dy = (pos.y() - self.height() * 0.5) / radius
        self._yaw, self._pitch = pointer_to_gaze_angles(dx, dy)
        self.update()
        self.angles_changed.emit(self._yaw, self._pitch)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            self._apply_position(event.position())
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._pressed:
            self._apply_position(event.position())
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = False
            event.accept()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        bg = QColor("#11151e") if self._dark else QColor("#f5f7fb")
        line = QColor("#31394a") if self._dark else QColor("#c8d0df")
        accent = QColor("#ff4d8d")
        text = QColor("#8b95aa") if self._dark else QColor("#677189")
        painter.fillRect(self.rect(), bg)

        cx = self.width() * 0.5
        cy = self.height() * 0.5
        radius = max(1.0, min(self.width(), self.height()) * 0.42)
        painter.setPen(QPen(line, 1))
        painter.drawEllipse(QPointF(cx, cy), radius, radius)
        painter.drawEllipse(QPointF(cx, cy), radius * 0.5, radius * 0.5)
        painter.drawLine(int(cx - radius), int(cy), int(cx + radius), int(cy))
        painter.drawLine(int(cx), int(cy - radius), int(cx), int(cy + radius))

        px = cx + (self._yaw / MAX_EYE_YAW_DEG) * radius
        py = cy + (self._pitch / MAX_EYE_PITCH_DEG) * radius
        painter.setPen(QPen(accent, 2))
        painter.drawLine(QPointF(cx, cy), QPointF(px, py))
        painter.setBrush(accent)
        painter.drawEllipse(QPointF(px, py), 7.0, 7.0)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawLine(int(px - 12), int(py), int(px + 12), int(py))
        painter.drawLine(int(px), int(py - 12), int(px), int(py + 12))


class GazePreview(QWidget):
    """Live crop of the model already loaded by the main stage."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(300, 230)
        self._image: Optional[QImage] = None
        self._crop: QRectF = QRectF()
        self._dark = True
        self._message = "Loading stage model…"

    def set_palette_dark(self, dark: bool) -> None:
        self._dark = bool(dark)
        self.update()

    def set_message(self, message: str) -> None:
        self._message = str(message)
        self.update()

    def set_frame(self, image: Optional[QImage], joints: dict) -> None:
        self._image = image if image is not None and not image.isNull() else None
        self._crop = (
            QRectF(0, 0, self._image.width(), self._image.height())
            if self._image is not None
            else QRectF()
        )
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        bg = QColor("#11151e") if self._dark else QColor("#f5f7fb")
        line = QColor("#31394a") if self._dark else QColor("#c8d0df")
        text = QColor("#8b95aa") if self._dark else QColor("#677189")
        painter.fillRect(self.rect(), bg)

        viewport = QRectF(6, 6, self.width() - 12, self.height() - 12)
        painter.setPen(QPen(line, 1))
        painter.drawRoundedRect(viewport, 10, 10)
        if self._image is None or self._crop.isEmpty():
            painter.setPen(text)
            painter.drawText(
                viewport.adjusted(18, 18, -18, -18),
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                self._message,
            )
            return

        painter.save()
        path = QPainterPath()
        path.addRoundedRect(viewport, 10, 10)
        painter.setClipPath(path)
        image_ratio = self._image.width() / max(1.0, float(self._image.height()))
        viewport_ratio = viewport.width() / max(1.0, float(viewport.height()))
        if image_ratio > viewport_ratio:
            target_height = viewport.width() / image_ratio
            target = QRectF(
                viewport.left(),
                viewport.center().y() - target_height * 0.5,
                viewport.width(),
                target_height,
            )
        else:
            target_width = viewport.height() * image_ratio
            target = QRectF(
                viewport.center().x() - target_width * 0.5,
                viewport.top(),
                target_width,
                viewport.height(),
            )
        painter.drawImage(target, self._image, self._crop)
        painter.restore()

        badge = QRectF(18, self.height() - 34, min(250.0, self.width() - 36), 20)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(10, 13, 19, 180))
        painter.drawRoundedRect(badge, 5, 5)
        painter.setPen(QColor("#f1f5ff"))
        painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, self._message)


class GazeStudioWindow(QDialog):
    geometry_saved = pyqtSignal(str)

    def __init__(
        self,
        controller,
        geometry: str = "760x720",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.controller = controller
        self._t = controller.tr
        self._updating = False
        self.setObjectName("GazeStudio")
        self.setStyleSheet(build_stylesheet(resolve_palette(controller.settings.ui.theme)))
        self.resize(*self._parse_geometry(geometry))

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(9)
        self.header_label = QLabel()
        self.header_label.setObjectName("Header")
        root.addWidget(self.header_label)

        self.caps_frame = QFrame()
        self.caps_frame.setObjectName("Card")
        self.caps_frame.setFixedHeight(76)
        caps_layout = QVBoxLayout(self.caps_frame)
        caps_layout.setContentsMargins(10, 8, 10, 8)
        caps_layout.setSpacing(4)
        self.caps_label = QLabel()
        self.caps_label.setWordWrap(True)
        self.caps_label.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self.tracking_label = QLabel()
        self.tracking_label.setObjectName("Secondary")
        self.tracking_label.setWordWrap(True)
        caps_layout.addWidget(self.caps_label)
        caps_layout.addWidget(self.tracking_label)
        root.addWidget(self.caps_frame)

        preview_row = QHBoxLayout()
        self.preview = GazePreview()
        preview_row.addWidget(self.preview, 3)
        self.pad = GazePad()
        self.pad.angles_changed.connect(self._on_pad_changed)
        preview_row.addWidget(self.pad, 2)
        root.addLayout(preview_row, 1)

        preview_range = QVBoxLayout()
        yaw_limit_row = QHBoxLayout()
        self.preview_yaw_limit_label = QLabel()
        self.preview_yaw_limit_slider = QSlider(Qt.Orientation.Horizontal)
        self.preview_yaw_limit_slider.setRange(10, 600)
        self.preview_yaw_limit_slider.setSingleStep(1)
        self.preview_yaw_limit_slider.setPageStep(10)
        self.preview_yaw_limit_slider.setValue(
            round(float(controller.settings.gaze.preview_yaw_limit_deg) * 10)
        )
        self.preview_yaw_limit_value = QLabel()
        self.preview_yaw_limit_slider.valueChanged.connect(
            self._on_preview_limit_changed
        )
        yaw_limit_row.addWidget(self.preview_yaw_limit_label)
        yaw_limit_row.addWidget(self.preview_yaw_limit_slider, 1)
        yaw_limit_row.addWidget(self.preview_yaw_limit_value)

        pitch_limit_row = QHBoxLayout()
        self.preview_pitch_limit_label = QLabel()
        self.preview_pitch_limit_slider = QSlider(Qt.Orientation.Horizontal)
        self.preview_pitch_limit_slider.setRange(10, 600)
        self.preview_pitch_limit_slider.setSingleStep(1)
        self.preview_pitch_limit_slider.setPageStep(10)
        self.preview_pitch_limit_slider.setValue(
            round(float(controller.settings.gaze.preview_pitch_limit_deg) * 10)
        )
        self.preview_pitch_limit_value = QLabel()
        self.preview_pitch_limit_slider.valueChanged.connect(
            self._on_preview_limit_changed
        )
        pitch_limit_row.addWidget(self.preview_pitch_limit_label)
        pitch_limit_row.addWidget(self.preview_pitch_limit_slider, 1)
        pitch_limit_row.addWidget(self.preview_pitch_limit_value)

        preview_range.addLayout(yaw_limit_row)
        preview_range.addLayout(pitch_limit_row)
        root.addLayout(preview_range)
        self._update_preview_limit_labels()

        self.yaw_label = QLabel()
        self.yaw_slider = QSlider(Qt.Orientation.Horizontal)
        self.yaw_slider.setRange(
            int(-MAX_EYE_YAW_DEG * 10),
            int(MAX_EYE_YAW_DEG * 10),
        )
        self.yaw_slider.valueChanged.connect(self._on_yaw_slider)
        root.addWidget(self.yaw_label)
        root.addWidget(self.yaw_slider)

        self.pitch_label = QLabel()
        self.pitch_slider = QSlider(Qt.Orientation.Horizontal)
        self.pitch_slider.setRange(
            int(-MAX_EYE_PITCH_DEG * 10),
            int(MAX_EYE_PITCH_DEG * 10),
        )
        self.pitch_slider.valueChanged.connect(self._on_pitch_slider)
        root.addWidget(self.pitch_label)
        root.addWidget(self.pitch_slider)

        options = QHBoxLayout()
        self.lock_button = QPushButton()
        self.lock_button.setObjectName("Primary")
        self.lock_button.setCheckable(True)
        self.lock_button.toggled.connect(self._on_lock_toggled)
        self.force_check = QCheckBox()
        self.force_check.toggled.connect(self._on_force_toggled)
        self.center_button = QPushButton()
        self.center_button.clicked.connect(self._center)
        options.addWidget(self.lock_button)
        options.addWidget(self.force_check)
        options.addStretch(1)
        options.addWidget(self.center_button)
        root.addLayout(options)

        self.lume_check = QCheckBox()
        self.lume_check.toggled.connect(self._on_lume_toggled)
        root.addWidget(self.lume_check)

        self.warning_label = QLabel()
        self.warning_label.setWordWrap(True)
        self.warning_label.setObjectName("Secondary")
        self.warning_label.setFixedHeight(58)
        self.warning_label.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
        )
        self.warning_label.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        root.addWidget(self.warning_label)

        controller.gaze_changed.connect(self._on_gaze_changed)
        controller.gaze_frame_ready.connect(self._on_preview_frame)
        controller.language_changed.connect(self.retranslate_ui)
        state = controller.gaze.state
        self._updating = True
        try:
            self.force_check.setChecked(bool(controller.settings.gaze.force_override))
            self.lume_check.setChecked(bool(controller.settings.gaze.lume_optic))
        finally:
            self._updating = False
        dark = resolve_palette(controller.settings.ui.theme).is_dark
        self.pad.set_palette_dark(dark)
        self.preview.set_palette_dark(dark)
        self.preview_timer = QTimer(self)
        self.preview_timer.setInterval(125)
        self.preview_timer.timeout.connect(self._request_preview)
        self.preview_timer.start()
        self.detection_timer = QTimer(self)
        self.detection_timer.setInterval(500)
        self.detection_timer.timeout.connect(self._poll_detection)
        self.detection_timer.start()
        self._set_angles(state.yaw_deg, state.pitch_deg, emit=False)
        self._on_gaze_changed(state)
        self.retranslate_ui()

    @staticmethod
    def _parse_geometry(value: str) -> tuple[int, int]:
        try:
            width, height, *_ = [
                int(part) for part in str(value).replace("+", "x").split("x")
            ]
            return max(700, width), max(680, height)
        except Exception:
            return 760, 720

    def _set_angles(self, yaw: float, pitch: float, *, emit: bool) -> None:
        yaw, pitch = clamp_gaze_angles(yaw, pitch)
        self._updating = True
        try:
            self.pad.set_angles(yaw, pitch)
            self.yaw_slider.setValue(int(round(yaw * 10)))
            self.pitch_slider.setValue(int(round(pitch * 10)))
        finally:
            self._updating = False
        if emit:
            self.controller.set_eye_look(yaw, pitch)
        self._update_angle_labels()
        self._request_preview()

    def _on_pad_changed(self, yaw: float, pitch: float) -> None:
        if self._updating:
            return
        self._set_angles(yaw, pitch, emit=True)

    def _on_yaw_slider(self, value: int) -> None:
        if self._updating:
            return
        yaw = value / 10.0
        _, pitch = self.pad.angles()
        self._set_angles(yaw, pitch, emit=True)

    def _on_pitch_slider(self, value: int) -> None:
        if self._updating:
            return
        yaw, _ = self.pad.angles()
        self._set_angles(yaw, value / 10.0, emit=True)

    def _update_angle_labels(self) -> None:
        yaw, pitch = self.pad.angles()
        self.yaw_label.setText(
            self._t("eye_win.yaw_fmt", "Yaw {value:+.1f}°", value=yaw)
        )
        self.pitch_label.setText(
            self._t("eye_win.pitch_fmt", "Pitch {value:+.1f}°", value=pitch)
        )

    def _confirm(self, report: GazeSafetyReport) -> bool:
        if report.blocked:
            QMessageBox.warning(
                self,
                self._t("gaze.warning_title", "Eye Gaze Lock"),
                "\n".join(report.messages),
            )
            return False
        if not report.confirmation_required:
            return True
        result = QMessageBox.question(
            self,
            self._t("gaze.confirm_title", "Confirm eye gaze takeover"),
            "\n\n".join(report.messages)
            + "\n\n"
            + self._t(
                "gaze.confirm_continue",
                "Continue for this avatar in the current session?",
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return result == QMessageBox.StandardButton.Yes

    def _on_lock_toggled(self, checked: bool) -> None:
        if self._updating:
            return
        if not checked:
            self.controller.set_gaze_lock(False)
            self._update_lock_text(False)
            return
        force = self.force_check.isChecked()
        report = self.controller.gaze_safety(force)
        if not self._confirm(report):
            self._updating = True
            self.lock_button.setChecked(False)
            self._updating = False
            self._update_lock_text(False)
            return
        applied = self.controller.set_gaze_lock(
            True,
            force_override=force,
            allow_unsafe=True,
        )
        if applied.blocked:
            self._confirm(applied)
            self._updating = True
            self.lock_button.setChecked(False)
            self._updating = False
        self._update_lock_text(self.controller.gaze.state.locked)

    def _on_force_toggled(self, checked: bool) -> None:
        if self._updating:
            return
        if self.controller.gaze.state.locked:
            if not checked:
                self.controller.set_gaze_force_override(False, allow_unsafe=True)
                self._refresh_warning()
                return
            report = self.controller.gaze_safety(checked)
            if not self._confirm(report):
                self._updating = True
                self.force_check.setChecked(not checked)
                self._updating = False
                return
            applied = self.controller.set_gaze_force_override(
                checked,
                allow_unsafe=True,
            )
            if applied.blocked:
                self._confirm(applied)
                self._updating = True
                self.force_check.setChecked(False)
                self._updating = False
        else:
            self.controller.settings.gaze.force_override = bool(checked)
        self._refresh_warning()

    def _on_lume_toggled(self, checked: bool) -> None:
        if self._updating:
            return
        self.controller.set_gaze_lume_optic(checked)
        self._refresh_warning()

    def _center(self) -> None:
        self.controller.center_gaze()
        self._set_angles(0.0, 0.0, emit=False)

    def _request_preview(self) -> None:
        if not self.isVisible():
            return
        source_width = max(1, self.preview.width())
        source_height = max(1, self.preview.height())
        scale = min(
            2.0,
            640.0 / source_width,
            720.0 / source_height,
        )
        width = max(160, round(source_width * scale))
        height = max(120, round(source_height * scale))
        self.controller.request_gaze_preview(width, height)

    def _on_preview_limit_changed(self, _value: int) -> None:
        self.controller.settings.gaze.preview_yaw_limit_deg = float(
            self.preview_yaw_limit_slider.value() / 10.0
        )
        self.controller.settings.gaze.preview_pitch_limit_deg = float(
            self.preview_pitch_limit_slider.value() / 10.0
        )
        self._update_preview_limit_labels()
        self._request_preview()

    def _update_preview_limit_labels(self) -> None:
        self.preview_yaw_limit_value.setText(
            f"{self.preview_yaw_limit_slider.value() / 10.0:.1f}°"
        )
        self.preview_pitch_limit_value.setText(
            f"{self.preview_pitch_limit_slider.value() / 10.0:.1f}°"
        )

    def _on_preview_frame(self, image, joints) -> None:
        self.preview.set_frame(image, joints)

    def _poll_detection(self) -> None:
        if not self.isVisible() or self.controller.gaze.state.capabilities_known:
            return
        self._refresh_caps()
        self._refresh_warning()

    def _on_gaze_changed(self, _state) -> None:
        state = self.controller.gaze.state
        self._updating = True
        try:
            self.lock_button.setChecked(bool(state.locked))
            self.force_check.setChecked(bool(state.force_override))
            self.lume_check.setChecked(bool(state.lume_optic))
        finally:
            self._updating = False
        self._set_angles(state.yaw_deg, state.pitch_deg, emit=False)
        self._update_lock_text(bool(state.locked))
        self._refresh_caps()
        self._refresh_warning()

    def _refresh_caps(self) -> None:
        state = self.controller.gaze.state
        caps = GazeCapability(state.capabilities)
        enabled = []
        if caps & GazeCapability.EYE_BONES:
            enabled.append(self._t("gaze.cap.eye_bones", "Eye bones"))
        if caps & GazeCapability.FACE_EMO:
            enabled.append("FaceEmo")
        if caps & GazeCapability.FACE_EMO_EYE_ANIMATION:
            enabled.append(
                self._t("gaze.cap.faceemo_animation", "FaceEmo eye animation")
            )
        if caps & GazeCapability.FACE_TRACKING:
            enabled.append("Face Tracking")
        if caps & GazeCapability.EYE_LOOK_SHAPES:
            enabled.append(self._t("gaze.cap.eye_shapes", "EyeLook blendshapes"))
        if caps & GazeCapability.EYE_LOOK_FORWARDING:
            enabled.append(self._t("gaze.cap.forwarding", "EyeLook forwarding"))
        if caps & GazeCapability.FORCE_LAYER:
            enabled.append(self._t("gaze.cap.force_layer", "Expression override"))
        if caps & GazeCapability.MMD_LAYER_CONTROL:
            enabled.append(self._t("gaze.cap.mmd", "MMD-safe layer"))
        if caps & GazeCapability.LUME_OPTIC:
            enabled.append("Lume Optic")

        if not state.capabilities_known:
            wait_seconds = self.controller.gaze.capability_wait_seconds()
            if wait_seconds < 6.0:
                self.caps_label.setText(
                    self._t(
                        "gaze.caps_detecting",
                        "Detecting avatar eye capabilities…",
                    )
                )
            else:
                self.caps_label.setText(
                    self._t(
                        "gaze.caps_unknown",
                        "Capability metadata unavailable. Update and rebuild the APC prefab.",
                    )
                )
        else:
            self.caps_label.setText(
                self._t(
                    "gaze.caps_summary",
                    "Detected: {caps}",
                    caps=" · ".join(enabled) if enabled else self._t("gaze.caps_none", "None"),
                )
            )
        tracking = []
        if state.user_eye_tracking:
            tracking.append("UserEyeTracking")
        if state.user_face_tracking:
            tracking.append("UserFaceTracking")
        if state.full_face_tracking:
            tracking.append("AvatarFullFaceTracking")
        self.tracking_label.setText(
            self._t(
                "gaze.tracking_summary",
                "Live tracking: {tracking} · local output port {port}",
                tracking=" · ".join(tracking) if tracking else self._t("gaze.tracking_off", "Off"),
                port=self.controller.settings.osc.output_port,
            )
        )

    def _refresh_warning(self) -> None:
        if (
            not self.controller.gaze.state.capabilities_known
            and self.controller.gaze.capability_wait_seconds() < 6.0
        ):
            self.warning_label.setText(
                self._t(
                    "gaze.detect_wait",
                    "Probing the APC prefab over OSC. This usually takes under a second.",
                )
            )
            return
        report = self.controller.gaze_safety(self.force_check.isChecked())
        messages = list(report.messages)
        caps = GazeCapability(self.controller.gaze.state.capabilities)
        if self.lume_check.isChecked() and not (
            caps & GazeCapability.EYE_LOOK_SHAPES
        ):
            messages.append(
                self._t(
                    "gaze.lume_unavailable",
                    "Lume Optic is enabled, but this avatar has no complete EyeLook shape route.",
                )
            )
        warning_text = "\n".join(messages)
        if not messages:
            warning_text = (
                self._t(
                    "gaze.hint",
                    "Lock sends native Eye Look continuously. Unlock immediately returns "
                    "the prefab override weight to zero; VRChat's native gaze timeout may "
                    "take up to 10 seconds when no override layer is installed.",
                )
            )
        self.warning_label.setText(warning_text)
        self.warning_label.setToolTip(warning_text)

    def _update_lock_text(self, locked: bool) -> None:
        self.lock_button.setText(
            self._t("gaze.unlock", "Unlock gaze")
            if locked
            else self._t("gaze.lock", "Lock gaze")
        )

    def retranslate_ui(self, _language: str = "") -> None:
        self.setWindowTitle(
            self._t("gaze.window_title", "APC · Gaze Control")
        )
        self.header_label.setText(
            self._t("gaze.header", "Gaze Control · native OSC + optional expression override")
        )
        self.force_check.setText(
            self._t("gaze.force", "Expression-safe override")
        )
        self.lume_check.setText(
            self._t("gaze.lume", "Lume Optic control (developer)")
        )
        lume_tip = self._t(
            "gaze.lume_tip",
            "Local-only test switch. It activates APC's shape-only Lume Optic layer while gaze is locked.",
        )
        self.lume_check.setToolTip(lume_tip)
        self.preview_yaw_limit_label.setText(
            self._t("gaze.preview_yaw_limit", "Game Yaw")
        )
        self.preview_pitch_limit_label.setText(
            self._t("gaze.preview_pitch_limit", "Game Pitch")
        )
        preview_tip = self._t(
            "gaze.preview_range_tip",
            "Match these to the avatar's VRChat Eye Look rotation angles.",
        )
        self.preview_yaw_limit_slider.setToolTip(preview_tip)
        self.preview_pitch_limit_slider.setToolTip(preview_tip)
        self._update_preview_limit_labels()
        self.preview.set_message(
            self._t("gaze.preview_front", "Stage model · locked front view")
        )
        self.center_button.setText(self._t("v4.eye.center", "Center"))
        self._update_angle_labels()
        self._update_lock_text(self.controller.gaze.state.locked)
        self._refresh_caps()
        self._refresh_warning()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._request_preview()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.preview_timer.stop()
        self.detection_timer.stop()
        self.controller.set_gaze_lock(False)
        self.controller.persist_gaze_settings()
        self.geometry_saved.emit(f"{self.width()}x{self.height()}")
        super().closeEvent(event)
