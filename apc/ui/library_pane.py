"""Graphical pose library with independent category and gallery workspaces."""

from __future__ import annotations

import hashlib
import os
import ctypes
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from PyQt6.QtCore import (
    QAbstractListModel,
    QEvent,
    QModelIndex,
    QObject,
    QRectF,
    QSize,
    QTimer,
    Qt,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QMenu,
    QPushButton,
    QSplitter,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from apc.library.models import CategoryInfo, PoseFileEntry
from apc.library.scanner import ROOT_CATEGORY_LABEL
from apc.paths import get_application_base_dir
from apc.ui.library_types import (
    LibrarySortMode,
    LibraryViewMode,
    resolve_sort_mode,
    resolve_view_mode,
    sort_categories,
    sort_poses,
)
from apc.ui.theme import Palette


THUMBNAIL_SOURCE_SIZE = QSize(180, 136)
CONTENT_ZOOM_MIN = 0.70
CONTENT_ZOOM_MAX = 1.80
CONTENT_ZOOM_STEP = 1.10


@dataclass
class _LibraryRow:
    key: str
    kind: str
    title: str
    subtitle: str
    badge: str
    payload: Any
    modified_ns: int = 0


class LibraryListModel(QAbstractListModel):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._rows: List[_LibraryRow] = []
        self._icons: Dict[str, QIcon] = {}
        self._row_by_key: Optional[Dict[str, int]] = None
        self._row_by_norm_path: Optional[Dict[str, int]] = None

    def set_rows(self, rows: List[_LibraryRow]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self._icons = {}
        self._row_by_key = None
        self._row_by_norm_path = None
        self.endResetModel()

    def row_payload(self, row_index: int) -> Optional[_LibraryRow]:
        if 0 <= row_index < len(self._rows):
            return self._rows[row_index]
        return None

    def _key_index(self) -> Dict[str, int]:
        if self._row_by_key is None:
            index: Dict[str, int] = {}
            for row_index, row in enumerate(self._rows):
                index.setdefault(row.key, row_index)
            self._row_by_key = index
        return self._row_by_key

    def _norm_path_index(self) -> Dict[str, int]:
        if self._row_by_norm_path is None:
            index: Dict[str, int] = {}
            for row_index, row in enumerate(self._rows):
                index.setdefault(_norm_path(row.key), row_index)
            self._row_by_norm_path = index
        return self._row_by_norm_path

    def _emit_row_changed(self, row_index: Optional[int]) -> None:
        if row_index is None:
            return
        index = self.index(row_index)
        self.dataChanged.emit(index, index, [Qt.ItemDataRole.DecorationRole])

    def set_icon(self, key: str, icon: QIcon) -> None:
        self._icons[key] = icon
        self._emit_row_changed(self._key_index().get(key))

    def refresh_key(self, key: str) -> None:
        self._emit_row_changed(self._key_index().get(key))

    def refresh_path(self, path: str) -> None:
        """O(1) single-row refresh keyed by a normalized file path."""
        self._emit_row_changed(self._norm_path_index().get(_norm_path(path)))

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        row = self._rows[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return row.title
        if role == Qt.ItemDataRole.UserRole:
            return row
        if role == Qt.ItemDataRole.ToolTipRole:
            return f"{row.title}\n{row.subtitle}"
        if role == Qt.ItemDataRole.DecorationRole:
            return self._icons.get(row.key)
        return None


class _LibraryListView(QListView):
    zoom_requested = pyqtSignal(float)
    viewport_moved = pyqtSignal()

    def scrollContentsBy(self, dx: int, dy: int) -> None:  # noqa: N802
        super().scrollContentsBy(dx, dy)
        self.viewport_moved.emit()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.viewport_moved.emit()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.viewport_moved.emit()

    def wheelEvent(self, event) -> None:  # noqa: N802
        if self._handle_zoom_wheel(event):
            return
        super().wheelEvent(event)

    def viewportEvent(self, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Wheel and self._handle_zoom_wheel(event):
            return True
        return super().viewportEvent(event)

    def _handle_zoom_wheel(self, event) -> bool:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta = event.angleDelta().y()
            if delta == 0:
                delta = event.pixelDelta().y() * 8
            if delta:
                self.zoom_requested.emit(delta / 120.0)
                event.accept()
                return True
        return False


class _ThumbnailBridge(QObject):
    loaded = pyqtSignal(int, str, bool, object)


# Payload sentinel: the task was dropped (scrolled away / superseded) and the
# thumbnail should stay eligible for a later request instead of being "missing".
_THUMB_SKIPPED = "skipped"


class _ThumbnailTask:
    def __init__(
        self,
        bridge: _ThumbnailBridge,
        generation: int,
        filepath: str,
        is_dark: bool,
        pose_root: str,
        gate: Optional[Callable[[], bool]] = None,
    ) -> None:
        self.bridge = bridge
        self.generation = generation
        self.filepath = filepath
        self.is_dark = is_dark
        self.pose_root = pose_root
        # Called right before expensive work (parsing + rendering). Returning
        # False abandons the task.
        self.gate = gate

    def run(self) -> bool:
        """Resolve one thumbnail. Returns False when the task was skipped."""
        payload = None
        try:
            from apc.rendering import (
                GLOBAL_POSE_THUMB_SERVICE,
                evaluate_anim_representative_channels,
            )

            width = THUMBNAIL_SOURCE_SIZE.width()
            height = THUMBNAIL_SOURCE_SIZE.height()
            image = None
            if os.path.isfile(self.filepath):
                # Cheap tiers first: RAM / SQLite by (mtime, size) identity.
                image = GLOBAL_POSE_THUMB_SERVICE.get_cached_pose_pil_fast(
                    self.filepath,
                    is_dark=self.is_dark,
                    pose_root=self.pose_root,
                    width=width,
                    height=height,
                )
                if image is None:
                    image = GLOBAL_POSE_THUMB_SERVICE.get_pose_pil_if_cached(
                        self.filepath,
                        is_dark=self.is_dark,
                        pose_root=self.pose_root,
                        width=width,
                        height=height,
                    )
                if image is None:
                    sidecar = f"{os.path.splitext(self.filepath)[0]}.preview.png"
                    if os.path.isfile(sidecar):
                        from PIL import Image

                        with Image.open(sidecar) as source:
                            image = source.convert("RGBA").copy()
                if image is None and os.environ.get(
                    "APC_DISABLE_POSE_THUMB_GENERATION",
                    "",
                ) != "1":
                    if self.gate is not None and not self.gate():
                        self.bridge.loaded.emit(
                            self.generation,
                            self.filepath,
                            self.is_dark,
                            _THUMB_SKIPPED,
                        )
                        return False
                    from apc.formats import parse_animation

                    parsed = parse_animation(self.filepath)
                    channels = evaluate_anim_representative_channels(parsed)
                    image = GLOBAL_POSE_THUMB_SERVICE.get_or_create_pose_pil_image(
                        self.filepath,
                        channels,
                        is_dark=self.is_dark,
                        pose_root=self.pose_root,
                        width=width,
                        height=height,
                    )
            if image is not None:
                rgba = image.convert("RGBA")
                data = rgba.tobytes("raw", "RGBA")
                payload = (rgba.width, rgba.height, rgba.width * 4, data)
        except Exception:
            payload = None
        self.bridge.loaded.emit(self.generation, self.filepath, self.is_dark, payload)
        return True


def _norm_path(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


class _LibraryIconProvider(QObject):
    """Icon cache for the library views.

    ``pose_icon`` / ``category_icon`` are called from ``paint()`` and therefore
    never touch the disk, SQLite or an image decoder for poses: a missing
    thumbnail renders a placeholder and is resolved on a single background
    worker. The worker pulls from a priority list that the owning panel
    refreshes on every scroll (visible rows first, then one page of prefetch),
    so rows that were scrolled past are never loaded at all.
    """

    thumbnail_ready = pyqtSignal(str)

    THUMB_BASE_LIMIT = 400
    ICON_CACHE_LIMIT = 520
    WANTED_LIMIT = 240
    EXTRA_LIMIT = 64
    SCROLL_QUIET_SECONDS = 0.15

    def __init__(self, pose_root: str, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.pose_root = pose_root
        # UI-thread owned.
        self._cache: OrderedDict[tuple, QPixmap] = OrderedDict()
        self._keys_by_path: Dict[str, set] = {}
        self._thumb_base: OrderedDict[tuple, QPixmap] = OrderedDict()
        self._missing: set[tuple[str, bool]] = set()
        self._generation = 0
        self._bridge = _ThumbnailBridge(self)
        self._bridge.loaded.connect(self._on_thumbnail_loaded)
        # Shared with the worker (guarded by ``_cond``).
        self._cond = threading.Condition()
        self._wanted: List[tuple[str, bool]] = []
        self._wanted_set: set[tuple[str, bool]] = set()
        self._extra: List[tuple[str, bool]] = []
        self._inflight: set[tuple[str, bool]] = set()
        self._done: set[tuple[str, bool]] = set()
        self._stopping = False
        self._last_scroll = 0.0
        self._thread: Optional[threading.Thread] = None

    # ------------------------------------------------------------------ lifecycle

    def clear(self) -> None:
        self._generation += 1
        self._cache.clear()
        self._keys_by_path.clear()
        self._thumb_base.clear()
        self._missing.clear()
        with self._cond:
            self._wanted = []
            self._wanted_set = set()
            self._extra = []
            self._done.clear()

    def shutdown(self) -> None:
        self._generation += 1
        with self._cond:
            self._stopping = True
            self._wanted = []
            self._wanted_set = set()
            self._extra = []
            self._cond.notify_all()

    def set_pose_root(self, pose_root: str) -> None:
        if os.path.normcase(self.pose_root) == os.path.normcase(pose_root):
            return
        self.pose_root = pose_root
        self.clear()

    # ------------------------------------------------------------------ scheduling

    def note_scroll(self) -> None:
        """Called on every scroll/resize; defers expensive rendering briefly."""
        self._last_scroll = time.monotonic()

    def set_wanted(self, filepaths: List[str], is_dark: bool) -> None:
        """Replace the priority list (highest priority first)."""
        if self._stopping:
            return
        ordered: List[tuple[str, bool]] = []
        seen: set[tuple[str, bool]] = set()
        for path in filepaths[: self.WANTED_LIMIT]:
            key = (_norm_path(path), bool(is_dark))
            if key not in seen:
                seen.add(key)
                ordered.append(key)
        with self._cond:
            self._wanted = ordered
            self._wanted_set = seen
            self._extra = []
            self._ensure_worker_locked()
            self._cond.notify()

    def _request(self, base_key: tuple[str, bool]) -> None:
        """Fallback used by paint() for rows the panel has not announced yet."""
        if self._stopping or base_key in self._missing:
            return
        with self._cond:
            if (
                base_key in self._inflight
                or base_key in self._done
                or base_key in self._wanted_set
                or base_key in self._extra
            ):
                return
            if len(self._extra) >= self.EXTRA_LIMIT:
                self._extra.pop(0)
            self._extra.append(base_key)
            self._ensure_worker_locked()
            self._cond.notify()

    def _ensure_worker_locked(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self._worker_loop,
            name="apc-library-thumb",
            daemon=True,
        )
        self._thread.start()

    def _pick_locked(self) -> Optional[tuple[str, bool]]:
        for queue in (self._wanted, self._extra):
            for key in queue:
                if key in self._inflight or key in self._done:
                    continue
                if key in self._thumb_base or key in self._missing:
                    continue
                return key
        return None

    def _is_wanted(self, key: tuple[str, bool]) -> bool:
        with self._cond:
            if not self._wanted_set:
                return True
            return key in self._wanted_set or key in self._extra

    def _generation_gate(self, key: tuple[str, bool], generation: int) -> bool:
        """Hold back CPU-heavy rendering while the user is scrolling."""
        while not self._stopping:
            if generation != self._generation:
                return False
            if time.monotonic() - self._last_scroll >= self.SCROLL_QUIET_SECONDS:
                break
            time.sleep(0.04)
        return (not self._stopping) and generation == self._generation and self._is_wanted(key)

    def _worker_loop(self) -> None:
        if os.name == "nt":
            try:
                ctypes.windll.kernel32.SetThreadPriority(
                    ctypes.windll.kernel32.GetCurrentThread(),
                    -2,
                )
            except Exception:
                pass
        while True:
            with self._cond:
                while not self._stopping:
                    key = self._pick_locked()
                    if key is not None:
                        break
                    self._cond.wait()
                if self._stopping:
                    return
                self._inflight.add(key)
                generation = self._generation
                pose_root = self.pose_root
            completed = False
            try:
                task = _ThumbnailTask(
                    self._bridge,
                    generation,
                    key[0],
                    key[1],
                    pose_root,
                    gate=lambda k=key, g=generation: self._generation_gate(k, g),
                )
                completed = task.run()
            except Exception:
                completed = True
            finally:
                with self._cond:
                    self._inflight.discard(key)
                    if completed and generation == self._generation:
                        self._done.add(key)
                    if key in self._extra:
                        self._extra.remove(key)

    # ------------------------------------------------------------------ icons

    def category_icon(self, row: _LibraryRow, size: QSize, palette: Palette) -> QPixmap:
        category = row.payload
        cover_path = getattr(category, "cover_path", "") or ""
        # No per-paint os.stat(): covers change only through clear(), which
        # bumps the generation and drops this cache.
        key = (
            "category",
            category.folder_path,
            cover_path,
            size.width(),
            size.height(),
            palette.is_dark,
        )
        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            return cached
        source = QPixmap(cover_path) if cover_path else QPixmap()
        pixmap = self._render_category(source, row.title, size, palette)
        self._remember(key, pixmap)
        return pixmap

    def pose_icon(self, row: _LibraryRow, size: QSize, palette: Palette) -> QPixmap:
        entry = row.payload
        path_key = _norm_path(entry.filepath)
        base_key = (path_key, palette.is_dark)
        base = self._thumb_base.get(base_key)
        if base is not None:
            self._thumb_base.move_to_end(base_key)
        else:
            self._request(base_key)
        key = (
            "pose",
            path_key,
            row.badge,
            size.width(),
            size.height(),
            palette.is_dark,
        )
        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            return cached
        if base is not None:
            pixmap = self._render_source(base, size, palette)
        else:
            pixmap = self._render_placeholder(row.title, row.badge, size, palette)
        self._remember(key, pixmap)
        return pixmap

    def _on_thumbnail_loaded(
        self,
        generation: int,
        filepath: str,
        is_dark: bool,
        payload: object,
    ) -> None:
        if generation != self._generation:
            return
        key = (_norm_path(filepath), bool(is_dark))
        if payload == _THUMB_SKIPPED:
            return
        if not isinstance(payload, tuple) or len(payload) != 4:
            self._missing.add(key)
            return
        width, height, stride, data = payload
        image = QImage(
            data,
            int(width),
            int(height),
            int(stride),
            QImage.Format.Format_RGBA8888,
        ).copy()
        if image.isNull():
            self._missing.add(key)
            return
        self._thumb_base[key] = QPixmap.fromImage(image)
        self._trim_thumb_base()
        # Only the icons derived from this one file are stale.
        self._invalidate_path(key[0])
        self.thumbnail_ready.emit(key[0])

    def _invalidate_path(self, path_key: str) -> None:
        for stale in self._keys_by_path.pop(path_key, ()):
            self._cache.pop(stale, None)

    def _trim_thumb_base(self) -> None:
        evicted: List[tuple[str, bool]] = []
        while len(self._thumb_base) > self.THUMB_BASE_LIMIT:
            old_key, _pixmap = self._thumb_base.popitem(last=False)
            evicted.append(old_key)
        if evicted:
            with self._cond:
                # Allow evicted thumbnails to be reloaded if they are needed again.
                self._done.difference_update(evicted)

    @staticmethod
    def _trim_ordered(values: OrderedDict, maximum: int) -> None:
        while len(values) > maximum:
            values.popitem(last=False)

    def _remember(self, key: tuple, pixmap: QPixmap) -> None:
        self._cache[key] = pixmap
        if key[0] == "pose":
            self._keys_by_path.setdefault(key[1], set()).add(key)
        while len(self._cache) > self.ICON_CACHE_LIMIT:
            old_key, _pixmap = self._cache.popitem(last=False)
            if old_key[0] == "pose":
                bucket = self._keys_by_path.get(old_key[1])
                if bucket is not None:
                    bucket.discard(old_key)
                    if not bucket:
                        self._keys_by_path.pop(old_key[1], None)

    @staticmethod
    def _render_category(source: QPixmap, title: str, size: QSize, palette: Palette) -> QPixmap:
        if not source.isNull():
            return _LibraryIconProvider._render_source(source, size, palette)
        target = QPixmap(size)
        target.fill(Qt.GlobalColor.transparent)
        painter = QPainter(target)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, size.width(), size.height()), 9, 9)
        painter.setClipPath(path)
        digest = hashlib.sha1(title.encode("utf-8")).digest()
        gradient = QLinearGradient(0, 0, size.width(), size.height())
        start = QColor(palette.mint if digest[0] % 2 == 0 else palette.pink)
        start.setAlpha(205)
        gradient.setColorAt(0.0, start)
        gradient.setColorAt(1.0, QColor(palette.card))
        painter.fillRect(target.rect(), gradient)
        _LibraryIconProvider._draw_silhouette(painter, target.rect(), palette, 0.34)
        painter.setPen(QColor(255, 255, 255, 225))
        font = QFont("Microsoft JhengHei UI")
        font.setPixelSize(max(13, size.height() // 4))
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(
            target.rect(),
            Qt.AlignmentFlag.AlignCenter,
            title[:1].upper() or "P",
        )
        painter.setClipping(False)
        painter.setPen(QColor(palette.border))
        painter.drawRoundedRect(QRectF(0.5, 0.5, size.width() - 1, size.height() - 1), 9, 9)
        painter.end()
        return target

    @staticmethod
    def _render_placeholder(
        title: str,
        badge: str,
        size: QSize,
        palette: Palette,
    ) -> QPixmap:
        target = QPixmap(size)
        target.fill(Qt.GlobalColor.transparent)
        painter = QPainter(target)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, size.width(), size.height()), 9, 9)
        painter.setClipPath(path)
        digest = hashlib.sha1(title.encode("utf-8")).digest()
        gradient = QLinearGradient(0, 0, size.width(), size.height())
        tint = QColor(palette.pink if digest[0] % 3 == 0 else palette.mint)
        tint.setAlpha(95)
        gradient.setColorAt(0.0, tint)
        gradient.setColorAt(0.55, QColor(palette.card))
        gradient.setColorAt(1.0, QColor(palette.panel))
        painter.fillRect(target.rect(), gradient)
        _LibraryIconProvider._draw_silhouette(painter, target.rect(), palette, 0.18)
        if badge:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(palette.mint))
            pill = QRectF(8, 8, max(45, size.width() * 0.26), 19)
            painter.drawRoundedRect(pill, 5, 5)
            painter.setPen(QColor("#07120e"))
            font = QFont("Microsoft JhengHei UI")
            font.setPixelSize(10)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, badge[:6])
        painter.setClipping(False)
        painter.setPen(QColor(palette.border))
        painter.drawRoundedRect(QRectF(0.5, 0.5, size.width() - 1, size.height() - 1), 9, 9)
        painter.end()
        return target

    @staticmethod
    def _render_source(source: QPixmap, size: QSize, palette: Palette) -> QPixmap:
        target = QPixmap(size)
        target.fill(Qt.GlobalColor.transparent)
        painter = QPainter(target)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, size.width(), size.height()), 9, 9)
        painter.setClipPath(path)
        scaled = source.scaled(
            size,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        x = max(0, (scaled.width() - size.width()) // 2)
        y = max(0, (scaled.height() - size.height()) // 2)
        painter.drawPixmap(
            QRectF(0, 0, size.width(), size.height()),
            scaled,
            QRectF(x, y, size.width(), size.height()),
        )
        painter.setClipping(False)
        painter.setPen(QColor(palette.border))
        painter.drawRoundedRect(QRectF(0.5, 0.5, size.width() - 1, size.height() - 1), 9, 9)
        painter.end()
        return target

    @staticmethod
    def _draw_silhouette(
        painter: QPainter,
        rect: QRectF,
        palette: Palette,
        alpha: float,
    ) -> None:
        color = QColor(palette.text)
        color.setAlphaF(alpha)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        scale = min(rect.width(), rect.height())
        cx = rect.center().x()
        cy = rect.center().y()
        painter.drawEllipse(QRectF(cx - scale * 0.09, cy - scale * 0.36, scale * 0.18, scale * 0.18))
        body = QPainterPath()
        body.moveTo(cx - scale * 0.12, cy - scale * 0.15)
        body.quadTo(cx, cy - scale * 0.22, cx + scale * 0.12, cy - scale * 0.15)
        body.lineTo(cx + scale * 0.2, cy + scale * 0.25)
        body.lineTo(cx + scale * 0.07, cy + scale * 0.25)
        body.lineTo(cx + scale * 0.04, cy + scale * 0.38)
        body.lineTo(cx - scale * 0.04, cy + scale * 0.38)
        body.lineTo(cx - scale * 0.07, cy + scale * 0.25)
        body.lineTo(cx - scale * 0.2, cy + scale * 0.25)
        body.closeSubpath()
        painter.drawPath(body)


class LibraryItemDelegate(QStyledItemDelegate):
    def __init__(self, provider: _LibraryIconProvider, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.provider = provider
        self.view_mode = LibraryViewMode.LIST
        self.palette: Optional[Palette] = None
        self.content_zoom = 1.0

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:  # noqa: N802
        zoom = self.content_zoom
        if self.view_mode == LibraryViewMode.ICON_GRID:
            return QSize(round(104 * zoom), round(126 * zoom))
        if self.view_mode == LibraryViewMode.IMAGE_TOP:
            return QSize(round(190 * zoom), round(226 * zoom))
        return QSize(max(160, option.rect.width()), max(50, round(62 * zoom)))

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        row: _LibraryRow = index.data(Qt.ItemDataRole.UserRole)
        palette = self.palette
        if row is None or palette is None:
            super().paint(painter, option, index)
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = QRectF(option.rect.adjusted(2, 2, -2, -2))
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if selected:
            fill = QColor(palette.pink)
            fill.setAlpha(48)
            painter.setBrush(fill)
            painter.setPen(QPen(QColor(palette.pink), 1.8))
        else:
            painter.setBrush(QColor(palette.card))
            painter.setPen(QPen(QColor(palette.mint if hovered else palette.border), 1.0))
        painter.drawRoundedRect(rect, 9, 9)

        if self.view_mode == LibraryViewMode.LIST:
            self._paint_list(painter, rect, row, palette)
        elif self.view_mode == LibraryViewMode.ICON_GRID:
            self._paint_icon(painter, rect, row, palette)
        else:
            self._paint_card(painter, rect, row, palette)
        painter.restore()

    def _paint_list(
        self,
        painter: QPainter,
        rect: QRectF,
        row: _LibraryRow,
        palette: Palette,
    ) -> None:
        zoom = self.content_zoom
        icon_side = int(max(32, min(rect.height() - 10, round(50 * zoom))))
        icon_size = QSize(icon_side, icon_side)
        icon = self._icon(row, icon_size, palette)
        icon_y = rect.y() + (rect.height() - icon_side) * 0.5
        painter.drawPixmap(int(rect.x() + 6), int(icon_y), icon)
        text_x = rect.x() + icon_side + 14
        text_width = max(20.0, rect.right() - text_x - 10)
        font = QFont("Microsoft JhengHei UI")
        title_px = max(10, min(17, round(12 * zoom)))
        subtitle_px = max(9, min(14, round(10 * zoom)))
        font.setPixelSize(title_px)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(palette.text))
        title = painter.fontMetrics().elidedText(
            row.title,
            Qt.TextElideMode.ElideRight,
            int(text_width),
        )
        title_height = max(18, round(20 * min(1.35, zoom)))
        painter.drawText(
            QRectF(text_x, rect.y() + 7, text_width, title_height),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            title,
        )
        font.setPixelSize(subtitle_px)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor(palette.secondary))
        subtitle = painter.fontMetrics().elidedText(
            row.subtitle,
            Qt.TextElideMode.ElideRight,
            int(text_width),
        )
        subtitle_y = rect.y() + 7 + title_height
        painter.drawText(
            QRectF(text_x, subtitle_y, text_width, max(16, rect.bottom() - subtitle_y - 6)),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            subtitle,
        )
        if row.badge:
            self._draw_badge(
                painter,
                QRectF(rect.right() - 52, rect.y() + 9, 42, 18),
                row.badge,
                palette,
            )

    def _paint_icon(
        self,
        painter: QPainter,
        rect: QRectF,
        row: _LibraryRow,
        palette: Palette,
    ) -> None:
        side = int(max(50, min(round(rect.width() - 16), round(rect.height() - 42))))
        icon_size = QSize(side, side)
        icon = self._icon(row, icon_size, palette)
        x = rect.x() + (rect.width() - icon_size.width()) * 0.5
        y = rect.y() + 7
        painter.drawPixmap(int(x), int(y), icon)
        font = QFont("Microsoft JhengHei UI")
        font.setPixelSize(max(9, min(16, round(11 * self.content_zoom))))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(palette.text))
        title = painter.fontMetrics().elidedText(
            row.title,
            Qt.TextElideMode.ElideRight,
            max(20, int(rect.width() - 12)),
        )
        painter.drawText(
            QRectF(rect.x() + 6, rect.bottom() - 29, rect.width() - 12, 22),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
            title,
        )

    def _paint_card(
        self,
        painter: QPainter,
        rect: QRectF,
        row: _LibraryRow,
        palette: Palette,
    ) -> None:
        zoom = self.content_zoom
        image_width = max(60, int(rect.width() - 16))
        footer_height = max(48, min(82, round(64 * min(1.28, zoom))))
        image_height = max(70, int(rect.height() - footer_height))
        icon = self._icon(row, QSize(image_width, image_height), palette)
        painter.drawPixmap(int(rect.x() + 8), int(rect.y() + 8), icon)
        if row.badge:
            pill = QRectF(rect.x() + 15, rect.y() + 15, 44, 19)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(palette.mint))
            painter.drawRoundedRect(pill, 5, 5)
            painter.setPen(QColor("#07120e"))
            font = QFont("Microsoft JhengHei UI")
            font.setPixelSize(9)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, row.badge[:6])
        font = QFont("Microsoft JhengHei UI")
        font.setPixelSize(max(10, min(17, round(12 * zoom))))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(palette.text))
        title = painter.fontMetrics().elidedText(
            row.title,
            Qt.TextElideMode.ElideRight,
            max(20, int(rect.width() - 16)),
        )
        title_height = 21
        painter.drawText(
            QRectF(rect.x() + 8, rect.bottom() - 47, rect.width() - 16, title_height),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            title,
        )
        font.setPixelSize(max(9, min(14, round(10 * zoom))))
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor(palette.secondary))
        subtitle = painter.fontMetrics().elidedText(
            row.subtitle,
            Qt.TextElideMode.ElideRight,
            max(20, int(rect.width() - 16)),
        )
        painter.drawText(
            QRectF(rect.x() + 8, rect.bottom() - 26, rect.width() - 16, 18),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            subtitle,
        )

    def _icon(self, row: _LibraryRow, size: QSize, palette: Palette) -> QPixmap:
        if row.kind == "category":
            return self.provider.category_icon(row, size, palette)
        return self.provider.pose_icon(row, size, palette)

    @staticmethod
    def _draw_badge(
        painter: QPainter,
        rect: QRectF,
        text: str,
        palette: Palette,
    ) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(palette.mint))
        painter.drawRoundedRect(rect, 5, 5)
        painter.setPen(QColor("#07120e"))
        font = QFont("Microsoft JhengHei UI")
        font.setPixelSize(9)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text[:6])


class _LibraryPanel(QWidget):
    activated = pyqtSignal(object)
    context_requested = pyqtSignal(object, object)
    view_mode_changed = pyqtSignal(str)
    sort_changed = pyqtSignal(str, bool)
    search_changed = pyqtSignal(str)
    zoom_changed = pyqtSignal(float)

    def __init__(
        self,
        kind: str,
        provider: _LibraryIconProvider,
        view_mode: LibraryViewMode,
        palette: Palette,
        sort_mode: LibrarySortMode = LibrarySortMode.NAME,
        descending: bool = False,
        content_zoom: float = 1.0,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.kind = kind
        self.palette = palette
        self.provider = provider
        self._row_count = 0
        self.content_zoom = min(CONTENT_ZOOM_MAX, max(CONTENT_ZOOM_MIN, float(content_zoom)))
        self.model = LibraryListModel(self)
        self.delegate = LibraryItemDelegate(provider, self)
        self.delegate.palette = palette
        self.delegate.view_mode = view_mode
        self.delegate.content_zoom = self.content_zoom

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.card = QFrame()
        self.card.setObjectName("LibraryColumn")
        layout = QVBoxLayout(self.card)
        layout.setContentsMargins(10, 9, 10, 10)
        layout.setSpacing(7)

        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        self.title_label = QLabel()
        self.title_label.setObjectName("SectionTitle")
        self.count_label = QLabel()
        self.count_label.setObjectName("SubtleBadge")
        self.action_layout = QHBoxLayout()
        self.action_layout.setSpacing(4)
        title_row.addWidget(self.title_label)
        title_row.addWidget(self.count_label)
        title_row.addStretch(1)
        title_row.addLayout(self.action_layout)
        layout.addLayout(title_row)

        controls = QHBoxLayout()
        controls.setSpacing(5)
        self.segment = QFrame()
        self.segment.setObjectName("SegmentGroup")
        segment_layout = QHBoxLayout(self.segment)
        segment_layout.setContentsMargins(1, 1, 1, 1)
        segment_layout.setSpacing(1)
        self.view_group = QButtonGroup(self)
        self.view_group.setExclusive(True)
        self.view_buttons: Dict[LibraryViewMode, QToolButton] = {}
        for code, text in (
            (LibraryViewMode.LIST, "☰"),
            (LibraryViewMode.ICON_GRID, "▦"),
            (LibraryViewMode.IMAGE_TOP, "▤"),
        ):
            button = QToolButton()
            button.setText(text)
            button.setCheckable(True)
            button.setObjectName("SegmentButton")
            button.setProperty("segment", True)
            button.clicked.connect(lambda _checked=False, value=code.value: self._request_view(value))
            self.view_group.addButton(button)
            segment_layout.addWidget(button)
            self.view_buttons[code] = button
        controls.addWidget(self.segment)

        self.sort_combo = QComboBox()
        self.sort_combo.setMinimumWidth(82)
        self.sort_combo.currentIndexChanged.connect(self._emit_sort)
        controls.addWidget(self.sort_combo, 1)
        self.direction_button = QToolButton()
        self.direction_button.setObjectName("CompactButton")
        self.direction_button.setText("↑")
        self.direction_button.setCheckable(True)
        self.direction_button.clicked.connect(self._emit_sort)
        controls.addWidget(self.direction_button)
        layout.addLayout(controls)

        self.options_layout = QHBoxLayout()
        self.options_layout.setSpacing(6)
        layout.addLayout(self.options_layout)

        self.search = QLineEdit()
        self.search.textChanged.connect(self.search_changed)
        layout.addWidget(self.search)

        self.empty_label = QLabel()
        self.empty_label.setObjectName("EmptyState")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.hide()
        layout.addWidget(self.empty_label, 1)

        self.view = _LibraryListView(self)
        self.view.setItemDelegate(self.delegate)
        self.view.setModel(self.model)
        self.view.setSpacing(3)
        self.view.setIconSize(QSize(72, 72))
        self.view.setMouseTracking(True)
        self.view.setUniformItemSizes(True)
        self.view.setSelectionMode(QListView.SelectionMode.SingleSelection)
        self.view.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view.doubleClicked.connect(self._on_double_clicked)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._on_context)
        self.view.zoom_requested.connect(self._on_zoom_wheel)
        self._wanted_timer = QTimer(self)
        self._wanted_timer.setSingleShot(True)
        self._wanted_timer.setInterval(30)
        self._wanted_timer.timeout.connect(self._update_wanted_thumbnails)
        self.view.viewport_moved.connect(self._schedule_wanted_update)
        layout.addWidget(self.view, 1)
        root.addWidget(self.card)

        self._populate_sorts()
        self.set_sort_mode(sort_mode, descending)
        self.set_view_mode(view_mode)
        self.set_zoom(self.content_zoom)
        self._apply_list_mode()

    def add_action_widget(self, widget: QWidget) -> None:
        self.action_layout.addWidget(widget)

    def add_option_widget(self, widget: QWidget) -> None:
        self.options_layout.addWidget(widget)
        widget.show()

    def set_title(self, text: str) -> None:
        self.title_label.setText(text)

    def set_search_placeholder(self, text: str) -> None:
        self.search.setPlaceholderText(text)

    def set_empty_text(self, text: str) -> None:
        self.empty_label.setText(text)

    def set_palette(self, palette: Palette) -> None:
        self.palette = palette
        self.delegate.palette = palette
        self.view.viewport().update()
        self._schedule_wanted_update()

    def set_view_mode(self, mode: LibraryViewMode) -> None:
        self.delegate.view_mode = mode
        button = self.view_buttons.get(mode)
        if button is not None:
            button.blockSignals(True)
            button.setChecked(True)
            button.blockSignals(False)
        self._apply_list_mode()
        self.view.doItemsLayout()
        self.view.viewport().update()
        self._schedule_wanted_update()

    def set_zoom(self, zoom: float) -> None:
        self.content_zoom = min(CONTENT_ZOOM_MAX, max(CONTENT_ZOOM_MIN, float(zoom)))
        self.delegate.content_zoom = self.content_zoom
        self._update_count_label()
        self.view.doItemsLayout()
        self.view.viewport().update()
        self._schedule_wanted_update()

    def _schedule_wanted_update(self) -> None:
        """Coalesce scroll/resize bursts into one visible-range recompute."""
        if self.kind != "pose":
            return
        self.provider.note_scroll()
        if not self._wanted_timer.isActive():
            self._wanted_timer.start()

    def _visible_row_range(self) -> tuple[int, int]:
        """Binary-search the rows intersecting the viewport (O(log n))."""
        count = self.model.rowCount()
        if count == 0 or not self.view.isVisible():
            return 0, -1
        view = self.view
        model = self.model
        height = view.viewport().height()

        lo, hi = 0, count
        while lo < hi:
            mid = (lo + hi) // 2
            if view.visualRect(model.index(mid)).bottom() < 0:
                lo = mid + 1
            else:
                hi = mid
        first = lo
        lo, hi = first, count
        while lo < hi:
            mid = (lo + hi) // 2
            if view.visualRect(model.index(mid)).top() <= height:
                lo = mid + 1
            else:
                hi = mid
        return first, lo - 1

    def _update_wanted_thumbnails(self) -> None:
        """Tell the provider which thumbnails matter: visible rows, then one
        page after and one page before as prefetch."""
        if self.kind != "pose":
            return
        first, last = self._visible_row_range()
        if last < first:
            self.provider.set_wanted([], self.palette.is_dark)
            return
        count = self.model.rowCount()
        page = max(1, last - first + 1)
        order = list(range(first, last + 1))
        order.extend(range(last + 1, min(count, last + 1 + page)))
        order.extend(range(first - 1, max(-1, first - 1 - page), -1))
        paths: List[str] = []
        for row_index in order:
            row = self.model.row_payload(row_index)
            if row is not None and row.kind == "pose":
                paths.append(row.payload.filepath)
        self.provider.set_wanted(paths, self.palette.is_dark)

    def _on_zoom_wheel(self, steps: float) -> None:
        factor = CONTENT_ZOOM_STEP ** float(steps)
        next_zoom = min(CONTENT_ZOOM_MAX, max(CONTENT_ZOOM_MIN, self.content_zoom * factor))
        if abs(next_zoom - self.content_zoom) < 1e-4:
            return
        self.set_zoom(next_zoom)
        self.zoom_changed.emit(self.content_zoom)

    def set_sort_mode(self, mode: LibrarySortMode, descending: bool) -> None:
        self.sort_combo.blockSignals(True)
        index = self.sort_combo.findData(mode.value)
        self.sort_combo.setCurrentIndex(index if index >= 0 else 0)
        self.sort_combo.blockSignals(False)
        self.direction_button.setChecked(bool(descending))
        self.direction_button.setText("↓" if descending else "↑")

    def set_rows(self, rows: List[_LibraryRow]) -> None:
        self.model.set_rows(rows)
        self._row_count = len(rows)
        self._update_count_label()
        self._schedule_wanted_update()
        has_rows = bool(rows)
        self.view.setVisible(has_rows)
        self.empty_label.setVisible(not has_rows)

    def refresh_key(self, key: str) -> None:
        self.model.refresh_key(key)

    def _update_count_label(self) -> None:
        text = str(self._row_count)
        if abs(self.content_zoom - 1.0) >= 0.005:
            text = f"{text} · {round(self.content_zoom * 100)}%"
        self.count_label.setText(text)

    def _populate_sorts(self) -> None:
        current = self.sort_combo.currentData()
        self.sort_combo.blockSignals(True)
        self.sort_combo.clear()
        for code, label in (
            ("name", "Name"),
            ("modified", "Modified"),
            ("format", "Format"),
            ("pose_count", "Count"),
            ("recent", "Recent"),
        ):
            self.sort_combo.addItem(label, code)
        if current:
            index = self.sort_combo.findData(current)
            if index >= 0:
                self.sort_combo.setCurrentIndex(index)
        self.sort_combo.blockSignals(False)

    def set_sort_labels(self, labels: Dict[str, str]) -> None:
        for index in range(self.sort_combo.count()):
            code = self.sort_combo.itemData(index)
            if code in labels:
                self.sort_combo.setItemText(index, labels[code])

    def set_view_tooltips(self, labels: Dict[str, str]) -> None:
        for code, button in self.view_buttons.items():
            button.setToolTip(labels.get(code.value, code.value))

    def _request_view(self, value: str) -> None:
        self.set_view_mode(resolve_view_mode(value))
        self.view_mode_changed.emit(value)

    def _emit_sort(self, *_args) -> None:
        descending = self.direction_button.isChecked()
        self.direction_button.setText("↓" if descending else "↑")
        self.sort_changed.emit(str(self.sort_combo.currentData() or "name"), descending)

    def _apply_list_mode(self) -> None:
        if self.delegate.view_mode == LibraryViewMode.LIST:
            self.view.setViewMode(QListView.ViewMode.ListMode)
            self.view.setFlow(QListView.Flow.TopToBottom)
            self.view.setResizeMode(QListView.ResizeMode.Adjust)
            self.view.setGridSize(QSize())
            self.view.setWordWrap(False)
        else:
            self.view.setViewMode(QListView.ViewMode.IconMode)
            self.view.setFlow(QListView.Flow.LeftToRight)
            self.view.setResizeMode(QListView.ResizeMode.Adjust)
            self.view.setWordWrap(True)

    def _on_double_clicked(self, index: QModelIndex) -> None:
        row: _LibraryRow = index.data(Qt.ItemDataRole.UserRole)
        if row is not None:
            self.activated.emit(row.payload)

    def _on_context(self, position) -> None:
        index = self.view.indexAt(position)
        if not index.isValid():
            return
        row: _LibraryRow = index.data(Qt.ItemDataRole.UserRole)
        if row is not None:
            self.context_requested.emit(row.payload, self.view.mapToGlobal(position))


class PoseLibraryPane(QWidget):
    pose_selected = pyqtSignal(str)
    category_selected = pyqtSignal(str)
    tab_changed = pyqtSignal(str)
    refresh_requested = pyqtSignal()
    cover_changed = pyqtSignal(str)
    status_message = pyqtSignal(str)
    splitter_changed = pyqtSignal()
    natural_rest_changed = pyqtSignal(bool)

    def __init__(
        self,
        translator=None,
        settings=None,
        palette: Optional[Palette] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.translator = translator
        self.settings = settings
        self.palette = palette
        self.tabs: Dict[str, List[CategoryInfo]] = {}
        self.active_tab = "UnityAnim"
        self._all_entries: List[PoseFileEntry] = []
        self._wide = True
        self._gallery_collapsed = False
        self._wide_sizes = list(
            self.settings.ui.library_split_sizes if self.settings else [260, 500]
        )
        root_path = (
            self.settings.library.root.strip()
            if self.settings is not None
            else ""
        ) or str(get_application_base_dir() / "AvaterPose")
        self._provider = _LibraryIconProvider(root_path, self)
        self._provider.thumbnail_ready.connect(self._on_thumbnail_ready)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        panel = QFrame()
        panel.setObjectName("LibraryWorkspace")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 9, 10, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(6)
        self.title_label = QLabel()
        self.title_label.setObjectName("Header")
        self.cover_button = QToolButton()
        self.cover_button.setObjectName("CompactButton")
        self.cover_button.clicked.connect(self._set_cover_for_current_category)
        self.refresh_button = QToolButton()
        self.refresh_button.setObjectName("CompactButton")
        self.refresh_button.clicked.connect(self.refresh_requested)
        self.gallery_toggle_button = QToolButton()
        self.gallery_toggle_button.setObjectName("CompactButton")
        self.gallery_toggle_button.setCheckable(True)
        self.gallery_toggle_button.setChecked(True)
        self.gallery_toggle_button.clicked.connect(self._toggle_gallery)
        header.addWidget(self.title_label, 1)
        header.addWidget(self.cover_button)
        header.addWidget(self.refresh_button)
        header.addWidget(self.gallery_toggle_button)
        layout.addLayout(header)

        self.source_bar = QFrame()
        self.source_bar.setObjectName("SegmentGroup")
        self.source_layout = QHBoxLayout(self.source_bar)
        self.source_layout.setContentsMargins(2, 2, 2, 2)
        self.source_layout.setSpacing(2)
        self.source_group = QButtonGroup(self)
        self.source_group.setExclusive(True)
        self.source_buttons: Dict[str, QToolButton] = {}
        for tab in ("UnityAnim", "MMDAnim"):
            button = QToolButton()
            button.setCheckable(True)
            button.setObjectName("SourceTab")
            button.clicked.connect(lambda _checked=False, key=tab: self._set_source_tab(key))
            self.source_group.addButton(button)
            self.source_layout.addWidget(button, 1)
            self.source_buttons[tab] = button
        layout.addWidget(self.source_bar)

        category_mode = (
            resolve_view_mode(self.settings.ui.categories_view_mode)
            if self.settings is not None
            else LibraryViewMode.LIST
        )
        gallery_mode = (
            resolve_view_mode(self.settings.ui.gallery_view_mode)
            if self.settings is not None
            else LibraryViewMode.IMAGE_TOP
        )
        category_sort = (
            resolve_sort_mode(self.settings.ui.categories_sort_mode)
            if self.settings is not None
            else LibrarySortMode.NAME
        )
        gallery_sort = (
            resolve_sort_mode(self.settings.ui.gallery_sort_mode)
            if self.settings is not None
            else LibrarySortMode.NAME
        )
        effective_palette = self.palette or Palette(
            "fallback",
            True,
            "#17191f",
            "#21242c",
            "#2a2e38",
            "#3a4050",
            "#eef1f6",
            "#a3abb9",
            "#00e5a3",
            "#ff4d8d",
            "#ff5c5c",
            "#ffb454",
        )
        self.category_panel = _LibraryPanel(
            "category",
            self._provider,
            category_mode,
            effective_palette,
            category_sort,
            bool(self.settings and self.settings.ui.categories_sort_descending),
            float(self.settings.ui.categories_zoom) if self.settings is not None else 1.0,
        )
        self.gallery_panel = _LibraryPanel(
            "pose",
            self._provider,
            gallery_mode,
            effective_palette,
            gallery_sort,
            bool(self.settings and self.settings.ui.gallery_sort_descending),
            float(self.settings.ui.gallery_zoom) if self.settings is not None else 1.0,
        )
        self.category_panel.setMinimumWidth(180)
        self.gallery_panel.setMinimumWidth(260)

        self.auto_apply_check = QCheckBox()
        self.auto_apply_check.setObjectName("PillCheck")
        self.auto_apply_check.setChecked(
            bool(self.settings.playback.auto_apply) if self.settings is not None else True
        )
        self.auto_apply_check.toggled.connect(self._set_auto_apply)
        self.gallery_panel.add_option_widget(self.auto_apply_check)
        self.natural_rest_check = QCheckBox()
        self.natural_rest_check.setObjectName("PillCheck")
        self.natural_rest_check.setChecked(
            bool(self.settings.playback.natural_rest) if self.settings is not None else True
        )
        self.natural_rest_check.toggled.connect(self._set_natural_rest)
        self.gallery_panel.add_option_widget(self.natural_rest_check)

        self.inner_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.inner_splitter.setObjectName("WorkspaceSplitter")
        self.inner_splitter.addWidget(self.category_panel)
        self.inner_splitter.addWidget(self.gallery_panel)
        self.inner_splitter.setChildrenCollapsible(False)
        self.inner_splitter.setSizes(self._wide_sizes)
        self.inner_splitter.splitterMoved.connect(self._on_inner_splitter_moved)
        layout.addWidget(self.inner_splitter, 1)

        self.tab_widget = QTabWidget()
        self.tab_widget.setObjectName("LibraryTabs")
        self.tab_widget.hide()
        layout.addWidget(self.tab_widget, 1)
        root.addWidget(panel)

        self.category_panel.view.clicked.connect(self._on_category_clicked)
        self.gallery_panel.view.clicked.connect(self._on_pose_clicked)
        self.category_panel.activated.connect(self._on_category_activated)
        self.gallery_panel.activated.connect(self._on_pose_activated)
        self.category_panel.context_requested.connect(self._on_category_context)
        self.gallery_panel.context_requested.connect(lambda *_: None)
        self.category_panel.view_mode_changed.connect(self._on_category_view_changed)
        self.gallery_panel.view_mode_changed.connect(self._on_gallery_view_changed)
        self.category_panel.sort_changed.connect(self._on_category_sort_changed)
        self.gallery_panel.sort_changed.connect(self._on_gallery_sort_changed)
        self.category_panel.zoom_changed.connect(self._on_category_zoom_changed)
        self.gallery_panel.zoom_changed.connect(self._on_gallery_zoom_changed)
        self.category_panel.search_changed.connect(self._on_category_search_changed)
        self.gallery_panel.search_changed.connect(self._on_gallery_search_changed)

        self._selected_category: Optional[CategoryInfo] = None
        self._category_query = ""
        self._pose_query = ""
        self.retranslate_ui()

    def _t(self, key: str, default: str, **kwargs: object) -> str:
        if self.translator is None:
            try:
                return default.format(**kwargs) if kwargs else default
            except Exception:
                return default
        return self.translator.tr(key, default, **kwargs)

    def _save_state(self) -> None:
        if self.settings is not None:
            self.settings.playback.auto_apply = self.auto_apply_check.isChecked()
            self.settings.playback.natural_rest = self.natural_rest_check.isChecked()
        self.splitter_changed.emit()

    def set_palette(self, palette: Palette) -> None:
        self.palette = palette
        self._provider.clear()
        self.category_panel.set_palette(palette)
        self.gallery_panel.set_palette(palette)
        self._rebuild()

    def set_wide(self, wide: bool) -> None:
        if self._wide == wide:
            return
        if self._wide:
            sizes = self.inner_splitter.sizes()
            if all(sizes):
                self._wide_sizes = list(sizes)
        self._wide = wide
        if wide:
            while self.tab_widget.count():
                self.tab_widget.removeTab(0)
            self.tab_widget.hide()
            self.category_panel.show()
            self.gallery_panel.show()
            self.inner_splitter.addWidget(self.category_panel)
            self.inner_splitter.addWidget(self.gallery_panel)
            self.inner_splitter.show()
            QTimer.singleShot(0, lambda: self.inner_splitter.setSizes(list(self._wide_sizes)))
            self.gallery_toggle_button.show()
            self.gallery_toggle_button.setChecked(not self._gallery_collapsed)
        else:
            self.inner_splitter.hide()
            self.gallery_toggle_button.hide()
            self._gallery_collapsed = False
            self.gallery_panel.show()
            self.category_panel.show()
            self.tab_widget.addTab(self.category_panel, self._t("v4.library.categories", "Categories"))
            self.tab_widget.addTab(self.gallery_panel, self._t("v4.library.gallery", "Pose Gallery"))
            self.tab_widget.setCurrentIndex(0)
            self.tab_widget.show()

    def set_library_split_sizes(self, sizes) -> None:
        self._wide_sizes = [max(0, int(value)) for value in sizes]
        if self._wide:
            self.inner_splitter.setSizes(list(self._wide_sizes))

    def library_split_sizes(self):
        return list(self._wide_sizes)

    def _on_inner_splitter_moved(self, *_args) -> None:
        current = self.inner_splitter.sizes()
        if any(current):
            self._wide_sizes = list(current)
        self.splitter_changed.emit()

    def retranslate_ui(self) -> None:
        self.title_label.setText(self._t("v4.library.title", "Pose Library"))
        self.cover_button.setText(self._t("v4.library.cover_short", "Cover"))
        self.cover_button.setToolTip(self._t("v4.library.set_cover", "Set Cover"))
        self.refresh_button.setText(self._t("v4.library.rescan_short", "Scan"))
        self.refresh_button.setToolTip(self._t("v4.library.rescan", "Rescan"))
        self.gallery_toggle_button.setText("▣")
        self.gallery_toggle_button.setToolTip(
            self._t("v4.library.toggle_gallery", "Collapse or restore the gallery")
        )
        self.category_panel.set_title(self._t("v4.library.categories", "Categories"))
        self.gallery_panel.set_title(self._t("v4.library.gallery", "Pose Gallery"))
        self.category_panel.set_search_placeholder(
            self._t("v4.library.search_categories", "Search categories")
        )
        self.gallery_panel.set_search_placeholder(
            self._t("v4.library.search_poses", "Search poses in this category")
        )
        self.category_panel.set_empty_text(
            self._t("v4.library.empty_categories", "No categories match this search")
        )
        self.gallery_panel.set_empty_text(
            self._t("v4.library.empty_poses", "No poses match this filter")
        )
        self.auto_apply_check.setText(self._t("v4.library.auto_apply", "Auto Apply"))
        self.natural_rest_check.setText(self._t("v4.library.natural_rest", "Natural Rest"))
        sort_labels = {
            "name": self._t("v4.library.sort_name", "Name"),
            "modified": self._t("v4.library.sort_modified", "Modified"),
            "format": self._t("v4.library.sort_format", "Format"),
            "pose_count": self._t("v4.library.sort_count", "Count"),
            "recent": self._t("v4.library.sort_recent", "Recent"),
        }
        view_labels = {
            "list": self._t("v4.library.view_list", "List"),
            "icon_grid": self._t("v4.library.view_icons", "Icon grid"),
            "image_top": self._t("v4.library.view_cards", "Image above title"),
        }
        for panel in (self.category_panel, self.gallery_panel):
            panel.set_sort_labels(sort_labels)
            panel.set_view_tooltips(view_labels)
            panel.view.setToolTip(
                self._t(
                    "v4.library.zoom_hint",
                    "Hold Ctrl and use the mouse wheel to resize items",
                )
            )
        for tab, button in self.source_buttons.items():
            count = sum(
                len(category.entries)
                for category in self.tabs.get(tab, [])
                if not category.is_all_bucket
            )
            key = {
                "UnityAnim": "v4.library.source_unity",
                "MMDAnim": "v4.library.source_mmd",
            }[tab]
            default = {
                "UnityAnim": "Unity",
                "MMDAnim": "MMD",
            }[tab]
            button.setText(f"{self._t(key, default)} {count}")
        if self.tab_widget.count() >= 2:
            self.tab_widget.setTabText(0, self._t("v4.library.categories", "Categories"))
            self.tab_widget.setTabText(1, self._t("v4.library.gallery", "Pose Gallery"))
        self._rebuild()

    def set_scanning(self, scanning: bool) -> None:
        self.refresh_button.setEnabled(not scanning)
        self.refresh_button.setToolTip(
            self._t("v4.library.scanning", "Scanning the pose library…")
            if scanning
            else self._t("v4.library.rescan", "Rescan")
        )

    def set_tabs(self, tabs: Dict[str, Any]) -> None:
        self.tabs = tabs
        for tab, button in self.source_buttons.items():
            count = sum(
                len(category.entries)
                for category in self.tabs.get(tab, [])
                if not category.is_all_bucket
            )
            key = {
                "UnityAnim": "v4.library.source_unity",
                "MMDAnim": "v4.library.source_mmd",
            }[tab]
            default = {
                "UnityAnim": "Unity",
                "MMDAnim": "MMD",
            }[tab]
            button.setText(f"{self._t(key, default)} {count}")
            button.blockSignals(True)
            button.setChecked(tab == self.active_tab)
            button.blockSignals(False)
        self._rebuild()

    def _display_category_name(self, category: CategoryInfo) -> str:
        if category.is_all_bucket:
            return self._t("v4.library.all_poses", "All Poses")
        if category.category_name == ROOT_CATEGORY_LABEL:
            return self._t("v4.library.root", "[Root Directory]")
        return category.category_name

    def _set_source_tab(self, tab: str) -> None:
        if tab == self.active_tab:
            return
        self.active_tab = tab
        for key, button in self.source_buttons.items():
            button.setChecked(key == tab)
        self.tab_changed.emit(tab)
        self._selected_category = None
        self._rebuild()

    def _on_category_view_changed(self, value: str) -> None:
        if self.settings is None:
            return
        self.settings.ui.categories_view_mode = value
        self._save_state()

    def _on_gallery_view_changed(self, value: str) -> None:
        if self.settings is None:
            return
        self.settings.ui.gallery_view_mode = value
        if not self._wide and self.tab_widget.count() >= 1:
            self.tab_widget.setCurrentIndex(1)
        self._save_state()

    def _on_category_sort_changed(self, mode: str, descending: bool) -> None:
        if self.settings is not None:
            self.settings.ui.categories_sort_mode = mode
            self.settings.ui.categories_sort_descending = bool(descending)
        self._save_state()
        self._rebuild()

    def _on_gallery_sort_changed(self, mode: str, descending: bool) -> None:
        if self.settings is not None:
            self.settings.ui.gallery_sort_mode = mode
            self.settings.ui.gallery_sort_descending = bool(descending)
        self._save_state()
        self._apply_filter(self.gallery_panel.search.text())

    def _on_category_zoom_changed(self, zoom: float) -> None:
        if self.settings is not None:
            self.settings.ui.categories_zoom = min(1.8, max(0.7, float(zoom)))
        self._save_state()

    def _on_gallery_zoom_changed(self, zoom: float) -> None:
        if self.settings is not None:
            self.settings.ui.gallery_zoom = min(1.8, max(0.7, float(zoom)))
        self._save_state()

    def _on_category_search_changed(self, text: str) -> None:
        self._category_query = text
        self._rebuild()

    def _on_gallery_search_changed(self, text: str) -> None:
        self._pose_query = text
        self._apply_filter(text)

    def _set_auto_apply(self, enabled: bool) -> None:
        if self.settings is not None:
            self.settings.playback.auto_apply = bool(enabled)
        self._save_state()

    def _set_natural_rest(self, enabled: bool) -> None:
        if self.settings is not None:
            self.settings.playback.natural_rest = bool(enabled)
        self.natural_rest_changed.emit(bool(enabled))
        self._save_state()

    def _toggle_gallery(self, checked: bool) -> None:
        if not self._wide:
            return
        self._gallery_collapsed = not checked
        self.gallery_panel.setVisible(checked)
        if checked:
            QTimer.singleShot(0, lambda: self.inner_splitter.setSizes(list(self._wide_sizes)))
        self.splitter_changed.emit()

    def _rebuild(self) -> None:
        if self.palette is None:
            return
        categories = list(self.tabs.get(self.active_tab, []))
        query = self._category_query.strip().lower()
        if query:
            categories = [
                category
                for category in categories
                if query in self._display_category_name(category).lower()
                or query in category.category_name.lower()
            ]
        mode = resolve_sort_mode(
            self.settings.ui.categories_sort_mode if self.settings is not None else "name"
        )
        descending = bool(self.settings and self.settings.ui.categories_sort_descending)
        categories = sort_categories(
            categories,
            mode,
            descending,
            self.settings.library.recent_category_paths if self.settings else [],
        )
        previous_folder = self._selected_category.folder_path if self._selected_category else ""
        self._selected_category = next(
            (category for category in categories if category.folder_path == previous_folder),
            categories[0] if categories else None,
        )
        category_rows = [
            _LibraryRow(
                key=category.folder_path,
                kind="category",
                title=self._display_category_name(category),
                subtitle=self._t(
                    "v4.library.pose_count",
                    "{count} poses",
                    count=len(category.entries),
                ),
                badge="",
                payload=category,
                modified_ns=category.modified_ns,
            )
            for category in categories
        ]
        self.category_panel.set_rows(category_rows)
        if self._selected_category is not None:
            row_index = next(
                (
                    index
                    for index, category in enumerate(categories)
                    if category.folder_path == self._selected_category.folder_path
                ),
                -1,
            )
            if row_index >= 0:
                self.category_panel.view.setCurrentIndex(self.category_panel.model.index(row_index))
        self._apply_filter(self.gallery_panel.search.text())

    def _apply_filter(self, text: str) -> None:
        query = (text or self._pose_query).strip().lower()
        if self._selected_category is None:
            entries: List[PoseFileEntry] = []
        else:
            entries = [
                entry
                for entry in self._selected_category.entries
                if not query
                or query in entry.display_name.lower()
                or query in entry.category.lower()
                or query in entry.format_badge.lower()
            ]
        mode = resolve_sort_mode(
            self.settings.ui.gallery_sort_mode if self.settings is not None else "name"
        )
        descending = bool(self.settings and self.settings.ui.gallery_sort_descending)
        poses = sort_poses(
            entries,
            mode,
            descending,
            self.settings.library.recent_pose_paths if self.settings else [],
        )
        self._all_entries = poses
        self.gallery_panel.set_rows(
            [
                _LibraryRow(
                    key=entry.filepath,
                    kind="pose",
                    title=entry.display_name,
                    subtitle=f"{entry.format_badge} · {entry.category}",
                    badge=entry.format_badge,
                    payload=entry,
                    modified_ns=entry.modified_ns,
                )
                for entry in poses
            ]
        )

    def _on_category_activated(self, category: CategoryInfo) -> None:
        self._selected_category = category
        self.category_selected.emit(category.folder_path)
        self._apply_filter(self.gallery_panel.search.text())
        if (
            self.settings is not None
            and self.settings.ui.categories_sort_mode == LibrarySortMode.RECENTLY_USED.value
        ):
            QTimer.singleShot(0, self._rebuild)
        if not self._wide:
            self.tab_widget.setCurrentIndex(1)

    def refresh_pose_sort(self) -> None:
        self._apply_filter(self.gallery_panel.search.text())

    def _on_category_clicked(self, index: QModelIndex) -> None:
        row: _LibraryRow = index.data(Qt.ItemDataRole.UserRole)
        if row is not None and row.kind == "category":
            self._on_category_activated(row.payload)

    def _on_pose_activated(self, entry: PoseFileEntry) -> None:
        self.pose_selected.emit(entry.filepath)

    def _on_pose_clicked(self, index: QModelIndex) -> None:
        row: _LibraryRow = index.data(Qt.ItemDataRole.UserRole)
        if row is None or row.kind != "pose":
            return
        if self.auto_apply_check.isChecked():
            self.pose_selected.emit(row.payload.filepath)

    def _on_thumbnail_ready(self, filepath: str) -> None:
        # Single-row, O(1) refresh; dataChanged repaints just that item.
        self.gallery_panel.model.refresh_path(filepath)

    def _on_category_context(self, category: CategoryInfo, global_position) -> None:
        self._selected_category = category
        menu = QMenu(self)
        menu.addAction(
            self._t("v4.library.set_cover", "Set Cover"),
            self._set_cover_for_current_category,
        )
        menu.exec(global_position)

    def _set_cover_for_current_category(self) -> None:
        category = self._selected_category
        if category is None:
            return
        name = self._display_category_name(category)
        path, _ = QFileDialog.getOpenFileName(
            self,
            self._t(
                "v4.library.cover_dialog",
                "Choose a square cover image for {category}",
                category=name,
            ),
            category.folder_path,
            "Images (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if not path:
            return
        try:
            from PIL import Image, ImageOps

            with Image.open(path) as image:
                fitted = ImageOps.fit(
                    image.convert("RGB"),
                    (512, 512),
                    Image.Resampling.LANCZOS,
                )
                destination = os.path.join(category.folder_path, "cover.jpg")
                fitted.save(destination, "JPEG", quality=90, optimize=True)
            self._provider.clear()
            self.status_message.emit(
                self._t(
                    "v4.library.cover_saved",
                    "Updated cover for {category}",
                    category=name,
                )
            )
            self.cover_changed.emit(category.folder_path)
        except Exception:
            self.status_message.emit(
                self._t("v4.library.cover_error", "Unable to update the cover image.")
            )

    def shutdown(self) -> None:
        self._provider.shutdown()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.shutdown()
        super().closeEvent(event)
