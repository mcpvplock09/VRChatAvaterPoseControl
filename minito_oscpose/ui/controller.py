"""Application controller wiring core services to the Qt UI."""

from __future__ import annotations

import os
import threading
from typing import Any, Dict, Optional

from PyQt6.QtCore import QObject, pyqtSignal

from minito_oscpose.config import ConfigStore
from minito_oscpose.core.osc import MinitoOSCClient
from minito_oscpose.core.stream import TDMStreamEngine
from minito_oscpose.formats import parse_animation
from minito_oscpose.i18n import Translator
from minito_oscpose.library import AnimationRepository, scan_all_three_source_tabs
from minito_oscpose.paths import get_application_base_dir
from minito_oscpose.rendering.quality import AdaptiveQuality


class MainController(QObject):
    frame_ready = pyqtSignal(object, dict)
    status = pyqtSignal(str)
    library_ready = pyqtSignal(dict)
    pose_changed = pyqtSignal(str)
    language_changed = pyqtSignal(str)

    def __init__(self, config_store: ConfigStore) -> None:
        super().__init__()
        self.config_store = config_store
        self.settings = config_store.load()
        self.translator = Translator(self.settings.ui.language)
        self.osc = MinitoOSCClient(self.settings.osc.host, self.settings.osc.port)
        self.engine = TDMStreamEngine(self.osc)
        self.engine.loop = self.settings.playback.loop
        self.engine.use_natural_rest_fallback = self.settings.playback.natural_rest
        self.quality = AdaptiveQuality(
            cap=self.settings.stage.quality_cap,
            target_fps=self.settings.stage.target_fps,
            enabled=self.settings.stage.resolution == "auto",
        )

        root = self.settings.library.root.strip()
        self.library_root = root or str(get_application_base_dir() / "AvaterPose")
        os.makedirs(self.library_root, exist_ok=True)
        self.repository = AnimationRepository(parse_fn=parse_animation, base_dir=self.library_root)
        self.tabs: Dict[str, Any] = {}
        self.active_tab = "UnityAnim"
        self.current_pose_path: Optional[str] = None
        self.current_pose_name = "No Pose Loaded"
        self.eye_yaw_deg = 0.0
        self.eye_pitch_deg = 0.0
        self.native_stage = False

        self._mailbox: Optional[dict] = None
        self._mailbox_lock = threading.Lock()
        self._mailbox_event = threading.Event()
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._render_loop, daemon=True)
        self._thread.start()

    def scan(self) -> None:
        try:
            self.tabs = scan_all_three_source_tabs(self.library_root)
        except OSError as exc:
            self.status.emit(str(exc))
            self.tabs = {}
        self.library_ready.emit(self.tabs)

    def categories(self, tab: str):
        return self.tabs.get(tab, [])

    def tr(self, key: str, default_en: str, **kwargs: object) -> str:
        return self.translator.tr(key, default_en, **kwargs)

    def set_language(self, language: str) -> None:
        self.translator.set_language(language)
        self.settings.ui.language = self.translator.language
        self.config_store.save()
        self.language_changed.emit(self.translator.language)

    def set_source_tab(self, tab: str) -> None:
        self.active_tab = tab
        self.library_ready.emit(self.tabs)

    def load_pose(self, path: str, autoplay: bool = True) -> None:
        try:
            parsed = self.repository.load(path, pose_root=self.library_root)
        except Exception as exc:
            self.status.emit(
                self.tr(
                    "v4.status.pose_load_failed",
                    "Unable to load pose: {error}",
                    error=str(exc),
                )
            )
            return
        try:
            from minito_oscpose.rendering import GLOBAL_POSE_THUMB_SERVICE

            GLOBAL_POSE_THUMB_SERVICE.renderer.reset_stage_camera_anchor()
        except Exception:
            pass
        self.engine.is_playing = False
        self.engine.load_animation(parsed, force_resync=True)
        self.current_pose_path = path
        self.current_pose_name = parsed.name
        self.record_pose_used(path)
        if autoplay and parsed.duration > 0.05:
            self.engine.is_playing = True
        self._mark_dirty()
        self.pose_changed.emit(parsed.name)

    def record_pose_used(self, path: str) -> None:
        recent = [path] + [
            item
            for item in self.settings.library.recent_pose_paths
            if item != path and os.path.isfile(item)
        ]
        self.settings.library.recent_pose_paths = recent[:50]
        self.config_store.save()

    def record_category_used(self, folder_path: str) -> None:
        recent = [folder_path] + [
            item
            for item in self.settings.library.recent_category_paths
            if item != folder_path and os.path.isdir(item)
        ]
        self.settings.library.recent_category_paths = recent[:50]
        self.config_store.save()

    def play(self) -> None:
        self.engine.is_playing = True
        self._mark_dirty()

    def pause(self) -> None:
        self.engine.is_playing = False

    def stop(self) -> None:
        self.engine.is_playing = False
        self.engine.current_time = 0.0
        self.engine.evaluate_frame(0.0)
        self._mark_dirty()

    def set_stream_enabled(self, enabled: bool) -> None:
        self.engine.set_pose_enabled(enabled)
        self.status.emit("OSC stream enabled" if enabled else "OSC stream disabled")

    def set_mirror(self, mirrored: bool) -> None:
        self.engine.set_pose_mirrored(mirrored, transmit_now=True)
        self._mark_dirty()

    def set_freeze(self, frozen: bool) -> None:
        self.engine.set_pose_frozen(frozen)

    def force_resend(self) -> None:
        self.engine.force_resend_all()

    def set_natural_rest(self, enabled: bool) -> None:
        self.engine.use_natural_rest_fallback = bool(enabled)
        self.engine.evaluate_frame(self.engine.current_time)
        self._mark_dirty()

    def set_keep_offsets(self, enabled: bool) -> None:
        self.engine.keep_offsets_on_pose_switch = bool(enabled)

    def set_live_3d(self, enabled: bool) -> None:
        self.settings.stage.live_3d = bool(enabled)
        self._mark_dirty()

    def set_mirror_camera(self, enabled: bool) -> None:
        self.settings.stage.mirror_camera = bool(enabled)
        self._mark_dirty()

    def set_gpu_acceleration(self, enabled: bool) -> None:
        try:
            from minito_oscpose.rendering import GLOBAL_GPU_ACCEL

            GLOBAL_GPU_ACCEL.set_enabled(bool(enabled), persist=True)
        except Exception:
            pass
        self.settings.render.gpu_acceleration = bool(enabled)
        self.config_store.save()
        self._mark_dirty()

    def set_resolution(self, preset: str) -> None:
        self.settings.stage.resolution = str(preset)
        self.config_store.save()
        self._mark_dirty()

    def set_offset(self, channel_id: int, value: float) -> None:
        self.engine.set_channel_offset(channel_id, value, transmit_now=True)
        self._mark_dirty()

    def reset_offsets(self) -> None:
        self.engine.reset_channel_offsets(None, transmit_now=True)
        self._mark_dirty()

    def set_menu_height(self, radial: float) -> None:
        self.engine.set_menu_height_radial(radial)

    def set_target(self, host: str, port: int) -> None:
        self.osc.set_target(host, port)
        self.settings.osc.host = host
        self.settings.osc.port = port
        self.config_store.save()

    def set_eye_look(self, yaw_deg: float, pitch_deg: float) -> None:
        self.eye_yaw_deg = max(-30.0, min(30.0, float(yaw_deg)))
        self.eye_pitch_deg = max(-25.0, min(25.0, float(pitch_deg)))
        if self.engine.pose_enabled:
            self.osc.send_message(
                "/tracking/eye/CenterPitchYaw",
                (self.eye_pitch_deg, self.eye_yaw_deg),
            )
        self._mark_dirty()

    def _mark_dirty(self) -> None:
        if self._mailbox_event is not None:
            self._mailbox_event.set()

    def request_frame(self, camera: Dict[str, float]) -> None:
        if self.native_stage:
            return
        if not self.settings.stage.live_3d or not self.engine.anim:
            return
        with self._mailbox_lock:
            self._mailbox = {
                "channels": dict(self.engine.current_values),
                "camera": dict(camera),
                "preset": self.quality.preset,
                "mirror": self.engine.pose_mirrored,
                "eye_yaw": self.eye_yaw_deg,
                "eye_pitch": self.eye_pitch_deg,
            }
        self._mailbox_event.set()

    def _render_loop(self) -> None:
        try:
            from minito_oscpose.rendering import (
                GLOBAL_POSE_THUMB_SERVICE,
                pil_to_qimage,
            )
        except Exception:
            return
        renderer = GLOBAL_POSE_THUMB_SERVICE.renderer
        while not self._stop_event.is_set():
            self._mailbox_event.wait(0.05)
            self._mailbox_event.clear()
            with self._mailbox_lock:
                job = self._mailbox
                self._mailbox = None
            if job is None:
                continue
            try:
                engine = renderer.get_realtime_stage_engine()
                if engine is None:
                    continue
                image, elapsed_ms = engine.render_realtime_frame(
                    job["channels"],
                    preset_key=job["preset"],
                    out_w=max(240, job["camera"].get("w", 356)),
                    out_h=max(180, job["camera"].get("h", 440)),
                    is_dark=True,
                    yaw_offset_deg=job["camera"].get("yaw", 0.0),
                    pitch_offset_deg=job["camera"].get("pitch", 0.0),
                    zoom=job["camera"].get("zoom", 1.0),
                    mirror_view=job["mirror"],
                    eye_yaw_deg=job.get("eye_yaw", 0.0),
                    eye_pitch_deg=job.get("eye_pitch", 0.0),
                    pan_x_px=float(job["camera"].get("pan_x", 0.0)),
                    pan_y_px=float(job["camera"].get("pan_y", 0.0)),
                )
                self.quality.update(elapsed_ms)
                qimage = pil_to_qimage(image)
                joints = renderer.get_last_projected_joints_for_current_thread() or {}
                self.frame_ready.emit(qimage, dict(joints))
            except Exception:
                pass

    def shutdown(self) -> None:
        self.engine.stop_background_loop()
        try:
            self.engine.osc.sock.close()
        except Exception:
            pass
        self._stop_event.set()
        self._mailbox_event.set()
        if self._thread.is_alive():
            self._thread.join(timeout=1.0)

