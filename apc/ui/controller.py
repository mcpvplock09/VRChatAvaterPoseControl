"""Application controller wiring core services to the Qt UI."""

from __future__ import annotations

import os
import threading
from typing import Any, Dict, Optional

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from apc.config import ConfigStore
from apc.core.gaze import (
    CAPS_PARAMETER,
    GazeController,
    GazeSafetyReport,
    map_gaze_to_visual_limit,
)
from apc.core.osc import ApcOSCClient, ApcOSCListener
from apc.core.stream import TDMStreamEngine
from apc.formats import parse_animation
from apc.i18n import Translator
from apc.library import (
    AnimationRepository,
    LibraryIndexStore,
    library_signature,
    scan_all_source_tabs,
)
from apc.paths import get_application_base_dir
from apc.rendering.quality import AdaptiveQuality


class MainController(QObject):
    frame_ready = pyqtSignal(object, dict)
    hand_frame_ready = pyqtSignal(str, object, dict)
    gaze_frame_ready = pyqtSignal(object, dict)
    status = pyqtSignal(str)
    library_ready = pyqtSignal(dict)
    library_scan_state = pyqtSignal(str, object)
    pose_changed = pyqtSignal(str)
    language_changed = pyqtSignal(str)
    gaze_changed = pyqtSignal(object)

    def __init__(self, config_store: ConfigStore, osc_client=None) -> None:
        super().__init__()
        self.config_store = config_store
        self.settings = config_store.load()
        self.translator = Translator(self.settings.ui.language)
        self.osc = osc_client or ApcOSCClient(
            self.settings.osc.host,
            self.settings.osc.port,
        )
        self.engine = TDMStreamEngine(self.osc)
        self.gaze = GazeController(
            self.osc,
            heartbeat_hz=self.settings.gaze.heartbeat_hz,
        )
        self.gaze.set_angles(
            self.settings.gaze.yaw_deg,
            self.settings.gaze.pitch_deg,
        )
        self.gaze.set_force_override(False)
        self.gaze.set_lume_optic(self.settings.gaze.lume_optic)
        self._osc_listener: Optional[ApcOSCListener] = None
        self._gaze_probe_timer = QTimer(self)
        self._gaze_probe_timer.setInterval(750)
        self._gaze_probe_timer.timeout.connect(self._probe_gaze_capabilities)
        self._start_osc_output_listener()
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
        self.library_index_store = LibraryIndexStore(self.library_root)
        self.tabs: Dict[str, Any] = {}
        self._scan_lock = threading.RLock()
        self._scan_running = False
        self._scan_queued = False
        self._scan_generation = 0
        self._scan_signature = ""
        self._library_index_restored = False
        self.active_tab = "UnityAnim"
        self.current_pose_path: Optional[str] = None
        self.current_pose_name = ""
        self.eye_yaw_deg = self.settings.gaze.yaw_deg
        self.eye_pitch_deg = self.settings.gaze.pitch_deg
        self.native_stage = False

        self._mailbox: Optional[dict] = None
        self._hand_mailboxes: Dict[str, dict] = {}
        self._gaze_mailbox: Optional[dict] = None
        self._software_round_robin = 0
        self._mailbox_lock = threading.Lock()
        self._mailbox_event = threading.Event()
        self._stop_event = threading.Event()
        self.engine.start_background_loop()
        self._thread = threading.Thread(target=self._render_loop, daemon=True)
        self._thread.start()

    def scan(self) -> None:
        self._restore_library_index()
        with self._scan_lock:
            if self._scan_running:
                self._scan_queued = True
                return
            self._scan_running = True
            self._scan_queued = False
            generation = self._scan_generation
            root = self.library_root
            index_store = self.library_index_store
        self.library_scan_state.emit("scanning", {"root": root})
        threading.Thread(
            target=self._scan_worker,
            args=(generation, root, index_store),
            name="apc-library-scan",
            daemon=True,
        ).start()

    def _restore_library_index(self) -> None:
        with self._scan_lock:
            if self._library_index_restored:
                return
            self._library_index_restored = True
        cached = self.library_index_store.load()
        if cached:
            with self._scan_lock:
                self.tabs = cached
                self._scan_signature = library_signature(cached)
            self.library_ready.emit(cached)
        else:
            self.library_ready.emit({})

    def _scan_worker(
        self,
        generation: int,
        root: str,
        index_store: LibraryIndexStore,
    ) -> None:
        error: Optional[BaseException] = None
        try:
            scanned = scan_all_source_tabs(root)
        except BaseException as exc:
            scanned = None
            error = exc

        with self._scan_lock:
            stale = (
                generation != self._scan_generation
                or root != self.library_root
                or self._stop_event.is_set()
            )
            queued = self._scan_queued
            self._scan_queued = False
            self._scan_running = False
            if not stale and scanned is not None:
                signature = library_signature(scanned)
                changed = signature != self._scan_signature
                self.tabs = scanned
                self._scan_signature = signature
            else:
                changed = False
                signature = self._scan_signature

        if not stale and scanned is not None:
            index_store.save(scanned)
            if changed:
                self.library_ready.emit(scanned)
            self.library_scan_state.emit(
                "ready",
                {
                    "changed": changed,
                    "signature": signature,
                },
            )
        elif not stale and error is not None:
            message = str(error)
            self.status.emit(message)
            self.library_scan_state.emit("error", {"error": message})

        if queued and not self._stop_event.is_set():
            self.scan()

    def set_library_root(self, root: str) -> None:
        normalized = os.path.abspath(root)
        with self._scan_lock:
            if os.path.normcase(normalized) == os.path.normcase(self.library_root):
                return
            self.library_root = normalized
            self.repository = AnimationRepository(
                parse_fn=parse_animation,
                base_dir=self.library_root,
            )
            self.library_index_store = LibraryIndexStore(self.library_root)
            self.tabs = {}
            self._scan_signature = ""
            self._library_index_restored = False
            self._scan_generation += 1
            self._scan_queued = True
        self.library_ready.emit({})
        self.scan()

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
        if tab not in self.tabs:
            return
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
            from apc.rendering import GLOBAL_POSE_THUMB_SERVICE

            GLOBAL_POSE_THUMB_SERVICE.renderer.reset_stage_camera_anchor()
        except Exception:
            pass
        self.engine.is_playing = False
        self.engine.load_animation(parsed, force_resync=True)
        self.current_pose_path = path
        self.current_pose_name = os.path.splitext(os.path.basename(path))[0]
        self.record_pose_used(path)
        if autoplay and parsed.duration > 0.05:
            self.engine.is_playing = True
        if self.engine.pose_enabled:
            self.engine.force_resend_all()
            self.engine.transmit_current_state()
        self._mark_dirty()
        self.pose_changed.emit(self.current_pose_name)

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
        if self.engine.anim is None:
            return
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
            from apc.rendering import GLOBAL_GPU_ACCEL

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

    def _start_osc_output_listener(self) -> None:
        if not self.settings.gaze.listen_enabled:
            return
        listener = ApcOSCListener(
            host="127.0.0.1",
            port=self.settings.osc.output_port,
            callback=self._on_osc_output,
        )
        try:
            listener.start()
        except OSError as exc:
            self.status.emit(
                self.tr(
                    "gaze.listener_failed",
                    "Eye capability listener unavailable on UDP {port}: {error}",
                    port=self.settings.osc.output_port,
                    error=str(exc),
                )
            )
            return
        self._osc_listener = listener
        self._gaze_probe_timer.start()
        QTimer.singleShot(0, self._probe_gaze_capabilities)
        QTimer.singleShot(350, self._probe_gaze_capabilities)
        QTimer.singleShot(900, self._probe_gaze_capabilities)

    def _probe_gaze_capabilities(self) -> None:
        if not self.gaze.state.capabilities_known:
            self.gaze.probe_capabilities()

    @staticmethod
    def _osc_bool(value: object) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value != 0
        return str(value).strip().lower() in {"1", "true", "t"}

    def _on_osc_output(self, address: str, value: object) -> None:
        address = str(address).rstrip("/")
        if address == "/avatar/change":
            avatar_id = str(value or "")
            self.gaze.release(reason="avatar changed")
            self.gaze.set_capabilities(0, known=False, avatar_id=avatar_id)
            self.gaze.probe_capabilities()
        elif address == CAPS_PARAMETER or address.endswith("/" + CAPS_PARAMETER):
            try:
                mask = int(value)
            except (TypeError, ValueError):
                return
            self.gaze.set_capabilities(mask, known=mask != 0)
        elif address.endswith("/UserEyeTracking"):
            self.gaze.set_tracking_status(user_eye_tracking=self._osc_bool(value))
        elif address.endswith("/UserFaceTracking"):
            self.gaze.set_tracking_status(user_face_tracking=self._osc_bool(value))
        elif address.endswith("/avatarfullfacetracking"):
            self.gaze.set_tracking_status(full_face_tracking=self._osc_bool(value))
        else:
            return
        self.gaze_changed.emit(self.gaze.state)

    def gaze_safety(self, force_override: bool = False) -> GazeSafetyReport:
        return self.gaze.safety_report(force_override)

    def set_gaze_lock(
        self,
        enabled: bool,
        *,
        force_override: bool = False,
        allow_unsafe: bool = False,
    ) -> GazeSafetyReport:
        if enabled:
            report = self.gaze.lock(
                force_override=force_override,
                allow_unsafe=allow_unsafe,
            )
        else:
            self.gaze.release(reason="user released")
            report = GazeSafetyReport()
        self.settings.gaze.force_override = bool(self.gaze.state.force_override)
        self.eye_yaw_deg = self.gaze.state.yaw_deg
        self.eye_pitch_deg = self.gaze.state.pitch_deg
        self.gaze_changed.emit(self.gaze.state)
        return report

    def set_gaze_force_override(
        self,
        enabled: bool,
        *,
        allow_unsafe: bool = False,
    ) -> GazeSafetyReport:
        report = self.gaze.set_force_override(
            enabled,
            allow_unsafe=allow_unsafe,
        )
        self.settings.gaze.force_override = bool(self.gaze.state.force_override)
        self.gaze_changed.emit(self.gaze.state)
        return report

    def set_gaze_lume_optic(self, enabled: bool) -> None:
        self.gaze.set_lume_optic(enabled)
        self.settings.gaze.lume_optic = bool(enabled)
        self.gaze_changed.emit(self.gaze.state)

    def set_eye_look(self, yaw_deg: float, pitch_deg: float) -> None:
        self.gaze.set_angles(yaw_deg, pitch_deg)
        self.eye_yaw_deg = self.gaze.state.yaw_deg
        self.eye_pitch_deg = self.gaze.state.pitch_deg
        self.settings.gaze.yaw_deg = self.eye_yaw_deg
        self.settings.gaze.pitch_deg = self.eye_pitch_deg
        self.gaze_changed.emit(self.gaze.state)
        self._mark_dirty()

    def center_gaze(self) -> None:
        self.gaze.center()
        self.eye_yaw_deg = 0.0
        self.eye_pitch_deg = 0.0
        self.settings.gaze.yaw_deg = 0.0
        self.settings.gaze.pitch_deg = 0.0
        self.gaze_changed.emit(self.gaze.state)
        self._mark_dirty()

    def persist_gaze_settings(self) -> None:
        self.settings.gaze.yaw_deg = self.gaze.state.yaw_deg
        self.settings.gaze.pitch_deg = self.gaze.state.pitch_deg
        self.settings.gaze.force_override = bool(self.gaze.state.force_override)
        self.settings.gaze.lume_optic = bool(self.gaze.state.lume_optic)
        self.config_store.save()

    def _mark_dirty(self) -> None:
        if self._mailbox_event is not None:
            self._mailbox_event.set()

    def request_frame(self, camera: Dict[str, float]) -> None:
        if self.native_stage:
            return
        if not self.settings.stage.live_3d:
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

    def request_gaze_preview(self, width: int, height: int) -> None:
        """Render the current stage model from a locked, front-facing camera."""
        preview_width = max(240, min(640, int(width)))
        preview_height = max(180, min(720, int(height)))
        preview_yaw, preview_pitch = map_gaze_to_visual_limit(
            self.eye_yaw_deg,
            self.eye_pitch_deg,
            self.settings.gaze.preview_yaw_limit_deg,
            self.settings.gaze.preview_pitch_limit_deg,
        )
        with self._mailbox_lock:
            self._gaze_mailbox = {
                # Use the stage's loaded model but render its neutral rest pose so
                # the face stays available even when the current pose is prone.
                "channels": {},
                "camera": {
                    # The renderer's default camera is intentionally three-quarter.
                    # These offsets cancel that pose and use a level face view.
                    "yaw": 16.0,
                    "pitch": -8.0,
                    "zoom": 1.0,
                    "pan_x": 0.0,
                    "pan_y": 0.0,
                    "w": preview_width,
                    "h": preview_height,
                    "focus_head": True,
                },
                "preset": "gaze_preview",
                "mirror": self.engine.pose_mirrored,
                "eye_yaw": preview_yaw,
                "eye_pitch": preview_pitch,
            }
        self._mailbox_event.set()

    def request_hand_frame(self, side: str, camera: Dict[str, float]) -> None:
        """Queue an independent left/right hand preview for software stages."""
        hand_side = "left" if str(side).strip().lower().startswith("l") else "right"
        if not self.settings.stage.live_3d:
            return
        camera_payload = dict(camera)
        camera_payload["focus_hand"] = hand_side
        with self._mailbox_lock:
            self._hand_mailboxes[hand_side] = {
                "channels": dict(self.engine.current_values),
                "camera": camera_payload,
                "preset": self.quality.preset,
                "mirror": self.engine.pose_mirrored,
                "eye_yaw": self.eye_yaw_deg,
                "eye_pitch": self.eye_pitch_deg,
                "focus_hand": hand_side,
            }
        self._mailbox_event.set()

    def _render_loop(self) -> None:
        try:
            from apc.rendering import (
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
                job = self._gaze_mailbox
                target = "gaze" if job is not None else ""
                if target == "gaze":
                    self._gaze_mailbox = None
                elif self._hand_mailboxes and (
                    self._mailbox is None
                    or self._software_round_robin % 2 == 0
                ):
                    side = next(iter(self._hand_mailboxes))
                    job = self._hand_mailboxes.pop(side)
                    target = f"hand:{side}"
                    self._software_round_robin += 1
                elif self._mailbox is not None:
                    job = self._mailbox
                    self._mailbox = None
                    target = "stage"
                    self._software_round_robin += 1
                elif self._hand_mailboxes:
                    side = next(iter(self._hand_mailboxes))
                    job = self._hand_mailboxes.pop(side)
                    target = f"hand:{side}"
                    self._software_round_robin += 1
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
                    focus_head=bool(job["camera"].get("focus_head", False)),
                    focus_hand=job.get("focus_hand"),
                )
                if target == "stage":
                    self.quality.update(elapsed_ms)
                qimage = pil_to_qimage(image)
                joints = renderer.get_last_projected_joints_for_current_thread() or {}
                if target == "gaze":
                    self.gaze_frame_ready.emit(qimage, dict(joints))
                elif target.startswith("hand:"):
                    self.hand_frame_ready.emit(
                        target.split(":", 1)[1],
                        qimage,
                        dict(joints),
                    )
                else:
                    self.frame_ready.emit(qimage, dict(joints))
            except Exception:
                pass

    def shutdown(self) -> None:
        self._gaze_probe_timer.stop()
        self.gaze.stop_background_loop()
        if self._osc_listener is not None:
            self._osc_listener.stop()
            self._osc_listener = None
        try:
            self.config_store.save()
        except OSError:
            pass
        self.engine.stop_background_loop()
        try:
            self.engine.osc.sock.close()
        except Exception:
            pass
        self._stop_event.set()
        self._mailbox_event.set()
        if self._thread.is_alive():
            self._thread.join(timeout=1.0)

