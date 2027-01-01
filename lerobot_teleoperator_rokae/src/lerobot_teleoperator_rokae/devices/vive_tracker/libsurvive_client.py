"""Read libsurvive's POSE stream using the project's survive-cli launcher."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
import os
from pathlib import Path
import selectors
import shutil
import subprocess
import threading
import time


class TrackerError(RuntimeError):
    """The libsurvive reader could not start or stopped unexpectedly."""


class StalePoseError(TrackerError):
    """The requested trackers did not provide fresh poses in time."""


@dataclass(frozen=True)
class TrackerPose:
    device: str
    timestamp: float
    received_at: float
    position: tuple[float, float, float]
    quaternion_wxyz: tuple[float, float, float, float]

    @property
    def age(self) -> float:
        return max(0.0, time.monotonic() - self.received_at)


def parse_pose(line: str, received_at: float | None = None) -> TrackerPose | None:
    """Parse timestamp device POSE x y z qw qx qy qz, in meters."""
    fields = line.split()
    if len(fields) < 10 or fields[2] != "POSE":
        return None
    try:
        timestamp = float(fields[0])
        values = tuple(map(float, fields[3:10]))
    except ValueError:
        return None
    if not all(math.isfinite(value) for value in (timestamp, *values)):
        return None
    norm = math.sqrt(sum(value * value for value in values[3:]))
    if not 0.95 < norm < 1.05:
        return None
    return TrackerPose(
        device=fields[1],
        timestamp=timestamp,
        received_at=time.monotonic() if received_at is None else received_at,
        position=values[:3],
        quaternion_wxyz=tuple(value / norm for value in values[3:]),
    )


class LibsurviveClient:
    """Own one CLI process and cache the latest valid pose for each token.

    The process runs in the libsurvive checkout to use its existing lighthouse
    calibration. Source timestamps reject repeated or reordered samples.
    Freshness uses local monotonic receipt time.
    """

    def __init__(
        self, libsurvive_dir: str | None = None, max_pose_age: float = 0.25
    ) -> None:
        if not math.isfinite(max_pose_age) or max_pose_age <= 0:
            raise ValueError("max_pose_age must be finite and positive")
        self.root = Path(
            libsurvive_dir or os.environ.get("LIBSURVIVE_DIR", "~/libsurvive")
        ).expanduser().resolve()
        self.max_pose_age = max_pose_age
        self._condition = threading.Condition()
        self._lifecycle_lock = threading.RLock()
        self._stop = threading.Event()
        self._process: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._poses: dict[str, TrackerPose] = {}
        self._error: str | None = None
        self._logs: deque[str] = deque(maxlen=12)
        self.rejected_poses = 0

    @property
    def diagnostics(self) -> tuple[str, ...]:
        with self._condition:
            return tuple(self._logs)

    @property
    def is_connected(self) -> bool:
        with self._condition:
            process = self._process
            return (
                process is not None
                and process.poll() is None
                and not self._stop.is_set()
                and self._error is None
            )

    def connect(self) -> None:
        with self._lifecycle_lock:
            if self.is_connected:
                return
            self.disconnect()
            executable = self.root / "bin" / "survive-cli"
            if not executable.is_file() or not os.access(executable, os.X_OK):
                raise TrackerError(
                    f"Missing executable {executable}; set libsurvive_dir or LIBSURVIVE_DIR"
                )
            stdbuf = shutil.which("stdbuf")
            pgrep = shutil.which("pgrep")
            if stdbuf is None or pgrep is None:
                raise TrackerError("The libsurvive CLI launcher requires stdbuf and pgrep")
            existing = subprocess.run(
                [pgrep, "-x", "survive-cli"], capture_output=True, timeout=2.0
            )
            if existing.returncode == 0:
                raise TrackerError("Another survive-cli process is already using the receiver")
            if existing.returncode != 1:
                raise TrackerError("Could not check for an existing survive-cli process")
            command = [
                stdbuf, "-oL", str(executable), "--record-stdout",
                "--record-rawlight", "0", "--record-imu", "0",
                "--record-cal-imu", "0", "--record-angle", "0",
                "--report-covariance", "-1",
            ]
            self._stop.clear()
            with self._condition:
                self._poses.clear()
                self._logs.clear()
                self._error = None
                self.rejected_poses = 0
            try:
                self._process = subprocess.Popen(
                    command, cwd=self.root, stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0,
                    # Let the recorder own shutdown instead of Ctrl+C killing the CLI first.
                    start_new_session=True,
                )
                self._thread = threading.Thread(
                    target=self._read_loop, name="vive-libsurvive-reader", daemon=True
                )
                self._thread.start()
            except BaseException:
                self.disconnect()
                raise

    def _check_running(self) -> None:
        process = self._process
        if self._error is not None:
            raise TrackerError(self._error)
        if process is None or self._stop.is_set():
            raise TrackerError("libsurvive is disconnected")
        if process.poll() is not None:
            raise TrackerError(f"survive-cli exited with code {process.returncode}")

    def _accept_line(self, line: str) -> None:
        pose = parse_pose(line)
        with self._condition:
            if pose is None:
                fields = line.split()
                if len(fields) >= 3 and fields[2] == "POSE":
                    self.rejected_poses += 1
                elif line.strip():
                    self._logs.append(line[:500])
                return
            previous = self._poses.get(pose.device)
            if previous is not None and pose.timestamp <= previous.timestamp:
                self.rejected_poses += 1
                return
            self._poses[pose.device] = pose
            self._condition.notify_all()

    def _read_loop(self) -> None:
        buffer = b""
        process = self._process
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                while not self._stop.is_set():
                    if not selector.select(0.1):
                        if process.poll() is not None:
                            raise TrackerError(
                                f"survive-cli exited with code {process.returncode}"
                            )
                        continue
                    chunk = os.read(process.stdout.fileno(), 65536)
                    if not chunk:
                        raise TrackerError("survive-cli closed its output")
                    buffer += chunk
                    lines = buffer.split(b"\n")
                    buffer = lines.pop()
                    if len(buffer) > 65536:
                        raise TrackerError("survive-cli emitted an oversized unterminated line")
                    for line in lines:
                        self._accept_line(line.decode("utf-8", errors="replace"))
        except Exception as exc:
            with self._condition:
                self._error = f"libsurvive reader failed: {exc}"
                self._condition.notify_all()

    def get_poses(self) -> dict[str, TrackerPose]:
        """Return a snapshot containing only fresh poses; missing tokens are inactive."""
        with self._condition:
            self._check_running()
            return {
                device: pose for device, pose in self._poses.items()
                if pose.age <= self.max_pose_age
            }

    def wait_for_poses(
        self, devices: tuple[str, ...], timeout: float
    ) -> dict[str, TrackerPose]:
        """Wait until all selected trackers have fresh poses simultaneously."""
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be finite and positive")
        deadline = time.monotonic() + timeout
        with self._condition:
            while True:
                poses = self.get_poses()
                missing = set(devices).difference(poses)
                if not missing:
                    return {device: poses[device] for device in devices}
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise StalePoseError(
                        f"No initial fresh pose for {sorted(missing)} after {timeout:g}s; "
                        f"known devices: {sorted(self._poses)}. Check pairing, lighthouse "
                        "visibility and calibration, or increase startup_timeout."
                    )
                self._condition.wait(min(remaining, 0.1))

    def disconnect(self) -> None:
        with self._lifecycle_lock:
            self._stop.set()
            with self._condition:
                self._condition.notify_all()
            process = self._process
            if process is not None:
                if process.poll() is None:
                    try:
                        process.terminate()
                    except ProcessLookupError:
                        pass
                    try:
                        process.wait(timeout=2.0)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=2.0)
                if self._thread is not None and self._thread.ident is not None:
                    self._thread.join()
                if process.stdout is not None:
                    process.stdout.close()
            with self._condition:
                self._process = None
                self._thread = None
