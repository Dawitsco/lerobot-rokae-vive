"""libsurvive polling and Cartesian pose deltas for Vive teleoperators."""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
import threading
import time
from typing import Any

import numpy as np
from lerobot.teleoperators.teleoperator import Teleoperator
from scipy.spatial.transform import Rotation as R

from ..pose_filter import PoseDeltaFirFilter, continuous_rotvec_for_rotation
from .config_vive_tracker import ViveConfig
from .libsurvive_client import LibsurviveClient, TrackerError, TrackerPose

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ViveInputSpec:
    pose_source: str
    action_prefix: str


@dataclass
class ViveArmState:
    prev_tracker_xyz: np.ndarray | None = None
    prev_tracker_rotation: R | None = None
    last_timestamp: float | None = None
    received_at: float | None = None
    raw_delta_xyz: np.ndarray = field(default_factory=lambda: np.zeros(3))
    raw_delta_rot: np.ndarray = field(default_factory=lambda: np.zeros(3))
    raw_delta_rotation: R = field(default_factory=R.identity)
    current_delta_xyz: np.ndarray = field(default_factory=lambda: np.zeros(3))
    current_delta_rot: np.ndarray = field(default_factory=lambda: np.zeros(3))
    enabled: bool = True
    was_active: bool = False
    delta_filter: PoseDeltaFirFilter | None = None

    def reset_pose(self) -> None:
        self.prev_tracker_xyz = None
        self.prev_tracker_rotation = None
        self.last_timestamp = None
        self.received_at = None
        self.raw_delta_xyz = np.zeros(3)
        self.raw_delta_rot = np.zeros(3)
        self.raw_delta_rotation = R.identity()
        self.current_delta_xyz = np.zeros(3)
        self.current_delta_rot = np.zeros(3)
        self.was_active = False
        if self.delta_filter is not None:
            self.delta_filter.reset(np.zeros(6))

    def hold_pose(self) -> None:
        """Freeze the emitted target and discard pending filter increments."""
        self.prev_tracker_xyz = None
        self.prev_tracker_rotation = None
        self.was_active = False
        self.raw_delta_xyz = self.current_delta_xyz.copy()
        self.raw_delta_rot = self.current_delta_rot.copy()
        self.raw_delta_rotation = R.from_rotvec(self.raw_delta_rot)
        if self.delta_filter is not None:
            self.delta_filter.reset(
                np.concatenate([self.current_delta_xyz, self.current_delta_rot])
            )

    def integrate_raw_step(self, step_xyz: np.ndarray, step_rot: np.ndarray) -> None:
        self.raw_delta_xyz = self.raw_delta_xyz + step_xyz
        self.raw_delta_rotation = R.from_rotvec(step_rot) * self.raw_delta_rotation
        self.raw_delta_rot = continuous_rotvec_for_rotation(
            self.raw_delta_rotation, self.raw_delta_rot
        )

    def update_current_delta_from_raw(self) -> None:
        delta = np.concatenate([self.raw_delta_xyz, self.raw_delta_rot])
        if self.delta_filter is not None:
            delta = self.delta_filter.update(delta)
        self.current_delta_xyz = delta[:3].copy()
        self.current_delta_rot = delta[3:].copy()


def _limit_step(step: np.ndarray, max_step: float) -> np.ndarray:
    norm = float(np.linalg.norm(step))
    if norm > max_step:
        return step * (max_step / norm)
    return step


class ViveTeleopBase(Teleoperator):
    """Poll a shared libsurvive client and accumulate world-frame pose deltas.

    Fresh poses activate each enabled arm. set_active supplies a software clutch.
    Tracking loss freezes the last output; recovery establishes a new reference.
    """

    def __init__(
        self,
        config: ViveConfig,
        *,
        input_specs: dict[str, ViveInputSpec],
        client: LibsurviveClient | None = None,
    ) -> None:
        super().__init__(config)
        self.cfg = config
        self.client = client if client is not None else LibsurviveClient(
            libsurvive_dir=config.libsurvive_dir, max_pose_age=config.max_pose_age
        )
        self.input_specs = dict(input_specs)
        window_sizes = self._resolve_filter_window_sizes()
        self.arm_states = {
            name: ViveArmState(
                delta_filter=(
                    PoseDeltaFirFilter(np.zeros(6), window_sizes)
                    if window_sizes is not None else None
                )
            )
            for name in self.input_specs
        }
        self.R_tracker_world = R.from_euler(
            "xyz", config.R_tracker_world, degrees=True
        )
        self._is_connected = False
        self._update_error: Exception | None = None
        self._stop_event = threading.Event()
        self._state_lock = threading.Lock()
        self._lifecycle_lock = threading.RLock()
        self._update_thread: threading.Thread | None = None

    def _resolve_filter_window_sizes(self) -> list[int] | None:
        if not self.cfg.filter_enabled:
            return None
        if self.cfg.filter_window_sizes is not None:
            return list(self.cfg.filter_window_sizes)
        window = max(1, int(round(50 * self.cfg.fps / 1000.0)))
        return [window, window]

    @property
    def action_features(self) -> dict[str, type]:
        features = {}
        for spec in self.input_specs.values():
            prefix = f"{spec.action_prefix}_" if spec.action_prefix else ""
            for axis in ("x", "y", "z", "wx", "wy", "wz"):
                features[f"{prefix}target_{axis}"] = float
            features[f"{prefix}posture_active"] = bool
        return features

    @property
    def feedback_features(self) -> dict:
        return {}

    @property
    def is_connected(self) -> bool:
        return self._is_connected and self.client.is_connected

    @property
    def is_calibrated(self) -> bool:
        # Lighthouse calibration is managed by the libsurvive checkout.
        return True

    def connect(self, calibrate: bool = True) -> None:
        with self._lifecycle_lock:
            if self.is_connected:
                return
            self.disconnect()
            self._stop_event.clear()
            with self._state_lock:
                self._update_error = None
                for state in self.arm_states.values():
                    state.reset_pose()
            try:
                self.client.connect()
                devices = tuple(spec.pose_source for spec in self.input_specs.values())
                poses = self.client.wait_for_poses(devices, self.cfg.startup_timeout)
                with self._state_lock:
                    for name, spec in self.input_specs.items():
                        self._update_input_from_pose(poses[spec.pose_source], self.arm_states[name])
                    self._is_connected = True
                self._update_thread = threading.Thread(
                    target=self._run_update_loop, name="vive-pose-update", daemon=True
                )
                self._update_thread.start()
            except BaseException:
                self.disconnect()
                raise
            logger.info("Connected Vive trackers %s", devices)

    def reset_for_new_episode(self) -> None:
        """Clear cumulative targets and establish references on the next sample."""
        with self._state_lock:
            for state in self.arm_states.values():
                state.reset_pose()

    def capture_reference(self, poses) -> None:
        """Atomically accept stable samples and clear all accumulated motion."""
        with self._state_lock:
            self._check_connected()
            if any(poses[spec.pose_source].age > self.cfg.max_pose_age
                   for spec in self.input_specs.values()):
                raise TrackerError("Tracker reference became stale before capture")
            for name, spec in self.input_specs.items():
                state = self.arm_states[name]
                state.reset_pose()
                state.enabled = True
                self._update_input_from_pose(poses[spec.pose_source], state)

    def set_active(self, active: bool, arm_name: str | None = None) -> None:
        """Enable or clutch a selected arm, or all selected arms when arm_name is None."""
        with self._state_lock:
            names = self.arm_states if arm_name is None else (arm_name,)
            for name in names:
                state = self.arm_states[name]
                if state.enabled != bool(active):
                    state.hold_pose()
                    state.enabled = bool(active)

    def _run_update_loop(self) -> None:
        try:
            while not self._stop_event.is_set():
                start = time.monotonic()
                self._update_inputs_from_libsurvive()
                remaining = max(0.0, 1.0 / self.cfg.fps - (time.monotonic() - start))
                self._stop_event.wait(remaining)
        except Exception as exc:
            with self._state_lock:
                self._update_error = exc
                self._is_connected = False
                for state in self.arm_states.values():
                    state.hold_pose()
            self._stop_event.set()
            logger.exception("Vive pose update failed")
            self.client.disconnect()

    def _update_inputs_from_libsurvive(self) -> None:
        # Snapshot and update under one lock so reset/clutch cannot race a sample.
        with self._state_lock:
            poses = self.client.get_poses()
            for name, spec in self.input_specs.items():
                self._update_input_from_pose(poses.get(spec.pose_source), self.arm_states[name])

    def _update_input_from_pose(self, pose: TrackerPose | None, state: ViveArmState) -> None:
        if pose is None or not state.enabled or pose.age > self.cfg.max_pose_age:
            if state.was_active:
                state.hold_pose()
            return
        if state.last_timestamp is not None and pose.timestamp <= state.last_timestamp:
            if state.was_active:
                state.update_current_delta_from_raw()
            return
        if (
            state.received_at is not None
            and pose.received_at - state.received_at > self.cfg.max_pose_age
        ):
            state.hold_pose()

        tracker_xyz, tracker_rotation = self._transform_tracker_pose(pose)
        if state.prev_tracker_xyz is not None and state.prev_tracker_rotation is not None:
            step_xyz = (tracker_xyz - state.prev_tracker_xyz) * self.cfg.xyz_scale_factor
            step_rot = (
                tracker_rotation * state.prev_tracker_rotation.inv()
            ).as_rotvec() * self.cfg.rot_scale_factor
            state.integrate_raw_step(
                _limit_step(step_xyz, self.cfg.trans_max_vel / self.cfg.fps),
                _limit_step(step_rot, self.cfg.rot_max_vel / self.cfg.fps),
            )
        state.prev_tracker_xyz = tracker_xyz
        state.prev_tracker_rotation = tracker_rotation
        state.last_timestamp = pose.timestamp
        state.received_at = pose.received_at
        state.was_active = True
        state.update_current_delta_from_raw()

    def _transform_tracker_pose(self, pose: TrackerPose) -> tuple[np.ndarray, R]:
        position = self.R_tracker_world.apply(pose.position)
        # scipy expects xyzw; libsurvive emits scalar-first wxyz.
        tracker_rotation = R.from_quat(np.roll(pose.quaternion_wxyz, -1))
        rotation = self.R_tracker_world * tracker_rotation * self.R_tracker_world.inv()
        return position, rotation

    def _check_connected(self) -> None:
        if self._update_error is not None:
            raise TrackerError(f"Vive pose update failed: {self._update_error}") from self._update_error
        if not self.is_connected:
            raise TrackerError("Vive tracker is disconnected; call connect() first")

    def calibrate(self) -> None:
        """Use the lighthouse calibration stored by libsurvive."""

    def configure(self) -> None:
        """Configuration is applied when constructing and connecting the tracker."""

    def send_feedback(self, feedback: dict[str, Any]) -> None:
        self._check_connected()

    def disconnect(self) -> None:
        with self._lifecycle_lock:
            self._stop_event.set()
            if self._update_thread is not None and self._update_thread.ident is not None:
                self._update_thread.join()
            self._update_thread = None
            try:
                self.client.disconnect()
            finally:
                with self._state_lock:
                    self._is_connected = False
                    for state in self.arm_states.values():
                        state.hold_pose()
