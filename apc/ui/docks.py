"""Bottom workbench dock pages."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from apc.core.models import MUSCLE_TABLE


class WorkbenchDock(QTabWidget):
    stream_toggled = pyqtSignal(bool)
    mirror_toggled = pyqtSignal(bool)
    target_changed = pyqtSignal(str, int)
    offset_changed = pyqtSignal(int, float)
    offsets_reset = pyqtSignal()
    cache_cleared = pyqtSignal()
    settings_changed = pyqtSignal(dict)
    play_requested = pyqtSignal()
    pause_requested = pyqtSignal()
    stop_requested = pyqtSignal()
    loop_changed = pyqtSignal(bool)
    speed_changed = pyqtSignal(float)

    def __init__(self, translator=None, settings=None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.translator = translator
        self.settings = settings
        self._form_labels = {}
        self.setUsesScrollButtons(True)
        self.tabBar().setExpanding(False)
        self.tabBar().setElideMode(Qt.TextElideMode.ElideRight)
        self._playback = self._build_playback()
        self._tuning = self._scroll_page(self._build_tuning())
        self._library = self._scroll_page(self._build_library())
        self._settings = self._scroll_page(self._build_settings())
        self.addTab(self._playback, "")
        self.addTab(self._tuning, "")
        self.addTab(self._library, "")
        self.addTab(self._settings, "")
        self.retranslate_ui()
        if settings is not None:
            self._select_data(self.theme_combo, settings.ui.theme)
            self._select_data(self.language_combo, settings.ui.language)
            self._select_data(self.quality_combo, settings.stage.resolution)
            self._select_data(self.cap_combo, settings.stage.quality_cap)
            self.fps_spin.setValue(settings.stage.target_fps)
            self.sensitivity_spin.setValue(settings.stage.tuning_sensitivity)
            self.live_check.setChecked(settings.stage.live_3d)
            self.gizmo_check.setChecked(settings.stage.gizmo)
        if self.count() > 0:
            self.removeTab(0)

    @staticmethod
    def _select_data(combo: QComboBox, value: str) -> None:
        index = combo.findData(value)
        if index >= 0:
            combo.setCurrentIndex(index)

    def _t(self, key: str, default: str, **kwargs: object) -> str:
        if self.translator is None:
            try:
                return default.format(**kwargs) if kwargs else default
            except Exception:
                return default
        return self.translator.tr(key, default, **kwargs)

    def _panel(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        return panel, layout

    def _scroll_page(self, panel: QWidget) -> QScrollArea:
        panel.setMinimumWidth(560)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setWidget(panel)
        return scroll

    def _add_form_label(self, form: QFormLayout, field: QWidget, key: str):
        label = QLabel()
        form.addRow(label, field)
        self._form_labels[key] = label
        return label

    def _build_playback(self) -> QWidget:
        panel, layout = self._panel()
        transport = QHBoxLayout()
        self.play_button = QPushButton()
        self.pause_button = QPushButton()
        self.stop_button = QPushButton()
        self.play_button.clicked.connect(self.play_requested)
        self.pause_button.clicked.connect(self.pause_requested)
        self.stop_button.clicked.connect(self.stop_requested)
        transport.addWidget(self.play_button)
        transport.addWidget(self.pause_button)
        transport.addWidget(self.stop_button)
        layout.addLayout(transport)

        self.loop_check = QCheckBox()
        self.loop_check.setChecked(True)
        self.loop_check.toggled.connect(self.loop_changed)
        self.speed_spin = QDoubleSpinBox()
        self.speed_spin.setRange(0.1, 4.0)
        self.speed_spin.setSingleStep(0.1)
        self.speed_spin.setValue(1.0)
        self.speed_spin.valueChanged.connect(self.speed_changed)
        self.speed_label = QLabel()
        row = QHBoxLayout()
        row.addWidget(self.loop_check)
        row.addWidget(self.speed_label)
        row.addWidget(self.speed_spin)
        layout.addLayout(row)

        self.stream_button = QPushButton()
        self.stream_button.setCheckable(True)
        self.stream_button.toggled.connect(self.stream_toggled)
        self.mirror_button = QPushButton()
        self.mirror_button.setCheckable(True)
        self.mirror_button.toggled.connect(self.mirror_toggled)
        actions = QHBoxLayout()
        actions.addWidget(self.stream_button)
        actions.addWidget(self.mirror_button)
        layout.addLayout(actions)

        form = QFormLayout()
        self.host_edit = QLineEdit("127.0.0.1")
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(9000)
        self.apply_target_button = QPushButton()
        self.apply_target_button.clicked.connect(
            lambda: self.target_changed.emit(self.host_edit.text().strip(), int(self.port_spin.value()))
        )
        self._add_form_label(form, self.host_edit, "v4.playback.host")
        self._add_form_label(form, self.port_spin, "v4.playback.port")
        layout.addLayout(form)
        layout.addWidget(self.apply_target_button)
        layout.addStretch(1)
        return panel

    def _build_tuning(self) -> QWidget:
        panel, layout = self._panel()
        self.tuning_hint = QLabel()
        self.tuning_hint.setObjectName("Secondary")
        layout.addWidget(self.tuning_hint)
        self.channel_label = QLabel()
        layout.addWidget(self.channel_label)
        self.channel_combo = QComboBox()
        for muscle in MUSCLE_TABLE:
            self.channel_combo.addItem(
                f"CH{muscle.channel_id:02d} {muscle.human_name}",
                muscle.channel_id,
            )
        layout.addWidget(self.channel_combo)
        self.tune_slider = QSlider(Qt.Orientation.Horizontal)
        self.tune_slider.setRange(-100, 100)
        self.tune_slider.setValue(0)
        self.tune_slider.valueChanged.connect(self._on_slider)
        layout.addWidget(self.tune_slider)
        self.reset_offsets_button = QPushButton()
        self.reset_offsets_button.clicked.connect(self.offsets_reset)
        layout.addWidget(self.reset_offsets_button)
        layout.addStretch(1)
        return panel

    def _on_slider(self, value: int) -> None:
        channel = int(self.channel_combo.currentData())
        self.offset_changed.emit(channel, value / 100.0)

    def _build_library(self) -> QWidget:
        panel, layout = self._panel()
        row = QHBoxLayout()
        self.root_edit = QLineEdit()
        self.root_edit.setReadOnly(True)
        self.library_label = QLabel()
        row.addWidget(self.library_label)
        row.addWidget(self.root_edit, 1)
        layout.addLayout(row)
        self.cache_label = QLabel()
        self.cache_label.setObjectName("Secondary")
        layout.addWidget(self.cache_label)
        self.clear_cache_button = QPushButton()
        self.clear_cache_button.clicked.connect(self.cache_cleared)
        layout.addWidget(self.clear_cache_button)
        layout.addStretch(1)
        return panel

    def _build_settings(self) -> QWidget:
        panel, layout = self._panel()
        self.theme_combo = QComboBox()
        self.language_combo = QComboBox()
        self.quality_combo = QComboBox()
        self.cap_combo = QComboBox()
        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(15, 120)
        self.fps_spin.setValue(45)
        self.live_check = QCheckBox()
        self.live_check.setChecked(True)
        self.gizmo_check = QCheckBox()
        self.gizmo_check.setChecked(True)
        self.sensitivity_spin = QDoubleSpinBox()
        self.sensitivity_spin.setRange(0.25, 1.5)
        self.sensitivity_spin.setSingleStep(0.05)
        self.sensitivity_spin.setDecimals(2)
        self.sensitivity_spin.setValue(0.5)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        self._add_grid_field(
            grid,
            0,
            0,
            self.theme_combo,
            "v4.settings.theme",
        )
        self._add_grid_field(
            grid,
            0,
            2,
            self.language_combo,
            "v4.settings.language",
        )
        self._add_grid_field(
            grid,
            1,
            0,
            self.quality_combo,
            "v4.settings.quality",
        )
        self._add_grid_field(
            grid,
            1,
            2,
            self.cap_combo,
            "v4.settings.quality_cap",
        )
        self._add_grid_field(
            grid,
            2,
            0,
            self.fps_spin,
            "v4.settings.target_fps",
        )
        self._add_grid_field(
            grid,
            2,
            2,
            self.sensitivity_spin,
            "v4.settings.gizmo_sensitivity",
        )
        switch_row = QHBoxLayout()
        switch_row.setSpacing(16)
        switch_row.addWidget(self.live_check)
        switch_row.addWidget(self.gizmo_check)
        switch_row.addStretch(1)
        grid.addLayout(switch_row, 3, 0, 1, 4)
        layout.addLayout(grid)
        self.apply_settings_button = QPushButton()
        self.apply_settings_button.clicked.connect(self._emit_settings)
        layout.addWidget(self.apply_settings_button)
        layout.addStretch(1)
        self._populate_settings_combos()
        return panel

    def _add_grid_field(
        self,
        grid: QGridLayout,
        row: int,
        column: int,
        field: QWidget,
        key: str,
    ) -> None:
        label = QLabel()
        grid.addWidget(label, row, column)
        grid.addWidget(field, row, column + 1)
        self._form_labels[key] = label
        field.setMinimumWidth(150)

    @staticmethod
    def _set_combo(combo: QComboBox, rows) -> None:
        previous = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        for code, label in rows:
            combo.addItem(label, code)
        if previous is not None:
            index = combo.findData(previous)
            if index >= 0:
                combo.setCurrentIndex(index)
        combo.blockSignals(False)

    def _populate_settings_combos(self) -> None:
        self._set_combo(
            self.theme_combo,
            [
                ("auto", self._t("v4.theme.auto", "Auto")),
                ("dark", self._t("v4.theme.dark", "Dark")),
                ("light", self._t("v4.theme.light", "Light")),
            ],
        )
        languages = [("auto", self._t("v4.settings.language_auto", "Auto"))]
        if self.translator is not None:
            languages.extend(self.translator.available_languages())
        else:
            languages.extend([("en_US", "English"), ("zh_TW", "繁體中文")])
        self._set_combo(self.language_combo, languages)
        self._set_combo(
            self.quality_combo,
            [
                ("auto", self._t("v4.quality.auto", "Auto")),
                ("fixed", self._t("v4.quality.fixed", "Fixed")),
            ],
        )
        self._set_combo(
            self.cap_combo,
            [
                ("fast", "Fast"),
                ("balanced", "Balanced"),
                ("native", "Native"),
                ("ultra_crisp", "Ultra"),
            ],
        )

    def retranslate_ui(self) -> None:
        tab_keys = (
            "v4.dock.tuning",
            "v4.dock.library",
            "v4.dock.settings",
        )
        for index, key in enumerate(tab_keys):
            if index < self.count():
                self.setTabText(
                    index,
                    self._t(
                        key,
                        ("Pose Tuning", "Library & Cache", "Settings")[index],
                    ),
                )
        self.play_button.setText(self._t("v4.playback.play", "Play"))
        self.pause_button.setText(self._t("v4.playback.pause", "Pause"))
        self.stop_button.setText(self._t("v4.playback.stop", "Stop"))
        self.loop_check.setText(self._t("v4.playback.loop", "Loop"))
        self.speed_label.setText(self._t("v4.playback.speed", "Speed"))
        self.stream_button.setText(self._t("v4.playback.enable_stream", "Enable OSC Stream"))
        self.mirror_button.setText(self._t("v4.playback.mirror_pose", "Mirror Pose"))
        self.apply_target_button.setText(self._t("v4.playback.apply_target", "Apply Target"))
        self.tuning_hint.setText(
            self._t(
                "v4.tuning.hint",
                "Drag the pink rings on the stage with the right mouse button to tune.",
            )
        )
        self.channel_label.setText(self._t("v4.tuning.channel", "Channel"))
        self.reset_offsets_button.setText(self._t("v4.tuning.reset", "Reset All Offsets"))
        self.library_label.setText(self._t("v4.library.root_label", "Library"))
        self.cache_label.setText(self._t("v4.library.cache_ready", "Cache: ready"))
        self.clear_cache_button.setText(self._t("v4.library.clear_cache", "Clear Derived Caches"))
        self._form_labels["v4.playback.host"].setText(self._t("v4.playback.host", "OSC host"))
        self._form_labels["v4.playback.port"].setText(self._t("v4.playback.port", "OSC port"))
        for key in (
            "v4.settings.theme",
            "v4.settings.language",
            "v4.settings.quality",
            "v4.settings.quality_cap",
            "v4.settings.target_fps",
            "v4.settings.gizmo_sensitivity",
        ):
            if key in self._form_labels:
                self._form_labels[key].setText(self._t(key, key.rsplit(".", 1)[-1].replace("_", " ").title()))
        self.live_check.setText(self._t("v4.settings.live_3d", "Live 3D stage"))
        self.gizmo_check.setText(self._t("v4.settings.gizmo", "Joint Gizmo"))
        self.apply_settings_button.setText(self._t("v4.settings.apply", "Apply Settings"))
        self._populate_settings_combos()

    def _emit_settings(self) -> None:
        self.settings_changed.emit(
            {
                "theme": self.theme_combo.currentData(),
                "language": self.language_combo.currentData(),
                "resolution": self.quality_combo.currentData(),
                "quality_cap": self.cap_combo.currentData(),
                "target_fps": int(self.fps_spin.value()),
                "tuning_sensitivity": float(self.sensitivity_spin.value()),
                "live_3d": self.live_check.isChecked(),
                "gizmo": self.gizmo_check.isChecked(),
            }
        )

