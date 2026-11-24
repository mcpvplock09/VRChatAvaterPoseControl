"""Placeholder Face Studio window for future eye and expression controls."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QDialog, QLabel, QVBoxLayout, QWidget

from minito_oscpose.ui.theme import build_stylesheet, resolve_palette


class FaceStudioWindow(QDialog):
    geometry_saved = pyqtSignal(str)

    def __init__(
        self,
        controller,
        geometry: str = "520x420",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.controller = controller
        self._t = controller.tr
        self.setStyleSheet(build_stylesheet(resolve_palette(controller.settings.ui.theme)))
        try:
            width, height, *_ = [
                int(part) for part in str(geometry).replace("+", "x").split("x")
            ]
            self.resize(max(420, width), max(360, height))
        except Exception:
            self.resize(520, 420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 26, 28, 26)
        layout.setSpacing(10)
        self.title_label = QLabel()
        self.title_label.setObjectName("Header")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.setStyleSheet("font-size: 20px; font-weight: 800;")
        layout.addWidget(self.title_label)
        self.coming_label = QLabel()
        self.coming_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.coming_label.setStyleSheet("color: #ff4d8d; font-weight: 700;")
        layout.addWidget(self.coming_label)
        self.feature_labels = [QLabel() for _ in range(4)]
        for label in self.feature_labels:
            label.setObjectName("Secondary")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(label)
        layout.addStretch(1)
        controller.language_changed.connect(self.retranslate_ui)
        self.retranslate_ui()

    def retranslate_ui(self, _language: str = "") -> None:
        self.setWindowTitle(
            self._t("v4.face_studio.window_title", "Minito_OSCPOSE // Face Studio")
        )
        self.title_label.setText(
            self._t("v4.face_studio.title", "Face Studio")
        )
        self.coming_label.setText(
            self._t("v4.face_studio.coming_soon", "Coming Soon")
        )
        labels = (
            ("v4.face_studio.eye_look", "Eye Look"),
            ("v4.face_studio.face_emo", "FaceEmo parameters"),
            ("v4.face_studio.expressions", "Expressions"),
            ("v4.face_studio.lip_sync", "Lip sync"),
        )
        for widget, (key, default) in zip(self.feature_labels, labels):
            widget.setText("• " + self._t(key, default))

    def closeEvent(self, event) -> None:  # noqa: N802
        self.geometry_saved.emit(f"{self.width()}x{self.height()}")
        super().closeEvent(event)
