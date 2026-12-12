"""Unity-style rotation handles and the composited stage surface."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QRadialGradient
from PyQt6.QtWidgets import QGridLayout, QWidget

from apc.ui.gizmo_math import (
    _point_to_segment_dist_2d,
    compute_3d_gizmo_ring_geometry,
)
from apc.ui.joints import (
    MAJOR_GIZMO_PROFILE,
    GizmoJointProfile,
)
from apc.ui.stage import (
    StageGeometry,
    StageSoftwareViewport,
    StageViewport,
)


AXIS_COLORS = {
    "x": QColor("#F04444"),
    "y": QColor("#43C86B"),
    "z": QColor("#4EA1FF"),
}
HOVER_COLOR = QColor("#FFD24A")


@dataclass(frozen=True)
class _Hit:
    kind: str
    joint: Optional[str] = None
    axis: Optional[str] = None
    tangent: tuple[float, float] = (1.0, 0.0)
    point: Optional[QPointF] = None
    center: Optional[QPointF] = None


class GizmoOverlay(QWidget):
    """Transparent Unity Scene View-style selection and rotation handle."""

    selection_changed = pyqtSignal(str)
    gizmo_visibility_changed = pyqtSignal(bool)

    def __init__(
        self,
        engine,
        on_camera: Callable[[dict], None],
        on_fit: Optional[Callable[[], None]] = None,
        on_play_pause: Optional[Callable[[], None]] = None,
        sensitivity: float = 0.5,
        profile: Optional[GizmoJointProfile] = None,
        label_resolver: Optional[Callable[[str, str], str]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.engine = engine
        self.on_camera = on_camera
        self.on_fit = on_fit
        self.on_play_pause = on_play_pause
        self.sensitivity = max(0.25, min(1.5, float(sensitivity)))
        self.profile = profile or MAJOR_GIZMO_PROFILE
        self._spec_by_key = self.profile.spec_by_key
        self._pickable_joints = frozenset(self.profile.pickable_joints)
        self.label_resolver = label_resolver
        self.yaw = 0.0
        self.pitch = 0.0
        self.zoom = 1.0
        self.pan_x = 0.0
        self.pan_y = 0.0
        self.axis_lock = "free"
        self.projected: Dict[str, Dict[str, Any]] = {}
        self.selected_joint: Optional[str] = None
        self.hovered_joint: Optional[str] = None
        self.hovered_axis: Optional[str] = None
        self.geometry = StageGeometry.full_widget(self)
        self._drag_mode: Optional[str] = None
        self._drag_joint: Optional[str] = None
        self._drag_axis: Optional[str] = None
        self._drag_axis_spec = None
        self._drag_start_offset = 0.0
        self._drag_center = QPointF()
        self._drag_start_vec = QPointF()
        self._drag_tangent = (1.0, 0.0)
        self._drag_start_pos = QPointF()
        self._last_pos = QPointF()
        self._ring_cache: Dict[tuple, Dict[str, dict]] = {}
        self._gizmo_enabled = True
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def set_projected(self, joints: Dict[str, Dict[str, Any]]) -> None:
        self.projected = dict(joints)
        if self.selected_joint and self.selected_joint not in self.projected:
            self.selected_joint = None
        self._ring_cache.clear()
        self.update()

    def set_stage_geometry(self, geometry: StageGeometry) -> None:
        self.geometry = geometry
        self._ring_cache.clear()
        self.update()

    def set_sensitivity(self, value: float) -> None:
        self.sensitivity = max(0.25, min(1.5, float(value)))

    def set_gizmo_enabled(self, enabled: bool) -> None:
        self._gizmo_enabled = bool(enabled)
        self.update()

    def set_selected_joint(self, joint: str) -> None:
        self.selected_joint = joint or None
        self._ring_cache.clear()
        self.update()

    def camera_payload(self, w: int, h: int) -> Dict[str, float]:
        return {
            "yaw": self.yaw,
            "pitch": self.pitch,
            "zoom": self.zoom,
            "pan_x": self.pan_x,
            "pan_y": self.pan_y,
            "w": w,
            "h": h,
        }

    def _point(self, nx: float, ny: float) -> QPointF:
        return self.geometry.to_widget(nx, ny)

    def _joint_point(self, key: str) -> Optional[QPointF]:
        data = self.projected.get(key)
        if not data:
            return None
        return self._point(float(data["nx"]), float(data["ny"]))

    def _handle_radius(self) -> float:
        size = min(self.geometry.display_rect.width(), self.geometry.display_rect.height())
        return max(46.0, min(64.0, size * 0.12))

    def _selected_spec(self):
        return self._spec_by_key.get(self.selected_joint or "")

    def _rings(self) -> Dict[str, dict]:
        joint = self.selected_joint
        spec = self._selected_spec()
        center = self._joint_point(joint) if joint else None
        data = self.projected.get(joint or "", {})
        if not joint or spec is None or center is None or not data:
            return {}
        axes = data.get("axes", {})
        offsets = tuple(
            round(float(self.engine.get_channel_offset(ax.channel_id)), 3)
            for ax in spec.axes
        )
        key = (
            joint,
            round(center.x(), 2),
            round(center.y(), 2),
            round(self._handle_radius(), 2),
            tuple(tuple(round(float(v), 3) for v in axes.get(ax.axis_key, (0, 0, 1))) for ax in spec.axes),
            offsets,
            self.axis_lock,
        )
        cached = self._ring_cache.get(key)
        if cached is not None:
            return cached
        result: Dict[str, dict] = {}
        for ax, offset in zip(spec.axes, offsets):
            if self.axis_lock not in ("free", ax.axis_key):
                continue
            normal = axes.get(
                ax.axis_key,
                (1.0, 0.0, 0.0)
                if ax.axis_key == "x"
                else ((0.0, 1.0, 0.0) if ax.axis_key == "y" else (0.0, 0.0, 1.0)),
            )
            result[ax.axis_key] = compute_3d_gizmo_ring_geometry(
                center.x(),
                center.y(),
                self._handle_radius(),
                tuple(float(v) for v in normal),
                offset_norm=offset,
                num_segments=48,
            )
        self._ring_cache = {key: result}
        return result

    def _hit(self, pos: QPointF) -> _Hit:
        spec = self._selected_spec()
        center = self._joint_point(self.selected_joint) if self.selected_joint else None
        rings = self._rings()
        if spec is not None and center is not None and rings:
            for axis, geometry in rings.items():
                hx, hy = geometry["handle_pos"]
                if math.hypot(pos.x() - hx, pos.y() - hy) <= 13.0:
                    return _Hit("ring", self.selected_joint, axis, geometry["tangent"], QPointF(hx, hy), center)
            best_axis = None
            best_dist = 11.0
            best_tangent = (1.0, 0.0)
            best_point = pos
            for axis, geometry in rings.items():
                points = geometry["pts"]
                tangents = geometry["tangents"]
                for index in range(len(points)):
                    p0 = points[index]
                    p1 = points[(index + 1) % len(points)]
                    dist, cx, cy, t = _point_to_segment_dist_2d(
                        pos.x(), pos.y(), p0[0], p0[1], p1[0], p1[1]
                    )
                    pz = (1.0 - t) * p0[2] + t * p1[2]
                    effective = dist if pz >= -0.08 else dist + 4.5
                    if effective < best_dist:
                        t0 = tangents[index]
                        t1 = tangents[(index + 1) % len(tangents)]
                        tx = (1.0 - t) * t0[0] + t * t1[0]
                        ty = (1.0 - t) * t0[1] + t * t1[1]
                        length = math.hypot(tx, ty)
                        best_axis = axis
                        best_dist = effective
                        best_point = QPointF(cx, cy)
                        best_tangent = (tx / length, ty / length) if length > 1e-5 else t0
            if best_axis is not None:
                return _Hit("ring", self.selected_joint, best_axis, best_tangent, best_point, center)
            if math.hypot(pos.x() - center.x(), pos.y() - center.y()) <= self._handle_radius() * 0.88:
                return _Hit("free", self.selected_joint, "free", (1.0, 0.0), center, center)

        nearest_joint = None
        nearest_dist = 15.0
        for joint in self._pickable_joints:
            point = self._joint_point(joint)
            if point is None:
                continue
            distance = math.hypot(pos.x() - point.x(), pos.y() - point.y())
            if distance <= nearest_dist:
                nearest_joint = joint
                nearest_dist = distance
        if nearest_joint:
            return _Hit("joint", nearest_joint, point=self._joint_point(nearest_joint))

        nearest_joint = None
        nearest_dist = 9.0
        for parent, child in self.profile.links:
            p0 = self._joint_point(parent)
            p1 = self._joint_point(child)
            if p0 is None or p1 is None:
                continue
            dist, cx, cy, _ = _point_to_segment_dist_2d(pos.x(), pos.y(), p0.x(), p0.y(), p1.x(), p1.y())
            if dist <= nearest_dist:
                nearest_dist = dist
                nearest_joint = child
                nearest_point = QPointF(cx, cy)
        if nearest_joint:
            return _Hit("joint", nearest_joint, point=nearest_point)
        return _Hit("none", point=pos)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.setFocus()
        pos = event.position()
        self._last_pos = pos
        if event.button() == Qt.MouseButton.RightButton or (
            event.button() == Qt.MouseButton.LeftButton
            and event.modifiers() & Qt.KeyboardModifier.AltModifier
        ):
            self._drag_mode = "orbit"
            self._drag_start_pos = pos
            return
        if event.button() == Qt.MouseButton.MiddleButton:
            self._drag_mode = "pan"
            self._drag_start_pos = pos
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        hit = self._hit(pos)
        if hit.kind in ("ring", "free"):
            self._begin_tune(hit)
        elif hit.kind == "joint":
            self.selected_joint = hit.joint
            self.selection_changed.emit(hit.joint or "")
            self._ring_cache.clear()
            self.update()
        else:
            self.selected_joint = None
            self._ring_cache.clear()
            self.update()

    def _begin_tune(self, hit: _Hit) -> None:
        self._drag_mode = "tune"
        self._drag_joint = hit.joint
        self._drag_axis = hit.axis
        self._drag_center = hit.center or QPointF()
        self._drag_start_pos = hit.point or QPointF()
        self._drag_start_vec = hit.point - self._drag_center if hit.point else QPointF()
        self._drag_tangent = hit.tangent
        spec = self._spec_by_key.get(hit.joint or "")
        self._drag_axis_spec = next((ax for ax in spec.axes if ax.axis_key == hit.axis), None) if spec else None
        self._drag_start_offset = (
            float(self.engine.get_channel_offset(self._drag_axis_spec.channel_id))
            if self._drag_axis_spec is not None
            else 0.0
        )
        if hit.kind == "free" and spec is not None:
            self._free_specs = {ax.axis_key: ax for ax in spec.axes}
            self._free_start_offsets = {
                ax.axis_key: float(self.engine.get_channel_offset(ax.channel_id))
                for ax in spec.axes
            }

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        if self._drag_mode is None:
            hit = self._hit(pos)
            hover_joint = hit.joint if hit.kind in ("ring", "free", "joint") else None
            hover_axis = hit.axis if hit.kind == "ring" else None
            if hover_joint != self.hovered_joint or hover_axis != self.hovered_axis:
                self.hovered_joint = hover_joint
                self.hovered_axis = hover_axis
                if hover_axis:
                    self.setCursor(Qt.CursorShape.PointingHandCursor)
                elif hover_joint:
                    self.setCursor(Qt.CursorShape.PointingHandCursor)
                else:
                    self.setCursor(Qt.CursorShape.ArrowCursor)
                tooltip = ""
                if hover_joint and hover_joint in self._spec_by_key:
                    spec = self._spec_by_key[hover_joint]
                    tooltip = (
                        self.label_resolver(spec.label_key, spec.fallback_en)
                        if self.label_resolver is not None
                        else spec.fallback_en
                    )
                self.setToolTip(tooltip)
                self.update()
            self._last_pos = pos
            return

        delta = pos - self._last_pos
        self._last_pos = pos
        if self._drag_mode == "orbit":
            self.yaw = ((self.yaw + delta.x() * 0.35 + 180.0) % 360.0) - 180.0
            self.pitch = max(-60.0, min(60.0, self.pitch + delta.y() * 0.28))
            self._emit_camera()
        elif self._drag_mode == "pan":
            self.pan_x += delta.x()
            self.pan_y += delta.y()
            self._emit_camera()
        elif self._drag_mode == "tune":
            self._move_tune(pos, event.modifiers())
        self.update()

    def _move_tune(self, pos: QPointF, modifiers: Qt.KeyboardModifier) -> None:
        if self._drag_joint not in self.projected:
            return
        spec = self._spec_by_key.get(self._drag_joint or "")
        if spec is None:
            return
        if self._drag_axis == "free":
            rings = self._rings()
            total = pos - self._drag_start_pos
            full_px = max(90.0, self._handle_radius() * 3.0 / max(0.25, self.sensitivity))
            for axis in ("x", "y"):
                ax = getattr(self, "_free_specs", {}).get(axis)
                if ax is None:
                    continue
                ring = rings.get(axis)
                tangent = ring["front_tangent"] if ring else ((1.0, 0.0) if axis == "y" else (0.0, -1.0))
                projected = total.x() * tangent[0] + total.y() * tangent[1]
                value = getattr(self, "_free_start_offsets", {}).get(axis, 0.0) + projected / full_px * ax.drag_sign
                self.engine.set_channel_offset(ax.channel_id, max(-1.0, min(1.0, value)), transmit_now=False)
            self.engine.transmit_current_state()
            self._emit_camera()
            return
        if self._drag_axis_spec is None:
            return
        current_vec = pos - self._drag_center
        axis = self._drag_axis_spec
        if current_vec.manhattanLength() < 8 or self._drag_start_vec.manhattanLength() < 8:
            tangent = self._drag_tangent
            projected = (
                (pos.x() - self._drag_start_pos.x()) * tangent[0]
                + (pos.y() - self._drag_start_pos.y()) * tangent[1]
            )
            delta_norm = (
                projected
                / max(60.0, self._handle_radius() * 3.0)
                * self.sensitivity
                * axis.drag_sign
            )
        else:
            cross = self._drag_start_vec.x() * current_vec.y() - self._drag_start_vec.y() * current_vec.x()
            dot = self._drag_start_vec.x() * current_vec.x() + self._drag_start_vec.y() * current_vec.y()
            angle_deg = math.degrees(math.atan2(cross, dot))
            ccw = QPointF(-self._drag_start_vec.y(), self._drag_start_vec.x())
            direction = 1.0 if self._drag_tangent[0] * ccw.x() + self._drag_tangent[1] * ccw.y() >= 0 else -1.0
            delta_norm = (
                angle_deg
                / max(1.0, axis.deg_scale)
                * direction
                * self.sensitivity
                * axis.drag_sign
            )
        if modifiers & Qt.KeyboardModifier.ShiftModifier:
            delta_norm *= 0.25
        value = max(-1.0, min(1.0, self._drag_start_offset + delta_norm))
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            snapped = round((value * axis.deg_scale) / 5.0) * 5.0
            value = max(-1.0, min(1.0, snapped / max(1.0, axis.deg_scale)))
        self.engine.set_channel_offset(axis.channel_id, value, transmit_now=True)
        self._emit_camera()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_mode = None
        self._drag_joint = None
        self._drag_axis = None
        self._drag_axis_spec = None
        self.update()

    def wheelEvent(self, event) -> None:  # noqa: N802
        step = 0.05 if event.angleDelta().y() > 0 else -0.05
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            step *= 0.2
        self.zoom = max(0.45, min(3.2, self.zoom + step))
        self._emit_camera()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        hit = self._hit(event.position())
        if hit.joint and hit.joint in self._spec_by_key:
            spec = self._spec_by_key[hit.joint]
            self.engine.reset_channel_offsets(spec.all_channel_ids, transmit_now=True)
            self._emit_camera()
        else:
            self.reset_view()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key == Qt.Key.Key_R:
            self.reset_view()
        elif key == Qt.Key.Key_F:
            self.fit_view()
        elif key == Qt.Key.Key_G:
            self._gizmo_enabled = not self._gizmo_enabled
            self.gizmo_visibility_changed.emit(self._gizmo_enabled)
            self.update()
        elif key == Qt.Key.Key_X:
            self.axis_lock = "free" if self.axis_lock == "x" else "x"
            self._ring_cache.clear()
            self.update()
        elif key == Qt.Key.Key_Y:
            self.axis_lock = "free" if self.axis_lock == "y" else "y"
            self._ring_cache.clear()
            self.update()
        elif key == Qt.Key.Key_Z:
            self.axis_lock = "free" if self.axis_lock == "z" else "z"
            self._ring_cache.clear()
            self.update()
        elif key == Qt.Key.Key_Escape:
            self.axis_lock = "free"
            self._drag_mode = None
            self._ring_cache.clear()
            self.update()
        elif key == Qt.Key.Key_Space and self.on_play_pause is not None:
            self.on_play_pause()

    def reset_view(self) -> None:
        self.yaw = 0.0
        self.pitch = 0.0
        self.zoom = 1.0
        self.pan_x = 0.0
        self.pan_y = 0.0
        self._emit_camera()

    def fit_view(self) -> None:
        self.reset_view()
        if self.on_fit is not None:
            self.on_fit()

    def _emit_camera(self) -> None:
        self.on_camera(self.camera_payload(max(1, self.width()), max(1, self.height())))

    def _local_links(self):
        if self.selected_joint is None:
            return []
        return [link for link in self.profile.links if self.selected_joint in link]

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        if not self._gizmo_enabled:
            return
        if self.profile.show_all_nodes:
            for parent, child in self.profile.links:
                p0 = self._joint_point(parent)
                p1 = self._joint_point(child)
                if p0 and p1:
                    painter.setPen(QPen(QColor(155, 171, 198, 70), 1.0))
                    painter.drawLine(p0, p1)
            for joint in self._pickable_joints:
                point = self._joint_point(joint)
                if point:
                    painter.setPen(QPen(QColor(220, 231, 247, 125), 1.0))
                    painter.setBrush(QColor(34, 43, 58, 190))
                    painter.drawEllipse(point, 3.4, 3.4)
        if self.hovered_joint and self.hovered_joint != self.selected_joint:
            point = self._joint_point(self.hovered_joint)
            if point:
                painter.setPen(QPen(QColor(255, 255, 255, 120), 1.0))
                painter.setBrush(QColor(255, 255, 255, 50))
                painter.drawEllipse(point, 5, 5)
        if self.selected_joint is None:
            return
        for parent, child in self._local_links():
            p0 = self._joint_point(parent)
            p1 = self._joint_point(child)
            if p0 and p1:
                painter.setPen(QPen(QColor(220, 226, 238, 105), 1.4))
                painter.drawLine(p0, p1)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(0, 229, 163, 150))
                painter.drawEllipse(p0, 3.0, 3.0)
                painter.drawEllipse(p1, 3.0, 3.0)

        center = self._joint_point(self.selected_joint)
        spec = self._selected_spec()
        if center is None or spec is None:
            return
        radius = self._handle_radius()
        ball = QRadialGradient(center, radius)
        ball.setColorAt(0.0, QColor(230, 236, 247, 44))
        ball.setColorAt(0.62, QColor(170, 184, 207, 18))
        ball.setColorAt(1.0, QColor(100, 112, 135, 0))
        painter.setPen(QPen(QColor(230, 236, 247, 72), 1.0))
        painter.setBrush(ball)
        painter.drawEllipse(center, radius, radius)

        rings = self._rings()
        for axis, geometry in rings.items():
            active = self.hovered_axis == axis or (
                self._drag_mode == "tune" and self._drag_axis == axis
            )
            color = QColor(HOVER_COLOR) if active else QColor(AXIS_COLORS[axis])
            points = geometry["pts"]
            for index in range(len(points)):
                p0 = points[index]
                p1 = points[(index + 1) % len(points)]
                z_avg = (p0[2] + p1[2]) * 0.5
                segment = QColor(color)
                segment.setAlpha(235 if active else (185 if z_avg >= -0.08 else 58))
                painter.setPen(QPen(segment, 2.6 if active else (2.1 if z_avg >= -0.08 else 1.0)))
                painter.drawLine(QPointF(p0[0], p0[1]), QPointF(p1[0], p1[1]))
            hx, hy = geometry["handle_pos"]
            handle_color = QColor(color)
            painter.setPen(QPen(QColor(20, 24, 32, 220), 1.5))
            painter.setBrush(handle_color)
            painter.drawEllipse(QPointF(hx, hy), 6.0 if active else 5.0, 6.0 if active else 5.0)
            font = QFont("Microsoft JhengHei UI")
            font.setPixelSize(10)
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(handle_color)
            dx = hx - center.x()
            dy = hy - center.y()
            norm = max(1.0, math.hypot(dx, dy))
            painter.drawText(
                QPointF(hx + dx / norm * 12 - 4, hy + dy / norm * 12 + 3),
                axis.upper(),
            )

        painter.setPen(QPen(QColor(255, 255, 255, 120), 1.0))
        painter.setBrush(QColor(28, 32, 42, 140))
        painter.drawEllipse(center, 6, 6)
        builder = []
        for ax in spec.axes:
            value = float(self.engine.get_channel_offset(ax.channel_id)) * ax.deg_scale
            builder.append(f"{ax.axis_key.upper()} {value:+.1f}°")
        display_label = (
            self.label_resolver(spec.label_key, spec.fallback_en)
            if self.label_resolver is not None
            else spec.fallback_en
        )
        label = f"{display_label}  |  {'   '.join(builder)}"
        font = QFont("Microsoft JhengHei UI")
        font.setPixelSize(11)
        font.setBold(True)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        text_width = metrics.horizontalAdvance(label)
        text_height = metrics.height()
        label_rect = QRectF(
            center.x() - text_width / 2 - 8,
            center.y() - radius - text_height - 14,
            text_width + 16,
            text_height + 6,
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(17, 20, 27, 190))
        painter.drawRoundedRect(label_rect, 5, 5)
        painter.setPen(QColor(230, 236, 247))
        painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, label)


class StageSurface(QWidget):
    """Stacks the active viewport and the transparent Unity handle overlay."""

    resized = pyqtSignal()

    def __init__(
        self,
        engine,
        on_camera: Callable[[dict], None],
        on_fit: Optional[Callable[[], None]] = None,
        on_play_pause: Optional[Callable[[], None]] = None,
        sensitivity: float = 0.5,
        profile: Optional[GizmoJointProfile] = None,
        label_resolver: Optional[Callable[[str, str], str]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._layout = QGridLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self.gizmo = GizmoOverlay(
            engine,
            on_camera,
            on_fit=on_fit,
            on_play_pause=on_play_pause,
            sensitivity=sensitivity,
            profile=profile,
            label_resolver=label_resolver,
            parent=self,
        )
        self.viewport = StageViewport(engine, self)
        self._install_viewport(self.viewport)

    def _install_viewport(self, viewport: QWidget) -> None:
        self._layout.addWidget(viewport, 0, 0)
        self._layout.addWidget(self.gizmo, 0, 0)
        viewport.resized.connect(self._on_viewport_resized)
        if hasattr(viewport, "joints_ready"):
            viewport.joints_ready.connect(self._on_native_joints)
        self.viewport = viewport
        self.gizmo.raise_()

    def set_viewport(self, viewport: QWidget) -> None:
        old = self.viewport
        self._layout.removeWidget(old)
        old.setParent(None)
        old.deleteLater()
        self._install_viewport(viewport)
        self._on_viewport_resized()

    def _on_native_joints(self, joints: dict) -> None:
        self.gizmo.set_stage_geometry(StageGeometry.full_widget(self.viewport))
        self.gizmo.set_projected(joints)

    def _on_viewport_resized(self) -> None:
        if isinstance(self.viewport, StageSoftwareViewport):
            self.gizmo.set_stage_geometry(self.viewport.content_geometry())
        else:
            self.gizmo.set_stage_geometry(StageGeometry.full_widget(self.viewport))
        self.resized.emit()

    def display_frame(self, image, joints: dict) -> None:
        self.viewport.set_frame(image)
        if isinstance(self.viewport, StageSoftwareViewport):
            self.gizmo.set_stage_geometry(self.viewport.content_geometry())
        else:
            self.gizmo.set_stage_geometry(StageGeometry.full_widget(self.viewport))
        self.gizmo.set_projected(dict(joints))

    def set_camera(self, payload: dict) -> None:
        if isinstance(self.viewport, StageViewport):
            self.viewport.set_camera(payload)

