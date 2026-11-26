"""Local-only VRChat eye gaze lock and compatibility state machine."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from enum import IntFlag
from typing import List, Optional

from apc.core.osc import ApcOSCClient


class GazeCapability(IntFlag):
    NONE = 0
    EYE_BONES = 1 << 0
    FACE_EMO = 1 << 1
    FACE_EMO_EYE_ANIMATION = 1 << 2
    FACE_TRACKING = 1 << 3
    EYE_LOOK_SHAPES = 1 << 4
    EYE_LOOK_FORWARDING = 1 << 5
    FORCE_LAYER = 1 << 6
    MMD_LAYER_CONTROL = 1 << 7
    LUME_OPTIC = 1 << 8


CAPS_PARAMETER = "APC/Gaze/Caps"
PROBE_PARAMETER = "APC/Gaze/Probe"
FORCE_PARAMETER = "APC/Gaze/Force"
PITCH_PARAMETER = "APC/Gaze/Pitch"
YAW_PARAMETER = "APC/Gaze/Yaw"
LUME_PARAMETER = "APC/Gaze/LumeOptic"
CAPS_ADDRESS = f"/avatar/parameters/{CAPS_PARAMETER}"
PROBE_ADDRESS = f"/avatar/parameters/{PROBE_PARAMETER}"
FORCE_ADDRESS = f"/avatar/parameters/{FORCE_PARAMETER}"
PITCH_ADDRESS = f"/avatar/parameters/{PITCH_PARAMETER}"
YAW_ADDRESS = f"/avatar/parameters/{YAW_PARAMETER}"
LUME_ADDRESS = f"/avatar/parameters/{LUME_PARAMETER}"
EYE_LOOK_ADDRESS = "/tracking/eye/CenterPitchYaw"

# VRChat accepts pitch/yaw in degrees. These limits deliberately cover the
# useful range of stylized eye rigs while leaving the model's own limits free
# to clamp the result.
MAX_EYE_YAW_DEG = 50.0
MAX_EYE_PITCH_DEG = 40.0


def clamp_gaze_angles(yaw_deg: float, pitch_deg: float) -> tuple[float, float]:
    """Return yaw/pitch clamped to the native gaze control range."""
    return (
        max(-MAX_EYE_YAW_DEG, min(MAX_EYE_YAW_DEG, float(yaw_deg))),
        max(-MAX_EYE_PITCH_DEG, min(MAX_EYE_PITCH_DEG, float(pitch_deg))),
    )


def normalize_gaze_angles(yaw_deg: float, pitch_deg: float) -> tuple[float, float]:
    """Normalize yaw/pitch for the local gesture-safe override parameters."""
    yaw, pitch = clamp_gaze_angles(yaw_deg, pitch_deg)
    return (
        yaw / MAX_EYE_YAW_DEG,
        pitch / MAX_EYE_PITCH_DEG,
    )


def map_gaze_to_visual_limit(
    yaw_deg: float,
    pitch_deg: float,
    yaw_limit_deg: float,
    pitch_limit_deg: float,
) -> tuple[float, float]:
    """Map OSC degrees to an avatar-specific on-screen eye-look range."""
    yaw_norm, pitch_norm = normalize_gaze_angles(yaw_deg, pitch_deg)
    return (
        yaw_norm * max(0.0, float(yaw_limit_deg)),
        pitch_norm * max(0.0, float(pitch_limit_deg)),
    )


@dataclass
class GazeState:
    locked: bool = False
    yaw_deg: float = 0.0
    pitch_deg: float = 0.0
    force_override: bool = False
    lume_optic: bool = False
    capabilities: int = 0
    capabilities_known: bool = False
    avatar_id: str = ""
    user_eye_tracking: bool = False
    user_face_tracking: bool = False
    full_face_tracking: bool = False
    status: str = ""


@dataclass
class GazeSafetyReport:
    blocked: bool = False
    confirmation_required: bool = False
    recommended_override: bool = False
    messages: List[str] = field(default_factory=list)

    @property
    def can_lock(self) -> bool:
        return not self.blocked


class GazeController:
    """Sends native VRChat eye-look packets and local override parameters.

    Native OSC packets preserve the avatar's existing eye bones and expression
    setup. Local override parameters are only consumed by the optional
    APC prefab layer and never consume synchronized expression bits.
    """

    def __init__(
        self,
        osc: ApcOSCClient,
        heartbeat_hz: int = 30,
        auto_start: bool = True,
        clock=time.monotonic,
    ) -> None:
        self.osc = osc
        self.heartbeat_hz = max(5, min(60, int(heartbeat_hz)))
        self.state = GazeState()
        self._clock = clock
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._probe_release_at: Optional[float] = None
        self._capability_wait_started_at: Optional[float] = None
        self._capability_cache: dict[str, int] = {}
        if auto_start:
            self.start_background_loop()

    def start_background_loop(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            name="apc-gaze-heartbeat",
            daemon=True,
        )
        self._thread.start()

    def stop_background_loop(self) -> None:
        self.release(reason="shutdown")
        try:
            self.osc.send_message(PROBE_ADDRESS, False)
        except OSError:
            pass
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None

    def _run_loop(self) -> None:
        interval = 1.0 / float(self.heartbeat_hz)
        while not self._stop_event.wait(interval):
            self.release_probe_if_due()
            with self._lock:
                locked = self.state.locked
            if locked:
                self.send_current()

    def probe_capabilities(self) -> None:
        """Pulse the prefab capability publisher."""

        with self._lock:
            if (
                not self.state.capabilities_known
                and self._capability_wait_started_at is None
            ):
                self._capability_wait_started_at = self._clock()
        try:
            self.osc.send_message(PROBE_ADDRESS, True)
        except OSError:
            return
        with self._lock:
            self._probe_release_at = self._clock() + 0.15

    def release_probe_if_due(self) -> bool:
        with self._lock:
            due = self._probe_release_at
            if due is None or self._clock() < due:
                return False
            self._probe_release_at = None
        try:
            self.osc.send_message(PROBE_ADDRESS, False)
        except OSError:
            pass
        return True

    def set_capabilities(
        self,
        mask: int,
        *,
        known: bool = True,
        avatar_id: Optional[str] = None,
    ) -> None:
        with self._lock:
            if avatar_id is not None and avatar_id != self.state.avatar_id:
                self.state.avatar_id = avatar_id
                cached = self._capability_cache.get(avatar_id)
                if cached is not None:
                    self.state.capabilities = cached
                    self.state.capabilities_known = True
                    self._capability_wait_started_at = None
                    return
                self.state.capabilities_known = False
                self._capability_wait_started_at = self._clock()
            self.state.capabilities = int(mask) & 0x1FF
            self.state.capabilities_known = bool(known)
            if known:
                self._capability_wait_started_at = None
                if self.state.avatar_id:
                    self._capability_cache[self.state.avatar_id] = int(mask) & 0x1FF
            elif self._capability_wait_started_at is None:
                self._capability_wait_started_at = self._clock()

    def capability_wait_seconds(self) -> float:
        with self._lock:
            if self._capability_wait_started_at is None:
                return 0.0
            return max(0.0, self._clock() - self._capability_wait_started_at)

    def set_tracking_status(
        self,
        *,
        user_eye_tracking: Optional[bool] = None,
        user_face_tracking: Optional[bool] = None,
        full_face_tracking: Optional[bool] = None,
    ) -> None:
        with self._lock:
            if user_eye_tracking is not None:
                self.state.user_eye_tracking = bool(user_eye_tracking)
            if user_face_tracking is not None:
                self.state.user_face_tracking = bool(user_face_tracking)
            if full_face_tracking is not None:
                self.state.full_face_tracking = bool(full_face_tracking)

    def safety_report(self, force_override: bool = False) -> GazeSafetyReport:
        with self._lock:
            caps = GazeCapability(self.state.capabilities)
            known = self.state.capabilities_known
            eye_route = bool(
                caps & (GazeCapability.EYE_BONES | GazeCapability.EYE_LOOK_SHAPES)
            )
            messages: List[str] = []
            blocked = False
            confirmation = False
            recommended_override = bool(
                caps & GazeCapability.FACE_EMO_EYE_ANIMATION
            )

            if known and not eye_route:
                blocked = True
                messages.append(
                    "The prefab did not detect humanoid eye bones or an EyeLook blendshape route."
                )
            if not known:
                confirmation = True
                messages.append(
                    "Avatar capability metadata is unavailable. Native eye-look will be used; "
                    "the expression override is disabled until the prefab is rebuilt."
                )

            requested_override = bool(force_override)
            if requested_override and known and not (
                caps & GazeCapability.FORCE_LAYER
            ):
                blocked = True
                messages.append(
                    "This prefab has no expression-safe gaze override layer."
                )
            if requested_override and recommended_override:
                confirmation = True
                messages.append(
                    "FaceEmo contains expressions that take over eye animation. "
                    "The APC override layer will be used while gaze is locked."
                )
            if self.state.user_eye_tracking or self.state.user_face_tracking:
                confirmation = True
                messages.append(
                    "Face/eye tracking is currently active and may retain priority over "
                    "APC's eye gaze lock."
                )
            if (
                requested_override
                and caps & GazeCapability.FORCE_LAYER
                and not caps & GazeCapability.MMD_LAYER_CONTROL
            ):
                confirmation = True
                messages.append(
                    "The gaze override was not marked for MMD world control. "
                    "Disable it manually before entering an MMD dance world."
                )
            if (
                caps & GazeCapability.EYE_LOOK_SHAPES
                and not caps & GazeCapability.EYE_LOOK_FORWARDING
            ):
                confirmation = True
                messages.append(
                    "EyeLook blendshape mappings were found, but native eye-look forwarding "
                    "was not verified. Configure Eye Gaze Mode = Both or accept a possible "
                    "shape-only limitation."
                )
            return GazeSafetyReport(
                blocked=blocked,
                confirmation_required=confirmation,
                recommended_override=recommended_override,
                messages=messages,
            )

    def lock(
        self,
        *,
        force_override: bool = False,
        allow_unsafe: bool = False,
        reason: str = "",
    ) -> GazeSafetyReport:
        report = self.safety_report(force_override)
        if report.blocked or (report.confirmation_required and not allow_unsafe):
            return report
        with self._lock:
            self.state.locked = True
            self.state.force_override = bool(force_override)
            self.state.status = reason or "locked"
        self.send_current()
        return report

    def release(self, reason: str = "") -> None:
        with self._lock:
            was_locked = self.state.locked
            self.state.locked = False
            self.state.force_override = False
            self.state.status = reason or "released"
        try:
            self.osc.send_bundle(
                [
                    (EYE_LOOK_ADDRESS, (0.0, 0.0)),
                    (PITCH_ADDRESS, 0.0),
                    (YAW_ADDRESS, 0.0),
                    (FORCE_ADDRESS, False),
                    (LUME_ADDRESS, False),
                ]
            )
        except OSError:
            pass
        if was_locked:
            self.state.status = reason or "released"

    def center(self) -> None:
        with self._lock:
            self.state.yaw_deg = 0.0
            self.state.pitch_deg = 0.0
        if self.state.locked:
            self.send_current()
        else:
            try:
                self.osc.send_message(EYE_LOOK_ADDRESS, (0.0, 0.0))
            except OSError:
                pass

    def set_angles(self, yaw_deg: float, pitch_deg: float) -> None:
        yaw_deg, pitch_deg = clamp_gaze_angles(yaw_deg, pitch_deg)
        with self._lock:
            self.state.yaw_deg = yaw_deg
            self.state.pitch_deg = pitch_deg
            locked = self.state.locked
        if locked:
            self.send_current()

    def set_force_override(
        self,
        enabled: bool,
        *,
        allow_unsafe: bool = False,
    ) -> GazeSafetyReport:
        if enabled:
            report = self.safety_report(True)
            if report.blocked or (report.confirmation_required and not allow_unsafe):
                return report
        with self._lock:
            self.state.force_override = bool(enabled)
            locked = self.state.locked
        if locked:
            self.send_current()
        else:
            try:
                self.osc.send_message(FORCE_ADDRESS, False)
            except OSError:
                pass
        return GazeSafetyReport()

    def set_lume_optic(self, enabled: bool) -> None:
        with self._lock:
            self.state.lume_optic = bool(enabled)
            locked = self.state.locked
        if locked:
            self.send_current()
            return
        try:
            self.osc.send_message(LUME_ADDRESS, False)
        except OSError:
            pass

    def send_current(self) -> None:
        with self._lock:
            pitch_deg = self.state.pitch_deg
            yaw_deg = self.state.yaw_deg
            force_override = self.state.force_override
            lume_optic = self.state.lume_optic
        normalized_yaw, normalized_pitch = normalize_gaze_angles(yaw_deg, pitch_deg)
        try:
            self.osc.send_bundle(
                [
                    (EYE_LOOK_ADDRESS, (pitch_deg, yaw_deg)),
                    (PITCH_ADDRESS, normalized_pitch),
                    (YAW_ADDRESS, normalized_yaw),
                    (FORCE_ADDRESS, bool(force_override)),
                    (LUME_ADDRESS, bool(lume_optic)),
                ]
            )
        except OSError:
            pass
