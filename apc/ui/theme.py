"""Stage-first workspace theme tokens."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    name: str
    is_dark: bool
    window: str
    panel: str
    card: str
    border: str
    text: str
    secondary: str
    mint: str
    pink: str
    error: str
    warn: str


DARK = Palette(
    "dark", True, "#17191f", "#21242c", "#2a2e38", "#3a4050",
    "#eef1f6", "#a3abb9", "#00e5a3", "#ff4d8d", "#ff5c5c", "#ffb454",
)

LIGHT = Palette(
    "light", False, "#eef1f6", "#ffffff", "#f4f6fa", "#c8d0de",
    "#1a1e27", "#596274", "#00a877", "#e13474", "#d84a4a", "#c27b22",
)


def resolve_palette(mode: str) -> Palette:
    return LIGHT if mode == "light" else DARK


def build_stylesheet(palette: Palette) -> str:
    p = palette
    checked_text = "#07120e" if p.is_dark else "#ffffff"
    return f"""
QMainWindow, QDialog {{ background: {p.window}; }}
QWidget {{
    color: {p.text};
    font-family: "Microsoft JhengHei UI", "Noto Sans TC", "Segoe UI";
    font-size: 12px;
}}
QFrame#Panel {{
    background: {p.panel};
    border: 1px solid {p.border};
    border-radius: 9px;
}}
QFrame#WorkbenchBar {{
    background: transparent;
    border: none;
}}
QFrame#WorkbenchDrawer {{
    background: {p.panel};
    border: 1px solid {p.mint};
    border-radius: 10px;
}}
QFrame#WorkbenchDrawer QTabWidget::pane {{
    background: {p.panel};
    border: 1px solid {p.border};
    border-radius: 8px;
}}
QPushButton#WorkbenchToggle {{
    color: {p.mint};
    border-color: {p.mint};
    font-weight: 700;
}}
QPushButton#WorkbenchToggle:hover {{
    background: {p.card};
}}
QFrame#Card {{
    background: {p.card};
    border: 1px solid {p.border};
    border-radius: 10px;
}}
QFrame#StageToolbar {{
    background: {p.card};
    border: none;
    border-bottom: 1px solid {p.border};
    border-top-left-radius: 9px;
    border-top-right-radius: 9px;
}}
QFrame#StageToolbar QPushButton {{
    padding: 4px 8px;
    min-height: 17px;
}}
QFrame#StageToolbar QComboBox {{
    padding: 3px 7px;
    min-height: 18px;
}}
QFrame#LibraryWorkspace {{
    background: {p.panel};
    border: 1px solid {p.border};
    border-radius: 10px;
}}
QFrame#LibraryColumn {{
    background: {p.window};
    border: 1px solid {p.border};
    border-radius: 8px;
}}
QSplitter::handle {{
    background: transparent;
}}
QSplitter::handle:horizontal {{
    width: 6px;
}}
QSplitter::handle:vertical {{
    height: 6px;
}}
QSplitter::handle:hover {{
    background: {p.mint};
}}
QLabel#Header {{
    font-size: 15px;
    font-weight: 700;
    color: {p.text};
}}
QLabel#SectionTitle {{
    font-size: 13px;
    font-weight: 700;
    color: {p.text};
}}
QLabel#Secondary {{
    color: {p.secondary};
}}
QLabel#ChannelLabel {{
    color: {p.text};
    font-size: 11px;
}}
QLabel#Badge, QLabel#ColumnBadge {{
    color: {p.mint};
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1px;
}}
QLabel#BrandChip {{
    color: {checked_text};
    background: {p.mint};
    border: 1px solid {p.mint};
    border-radius: 7px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 800;
}}
QLabel#SubtleBadge {{
    color: {p.secondary};
    background: {p.card};
    border: 1px solid {p.border};
    border-radius: 8px;
    padding: 1px 7px;
    font-size: 10px;
}}
QLabel#HeaderChip {{
    color: {p.mint};
    background: {p.card};
    border: 1px solid {p.mint};
    border-radius: 11px;
    padding: 3px 9px;
    font-size: 10px;
    font-weight: 700;
}}
QLabel#CoverageBanner {{
    background: {p.card};
    border: 1px solid {p.border};
    border-radius: 8px;
    padding: 6px 9px;
    color: {p.secondary};
}}
QLabel#CoverageBanner[coverageState="safe"] {{
    border-color: {p.mint};
    color: {p.mint};
}}
QLabel#CoverageBanner[coverageState="incomplete"] {{
    border-color: {p.error};
    color: {p.error};
}}
QLabel#ActivePoseChip {{
    color: {p.text};
    background: {p.card};
    border: 1px solid {p.border};
    border-radius: 7px;
    padding: 4px 9px;
    font-weight: 600;
}}
QLabel#EmptyState {{
    color: {p.secondary};
    padding: 18px;
}}
QPushButton, QToolButton {{
    background: {p.card};
    border: 1px solid {p.border};
    border-radius: 6px;
    padding: 5px 10px;
    min-height: 18px;
}}
QPushButton:hover, QToolButton:hover {{
    border-color: {p.mint};
    color: {p.text};
}}
QPushButton:pressed, QToolButton:pressed {{
    background: {p.panel};
}}
QPushButton:disabled, QToolButton:disabled {{
    background: {p.panel};
    color: {p.secondary};
    border-color: {p.border};
}}
QPushButton:checked, QPushButton#Primary {{
    background: {p.mint};
    color: {checked_text};
    border-color: {p.mint};
    font-weight: 700;
}}
QPushButton#Primary:disabled {{
    background: {p.card};
    color: {p.secondary};
    border-color: {p.border};
}}
QPushButton[role="accent"]:checked {{
    background: {p.pink};
    color: #ffffff;
    border-color: {p.pink};
    font-weight: 700;
}}
QPushButton#Accent {{
    background: {p.pink};
    color: #ffffff;
    border-color: {p.pink};
    font-weight: 700;
}}
QToolButton#CompactButton {{
    min-width: 22px;
    max-width: 54px;
    padding: 4px 7px;
}}
QToolButton:checked#CompactButton {{
    color: {p.mint};
    border-color: {p.mint};
}}
QFrame#SegmentGroup {{
    background: {p.window};
    border: 1px solid {p.border};
    border-radius: 7px;
}}
QToolButton#SegmentButton, QToolButton#SourceTab {{
    background: transparent;
    border: none;
    border-radius: 5px;
    padding: 4px 8px;
    color: {p.secondary};
}}
QToolButton#SegmentButton:hover, QToolButton#SourceTab:hover {{
    background: {p.card};
    color: {p.text};
}}
QToolButton#SegmentButton:checked, QToolButton#SourceTab:checked {{
    background: {p.mint};
    color: {checked_text};
    font-weight: 700;
}}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {p.card};
    border: 1px solid {p.border};
    border-radius: 6px;
    padding: 5px 8px;
    min-height: 19px;
    selection-background-color: {p.pink};
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border-color: {p.mint};
}}
QComboBox::drop-down {{
    border: none;
    width: 20px;
}}
QComboBox QAbstractItemView {{
    background: {p.card};
    color: {p.text};
    border: 1px solid {p.border};
    selection-background-color: {p.pink};
}}
QListView, QListWidget, QTreeWidget, QTableView {{
    background: transparent;
    alternate-background-color: {p.card};
    border: none;
    outline: none;
}}
QScrollArea {{
    background: transparent;
    border: none;
}}
QScrollArea > QWidget > QWidget {{
    background: transparent;
}}
QListView::item, QListWidget::item {{
    background: transparent;
}}
QCheckBox#PillCheck {{
    color: {p.secondary};
    background: {p.card};
    border: 1px solid {p.border};
    border-radius: 7px;
    padding: 3px 8px;
    spacing: 5px;
}}
QCheckBox#PillCheck::indicator {{
    width: 9px;
    height: 9px;
    border-radius: 4px;
    border: 1px solid {p.border};
    background: {p.window};
}}
QCheckBox#PillCheck::indicator:checked {{
    background: {p.mint};
    border-color: {p.mint};
}}
QSlider::groove:horizontal {{
    height: 5px;
    background: {p.card};
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {p.mint};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    width: 13px;
    margin: -5px 0;
    border-radius: 6px;
    background: {p.mint};
    border: 1px solid {p.mint};
}}
QTabWidget::pane {{
    border: 1px solid {p.border};
    border-radius: 8px;
    background: {p.panel};
    top: -1px;
}}
QTabBar::tab {{
    background: {p.card};
    color: {p.secondary};
    padding: 6px 14px;
    border: 1px solid {p.border};
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
}}
QTabBar::tab:selected {{
    background: {p.panel};
    color: {p.mint};
    font-weight: 700;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {p.border};
    border-radius: 4px;
    min-height: 26px;
}}
QScrollBar::handle:vertical:hover {{
    background: {p.mint};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
    height: 0;
}}
QStatusBar {{
    background: {p.panel};
    color: {p.secondary};
    border-top: 1px solid {p.border};
}}
QStatusBar::item {{
    border: none;
}}
QToolTip {{
    background: {p.card};
    color: {p.text};
    border: 1px solid {p.mint};
    padding: 5px;
}}
"""

