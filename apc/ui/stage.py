"""Real-time stage viewport and interaction overlay."""

from __future__ import annotations

import ctypes
import os
from dataclasses import dataclass
from typing import Any, Dict, Optional

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QImage, QPainter, QColor, QPen, QSurfaceFormat
from PyQt6.QtOpenGLWidgets import QOpenGLWidget
from PyQt6.QtWidgets import QWidget


@dataclass(frozen=True)
class StageGeometry:
    display_rect: QRectF
    widget_size: QSize
    source_size: QSize

    @classmethod
    def full_widget(cls, widget: QWidget, source_size: Optional[QSize] = None) -> "StageGeometry":
        size = QSize(max(1, widget.width()), max(1, widget.height()))
        return cls(QRectF(0, 0, size.width(), size.height()), size, source_size or size)

    @classmethod
    def fitted_image(cls, widget: QWidget, source_size: QSize) -> "StageGeometry":
        widget_size = QSize(max(1, widget.width()), max(1, widget.height()))
        if source_size.width() <= 0 or source_size.height() <= 0:
            return cls.full_widget(widget, source_size)
        scale = min(
            widget_size.width() / source_size.width(),
            widget_size.height() / source_size.height(),
        )
        width = source_size.width() * scale
        height = source_size.height() * scale
        x = (widget_size.width() - width) * 0.5
        y = (widget_size.height() - height) * 0.5
        return cls(QRectF(x, y, width, height), widget_size, source_size)

    def to_widget(self, nx: float, ny: float) -> QPointF:
        return QPointF(
            self.display_rect.x() + float(nx) * self.display_rect.width(),
            self.display_rect.y() + float(ny) * self.display_rect.height(),
        )

    def to_normalized(self, point: QPointF) -> tuple[float, float]:
        width = max(1e-6, self.display_rect.width())
        height = max(1e-6, self.display_rect.height())
        return (
            (point.x() - self.display_rect.x()) / width,
            (point.y() - self.display_rect.y()) / height,
        )


class StageViewport(QOpenGLWidget):
    """Native OpenGL stage: skinned vertices are uploaded each frame, never read back."""

    joints_ready = pyqtSignal(dict)
    resized = pyqtSignal()

    def __init__(
        self,
        engine=None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.camera: Dict[str, float] = {}
        self.context_valid = False
        self.native_error = ""
        self._program = None
        self._vbo_pos = None
        self._vbo_color = None
        self._ebo_single = None
        self._ebo_double = None
        self._single_index_count = 0
        self._double_index_count = 0
        self._model_id = None
        self._functions = None
        self._gl_draw_elements = None
        self.include_joints = True
        surface_format = QSurfaceFormat()
        surface_format.setVersion(4, 1)
        surface_format.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
        self.setFormat(surface_format)

    def set_camera(self, payload: Dict[str, float]) -> None:
        self.camera = payload
        self.update()

    @staticmethod
    def depth_from_camera_z(camera_z, center_z, span) -> Any:
        """Convert camera Z (larger is closer) into OpenGL depth (smaller is closer)."""
        import numpy as np

        values = np.asarray(camera_z, dtype=np.float32)
        normalized = (values - float(center_z)) / max(0.01, float(span)) + 0.5
        depth = 1.0 - normalized
        return depth.item() if depth.ndim == 0 else depth

    def initializeGL(self) -> None:
        try:
            from PyQt6.QtOpenGL import (
                QOpenGLFunctions_4_1_Core,
                QOpenGLShader,
                QOpenGLShaderProgram,
            )

            self._functions = QOpenGLFunctions_4_1_Core()
            if not self._functions.initializeOpenGLFunctions():
                raise RuntimeError("OpenGL 4.1 core profile unavailable")
            if os.name == "nt":
                draw_elements = ctypes.windll.opengl32.glDrawElements
                draw_elements.argtypes = [
                    ctypes.c_uint,
                    ctypes.c_int,
                    ctypes.c_uint,
                    ctypes.c_void_p,
                ]
                draw_elements.restype = None
                self._gl_draw_elements = draw_elements
            from PyQt6.QtOpenGL import QOpenGLVertexArrayObject

            self._vao = QOpenGLVertexArrayObject()
            self._vao.create()
            self._vao.bind()
            vertex = """
                #version 330 core
                layout(location = 0) in vec3 a_pos;
                layout(location = 1) in vec3 a_color;
                uniform vec2 u_res;
                out vec3 v_color;
                void main() {
                    vec2 ndc = (a_pos.xy / u_res) * 2.0 - 1.0;
                    gl_Position = vec4(ndc.x, -ndc.y, a_pos.z * 2.0 - 1.0, 1.0);
                    v_color = a_color;
                }
            """
            fragment = """
                #version 330 core
                in vec3 v_color;
                out vec4 frag_color;
                void main() { frag_color = vec4(v_color, 1.0); }
            """
            program = QOpenGLShaderProgram(self)
            program.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex, vertex)
            program.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Fragment, fragment)
            program.link()
            program.bind()
            self._program = program
            self._functions.glEnable(0x0B71)  # GL_DEPTH_TEST
            self._functions.glDepthFunc(0x0203)  # GL_LEQUAL
            self._functions.glDepthMask(True)
            self._functions.glEnable(0x0B44)  # GL_CULL_FACE
            self._functions.glCullFace(0x0405)  # GL_BACK
            self._functions.glFrontFace(0x0901)  # GL_CCW
            self.context_valid = True
        except Exception as exc:
            self.native_error = str(exc)
            self.context_valid = False

    def set_frame(self, image: Optional[QImage]) -> None:
        return  # Native GL path renders from the engine state, not an uploaded image.

    def _ensure_buffers(self, model) -> bool:
        from PyQt6.QtOpenGL import QOpenGLBuffer

        uc = model.unified_cache
        if uc is None or uc.get("n_verts", 0) == 0:
            return False
        if self._model_id == id(model) and self._vbo_pos is not None:
            return True
        self._program.bind()
        self._vbo_pos = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        self._vbo_pos.create()
        self._vbo_pos.bind()
        self._vbo_pos.allocate(uc["n_verts"] * 3 * 4)
        self._program.enableAttributeArray(0)
        self._program.setAttributeBuffer(0, 0x1406, 0, 3, 0)

        self._vbo_color = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        self._vbo_color.create()
        self._vbo_color.bind()
        self._vbo_color.allocate(uc["n_verts"] * 3 * 4)
        self._program.enableAttributeArray(1)
        self._program.setAttributeBuffer(1, 0x1406, 0, 3, 0)

        indices = uc.get("tri_indices_flat")
        if indices is None:
            return False
        import numpy as np

        triangles = np.asarray(indices, dtype=np.uint32).reshape(-1, 3)
        double_sided = np.asarray(
            uc.get(
                "tri_double_sided",
                np.zeros(len(triangles), dtype=bool),
            ),
            dtype=bool,
        )
        if len(double_sided) != len(triangles):
            double_sided = np.zeros(len(triangles), dtype=bool)
        single_indices = np.ascontiguousarray(triangles[~double_sided].reshape(-1))
        double_indices = np.ascontiguousarray(triangles[double_sided].reshape(-1))
        self._ebo_single = self._upload_indices(single_indices)
        self._ebo_double = self._upload_indices(double_indices)
        self._single_index_count = int(len(single_indices))
        self._double_index_count = int(len(double_indices))
        self._model_id = id(model)
        return True

    @staticmethod
    def _upload_indices(indices):
        if len(indices) == 0:
            return None
        from PyQt6.QtOpenGL import QOpenGLBuffer

        buffer = QOpenGLBuffer(QOpenGLBuffer.Type.IndexBuffer)
        buffer.create()
        buffer.bind()
        index_bytes = bytes(indices.astype("u4").data)
        buffer.allocate(len(index_bytes))
        buffer.write(0, index_bytes, len(index_bytes))
        return buffer

    def paintGL(self) -> None:
        if not self.context_valid:
            return
        try:
            from math import cos, radians, sin

            import numpy as np

            from apc.rendering import (
                GLOBAL_GPU_ACCEL,
                GLOBAL_POSE_THUMB_SERVICE,
                apply_eye_look_overrides,
                map_93_channels_to_vrm_node_rotations,
            )

            self._functions.glViewport(0, 0, self.width(), self.height())
            self._functions.glClearColor(0.09, 0.10, 0.13, 1.0)
            self._functions.glClear(0x4000 | 0x0100)  # GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT
            self._vao.bind()

            renderer = GLOBAL_POSE_THUMB_SERVICE.renderer
            if renderer is None:
                return
            model = renderer.ensure_vrm_loaded()
            if model is None or not self._ensure_buffers(model):
                return
            channels = dict(self.engine.current_values) if self.engine is not None else {}
            overrides, hips = map_93_channels_to_vrm_node_rotations(model, channels)
            apply_eye_look_overrides(model, overrides, 0.0, 0.0)
            global_mats = model.compute_global_node_matrices(overrides, hips_pos_offset=hips)

            fz = model.forward_sign_z
            base_yaw = (180.0 - 16.0) if fz < 0 else -16.0
            yaw_rad = radians(base_yaw + float(self.camera.get("yaw", 0.0)))
            pitch_rad = radians(max(-65.0, min(65.0, 8.0 + float(self.camera.get("pitch", 0.0)))))
            cy, sy = cos(yaw_rad), sin(yaw_rad)
            cp, sp = cos(pitch_rad), sin(pitch_rad)
            rot_y = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float32)
            rot_x = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]], dtype=np.float32)
            cam_rot = rot_x @ rot_y
            light = np.array([0.32, 0.55, 0.77], dtype=np.float32)
            cam_pos, _, vertex_shade = GLOBAL_GPU_ACCEL.skin_and_shade_unified_vrm(
                model,
                global_mats,
                cam_rot,
                light,
                return_vertex_shade=True,
            )
            min_pt = cam_pos.min(axis=0)
            max_pt = cam_pos.max(axis=0)
            focus_hand = str(self.camera.get("focus_hand", "") or "").lower()
            center, span_x, span_y, _ = renderer._resolve_stage_camera_framing(
                model,
                cam_rot,
                min_pt,
                max_pt,
                True,
                focus_hand=focus_hand,
                global_mats=global_mats,
            )
            fit = min((self.width() * 0.94) / span_x, (self.height() * 0.94) / span_y)
            fit *= max(0.45, min(3.2, float(self.camera.get("zoom", 1.0))))
            x_sign = -1.0 if self.camera.get("mirror", False) else 1.0
            sx = self.width() * 0.5 + (cam_pos[:, 0] - center[0]) * fit * x_sign
            sy = self.height() * 0.5 - (cam_pos[:, 1] - center[1]) * fit
            sx = sx + float(self.camera.get("pan_x", 0.0))
            sy = sy + float(self.camera.get("pan_y", 0.0))
            # Camera-space Z grows toward the viewer. OpenGL depth grows away
            # from it, so invert the normalized value before depth testing.
            sz = np.asarray(
                self.depth_from_camera_z(cam_pos[:, 2], center[2], span_x),
                dtype=np.float32,
            )
            positions = np.stack([sx, sy, np.clip(sz, 0, 1)], axis=1).astype(np.float32)
            colors = (
                model.unified_cache["vertex_rgb_unit"] * vertex_shade[:, None]
            ).astype(np.float32)

            self._program.bind()
            self._program.setUniformValue("u_res", float(self.width()), float(self.height()))
            self._vbo_pos.bind()
            self._vbo_pos.write(0, bytes(positions.data), positions.nbytes)
            self._vbo_color.bind()
            self._vbo_color.write(0, bytes(colors.data), colors.nbytes)
            if self._gl_draw_elements is not None:
                if self._ebo_single is not None and self._single_index_count:
                    self._functions.glEnable(0x0B44)  # GL_CULL_FACE
                    self._functions.glFrontFace(
                        0x0900 if self.camera.get("mirror", False) else 0x0901
                    )
                    self._ebo_single.bind()
                    self._gl_draw_elements(
                        0x0004,  # GL_TRIANGLES
                        self._single_index_count,
                        0x1405,  # GL_UNSIGNED_INT
                        ctypes.c_void_p(0),
                    )
                if self._ebo_double is not None and self._double_index_count:
                    self._functions.glDisable(0x0B44)
                    self._ebo_double.bind()
                    self._gl_draw_elements(
                        0x0004,  # GL_TRIANGLES
                        self._double_index_count,
                        0x1405,  # GL_UNSIGNED_INT
                        ctypes.c_void_p(0),
                    )
                    self._functions.glEnable(0x0B44)
            self._program.release()
            if self.include_joints:
                joints = renderer._compute_joint_screen_dict_from_mats(
                    model,
                    global_mats,
                    cam_rot,
                    min_pt,
                    max_pt,
                    sw=self.width(),
                    sh=self.height(),
                    zoom=float(self.camera.get("zoom", 1.0)),
                    mirror_view=bool(self.camera.get("mirror", False)),
                    ch_values=channels,
                    overrides=overrides,
                    stabilize_stage_camera=True,
                    pan_x_px=float(self.camera.get("pan_x", 0.0)),
                    pan_y_px=float(self.camera.get("pan_y", 0.0)),
                    focus_hand=focus_hand,
                )
                self.joints_ready.emit(joints)
        except Exception as exc:
            self.native_error = str(exc)
            self.context_valid = False

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.resized.emit()


class StageSoftwareViewport(QWidget):
    """QImage fallback used when an OpenGL context cannot be created."""

    resized = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._image: Optional[QImage] = None

    def set_frame(self, image: Optional[QImage]) -> None:
        if image is not None and not image.isNull():
            self._image = image
            self.update()

    def content_geometry(self) -> StageGeometry:
        image = self._image
        if image is None or image.isNull():
            return StageGeometry.full_widget(self)
        return StageGeometry.fitted_image(self, image.size())

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#17191f"))
        if self._image is not None:
            rect = self._image.rect()
            scale = min(self.width() / max(1, rect.width()), self.height() / max(1, rect.height()))
            dw, dh = rect.width() * scale, rect.height() * scale
            x0, y0 = (self.width() - dw) / 2, (self.height() - dh) / 2
            painter.drawImage(QPointF(x0, y0), self._image.scaled(
                max(1, int(dw)), max(1, int(dh)),
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.resized.emit()


