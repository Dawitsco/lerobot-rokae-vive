"""Orbbec RGB streams exposed through LeRobot's standard Camera interface."""
from __future__ import annotations

import logging
import math
import threading
import time

import numpy as np
from lerobot.cameras.camera import Camera
from lerobot.cameras.configs import ColorMode
from lerobot.utils.errors import DeviceNotConnectedError

from .configuration_orbbec import OrbbecCameraConfig

logger = logging.getLogger(__name__)
FORMATS = ("RGB", "BGR", "MJPG", "YUYV", "UYVY")


def _load_sdk():
    # Registration and YAML parsing never touch USB or require native loading.
    import pyorbbecsdk
    return pyorbbecsdk


def _format_name(value):
    return str(getattr(value, "name", value)).split(".")[-1]


def _profiles(pipeline, sdk):
    profiles = pipeline.get_stream_profile_list(sdk.OBSensorType.COLOR_SENSOR)
    result = []
    for index in range(profiles.get_count()):
        p = profiles.get_stream_profile_by_index(index).as_video_stream_profile()
        result.append((p, {"width": p.get_width(), "height": p.get_height(),
                           "fps": p.get_fps(), "pixel_format": _format_name(p.get_format())}))
    return result


def frame_to_image(frame, color_mode=ColorMode.RGB):
    """Copy SDK-owned storage and normalize supported formats to HxWx3 uint8."""
    import cv2
    width, height = frame.get_width(), frame.get_height()
    data = np.frombuffer(frame.get_data(), dtype=np.uint8)
    fmt = _format_name(frame.get_format())
    if fmt in ("RGB", "BGR"):
        image = data.reshape(height, width, 3)
        if fmt != ColorMode(color_mode).value.upper():
            image = image[:, :, ::-1]
    elif fmt == "MJPG":
        image = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError("Orbbec returned an undecodable MJPG frame")
        if color_mode == ColorMode.RGB:
            image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    elif fmt in ("YUYV", "UYVY"):
        packed = data.reshape(height, width, 2)
        suffix = "YUY2" if fmt == "YUYV" else "UYVY"
        conversion = getattr(cv2, f"COLOR_YUV2{ColorMode(color_mode).value.upper()}_{suffix}")
        image = cv2.cvtColor(packed, conversion)
    else:
        raise ValueError(f"Unsupported Orbbec color format: {fmt}")
    if image.shape != (height, width, 3):
        raise ValueError(f"Unexpected decoded Orbbec image shape: {image.shape}")
    return np.array(image, dtype=np.uint8, order="C", copy=True)


class OrbbecCamera(Camera):
    config_class = OrbbecCameraConfig

    def __init__(self, config: OrbbecCameraConfig):
        super().__init__(config)
        self.config = config
        self._condition = threading.Condition()
        self._lifecycle_lock = threading.RLock()
        self._stop = threading.Event()
        self._thread = None
        self._pipeline = self._device = self._context = None
        self._connected = False
        self._error = None
        self._frame = None
        self._received_at = 0.0
        self._sequence = self._consumed = 0
        self._last_frame_key = None
        self.selected_profile = None
        self.serial_number = config.serial_number

    @property
    def is_connected(self):
        # Remains True after a worker error until disconnect releases resources.
        return self._connected

    @staticmethod
    def find_cameras():
        sdk = _load_sdk()
        context = sdk.Context()
        devices = context.query_devices()
        return [{"name": devices.get_device_name_by_index(i),
                 "serial_number": devices.get_device_serial_number_by_index(i),
                 "uid": devices.get_device_uid_by_index(i), "type": "orbbec"}
                for i in range(devices.get_count())]

    def _select_device(self, sdk):
        self._context = sdk.Context()
        devices = self._context.query_devices()
        serials = [devices.get_device_serial_number_by_index(i) for i in range(devices.get_count())]
        if not serials:
            raise RuntimeError("No Orbbec cameras found. Check USB connection, SDK model support and udev permissions.")
        if self.config.serial_number is None:
            if len(serials) != 1:
                raise ValueError(f"Multiple Orbbec cameras found; specify serial_number. Available: {serials}")
            self.serial_number = serials[0]
        else:
            self.serial_number = self.config.serial_number
        if self.serial_number not in serials:
            raise ValueError(f"Orbbec serial {self.serial_number!r} not found; available: {serials}")
        self._device = devices.get_device_by_serial_number(self.serial_number)
        self._pipeline = sdk.Pipeline(self._device)

    def get_supported_profiles(self):
        """Inspect color profiles without starting a stream. Do not call while connected."""
        with self._lifecycle_lock:
            if self._connected or self._pipeline is not None:
                raise RuntimeError("Disconnect before listing profiles")
            try:
                sdk = _load_sdk()
                self._select_device(sdk)
                return [info for _, info in _profiles(self._pipeline, sdk)]
            finally:
                self._pipeline = self._device = self._context = None

    def connect(self, warmup=True):
        with self._lifecycle_lock:
            if self._connected:
                self._check_ready()
                return
            if self._thread is not None:
                raise RuntimeError("Previous Orbbec reader has not stopped")
            sdk = _load_sdk()
            start_attempted = False
            try:
                self._select_device(sdk)
                available = _profiles(self._pipeline, sdk)
                preferred = FORMATS if self.config.pixel_format == "AUTO" else (self.config.pixel_format,)
                matches = [(p, info) for p, info in available
                           if (info['width'], info['height'], info['fps']) == (self.width, self.height, self.fps)
                           and info['pixel_format'] in preferred]
                if not matches:
                    raise ValueError(f"Unsupported Orbbec profile {self.width}x{self.height}@{self.fps} {self.config.pixel_format}; available: {[info for _, info in available]}")
                profile, self.selected_profile = min(matches, key=lambda item: preferred.index(item[1]['pixel_format']))
                stream_config = sdk.Config()
                stream_config.enable_stream(profile)
                with self._condition:
                    self._stop.clear()
                    self._error = self._frame = self._last_frame_key = None
                    self._sequence = self._consumed = 0
                    self._received_at = 0.0
                start_attempted = True
                self._pipeline.start(stream_config)
                self._connected = True
                self._thread = threading.Thread(target=self._reader, name=f"orbbec-{self.serial_number}", daemon=True)
                self._thread.start()
                if warmup:
                    self.async_read(timeout_ms=self.config.startup_timeout_ms)
                logger.info("Orbbec %s connected: %s", self.serial_number, self.selected_profile)
            except BaseException:
                if start_attempted:
                    try:
                        self.disconnect()
                    except Exception:
                        logger.exception("Orbbec cleanup failed after connection error")
                else:
                    self._pipeline = self._device = self._context = None
                    self.selected_profile = None
                raise

    def _reader(self):
        try:
            while not self._stop.is_set():
                frames = self._pipeline.wait_for_frames(100)
                if frames is None:
                    continue
                frame = frames.get_color_frame()
                if frame is None:
                    continue
                key = (frame.get_index(), frame.get_timestamp_us())
                if key == self._last_frame_key:
                    continue
                image = frame_to_image(frame, self.config.color_mode)
                if image.shape != (self.height, self.width, 3):
                    raise ValueError("Orbbec frame dimensions changed from the configured dataset shape")
                with self._condition:
                    self._frame = image
                    self._last_frame_key = key
                    self._received_at = time.monotonic()
                    self._sequence += 1
                    self._condition.notify_all()
        except Exception as exc:
            with self._condition:
                if not self._stop.is_set():
                    self._error = exc
                self._condition.notify_all()

    def _check_ready(self):
        if not self._connected or self._stop.is_set():
            raise DeviceNotConnectedError("Orbbec camera is disconnected")
        if self._error is not None:
            raise RuntimeError(f"Orbbec capture failed: {self._error}") from self._error

    def read(self):
        return self.async_read(timeout_ms=self.config.frame_timeout_ms)

    def async_read(self, timeout_ms=None):
        timeout_ms = self.config.frame_timeout_ms if timeout_ms is None else timeout_ms
        if not math.isfinite(timeout_ms) or timeout_ms < 0:
            raise ValueError("timeout_ms must be finite and nonnegative")
        deadline = time.monotonic() + timeout_ms / 1000
        with self._condition:
            while True:
                self._check_ready()
                if (self._frame is not None and self._sequence > self._consumed
                        and (time.monotonic() - self._received_at) * 1000 <= self.config.max_frame_age_ms):
                    self._consumed = self._sequence
                    return self._frame.copy()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"No new Orbbec frame from {self.serial_number} within {timeout_ms}ms")
                self._condition.wait(remaining)

    def read_latest(self, max_age_ms=500):
        if not math.isfinite(max_age_ms) or max_age_ms < 0:
            raise ValueError("max_age_ms must be finite and nonnegative")
        with self._condition:
            self._check_ready()
            if self._frame is None:
                raise RuntimeError("Orbbec has not captured a frame yet")
            if (time.monotonic() - self._received_at) * 1000 > max_age_ms:
                raise TimeoutError("Latest Orbbec frame is stale")
            return self._frame.copy()

    def disconnect(self):
        with self._lifecycle_lock:
            with self._condition:
                self._connected = False
                self._stop.set()
                self._condition.notify_all()
            thread, pipeline = self._thread, self._pipeline
            if thread is not None:
                thread.join(timeout=1.0)
            try:
                if pipeline is not None:
                    pipeline.stop()
            finally:
                if thread is not None and thread.is_alive():
                    thread.join(timeout=2.0)
                    if thread.is_alive():
                        raise RuntimeError("Orbbec reader did not stop; reconnect is blocked")
                self._thread = None
                self._pipeline = self._device = self._context = None
                with self._condition:
                    self._frame = None
                self.selected_profile = None
