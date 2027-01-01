"""Configuration for an RGB-only Orbbec camera."""
from dataclasses import dataclass
from math import isfinite

from lerobot.cameras.configs import CameraConfig, ColorMode


@CameraConfig.register_subclass("orbbec")
@dataclass(kw_only=True)
class OrbbecCameraConfig(CameraConfig):
    # Explicit dimensions let LeRobot build dataset features before connect().
    width: int = 640
    height: int = 480
    fps: int = 30
    serial_number: str | None = None
    color_mode: ColorMode = ColorMode.RGB
    # AUTO selects a supported format at the EXACT requested width/height/fps.
    pixel_format: str = "AUTO"
    startup_timeout_ms: int = 5000
    frame_timeout_ms: int = 200
    max_frame_age_ms: int = 500

    def __post_init__(self):
        for name in ("width", "height", "fps", "startup_timeout_ms", "frame_timeout_ms", "max_frame_age_ms"):
            value = getattr(self, name)
            if type(value) is not int or value <= 0 or not isfinite(value):
                raise ValueError(f"{name} must be a positive integer")
        if self.serial_number is not None and (not isinstance(self.serial_number, str) or not self.serial_number.strip()):
            raise ValueError("serial_number must be a nonempty string or null")
        self.color_mode = ColorMode(self.color_mode)
        self.pixel_format = self.pixel_format.upper()
        if self.pixel_format not in ("AUTO", "RGB", "BGR", "MJPG", "YUYV", "UYVY"):
            raise ValueError("pixel_format must be AUTO, RGB, BGR, MJPG, YUYV or UYVY")
