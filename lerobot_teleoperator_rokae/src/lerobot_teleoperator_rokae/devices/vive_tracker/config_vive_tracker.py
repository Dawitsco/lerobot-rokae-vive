from dataclasses import dataclass, field
from math import isfinite

from lerobot.teleoperators.config import TeleoperatorConfig


@dataclass
class ViveInitializationConfig:
    enabled: bool = True  # False starts from the current pose without homing.
    # Tool/end pose in robot BASE: xyz millimeters, extrinsic xyz Euler degrees.
    # Keys: single_arm for wm0/wm1; left_arm and right_arm for both.
    home_poses: dict[str, list[float]] = field(default_factory=dict)
    translation_speed: float = 0.02  # m/s
    rotation_speed: float = 0.08  # rad/s
    position_tolerance: float = 0.002  # meters
    orientation_tolerance: float = 0.02  # radians
    settle_seconds: float = 1.0
    home_timeout: float = 90.0
    tracker_stable_seconds: float = 2.0
    tracker_position_tolerance: float = 0.003  # meters
    tracker_orientation_tolerance: float = 0.03  # radians
    tracker_timeout: float = 60.0

    def __post_init__(self):
        for name, value in vars(self).items():
            if name not in ("home_poses", "enabled") and (not isfinite(value) or value <= 0):
                raise ValueError(f"initialization.{name} must be finite and positive")
        for name, pose in self.home_poses.items():
            if len(pose) != 6 or not all(isfinite(v) for v in pose):
                raise ValueError(f"Home pose {name!r} needs six finite values (mm, degrees)")
        if self.home_timeout <= self.settle_seconds or self.tracker_timeout <= self.tracker_stable_seconds:
            raise ValueError("Initialization timeouts must exceed settling/stability durations")


@TeleoperatorConfig.register_subclass("vive_tracker")
@dataclass
class ViveTrackerConfig(TeleoperatorConfig):
    """Single- or dual-arm Vive pose configuration with gripper control disabled."""

    # wm0/wm1 selects a libsurvive tracker; both uses the arm-token mapping.
    mode: str = field(default="both", kw_only=True)

    initialization: ViveInitializationConfig | None = None

    # Exact device tokens reported in libsurvive POSE records.
    right_arm_token: str = "WM0"
    left_arm_token: str = "WM1"
    fps: float = 30.0  # Teleoperator update rate in Hz.

    # None lets the reader use LIBSURVIVE_DIR or ~/libsurvive.
    libsurvive_dir: str | None = None
    startup_timeout: float = 30.0  # Seconds to acquire the first fresh pose.
    max_pose_age: float = 0.25  # Maximum age in seconds since receiving a pose.

    xyz_scale_factor: float = 1.0
    rot_scale_factor: float = 0.25
    # Rotation from libsurvive's tracking frame to the robot world frame.
    # Extrinsic xyz Euler angles in degrees; calibrate for the physical setup.
    R_tracker_world: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    trans_max_vel: float = 0.1  # m/s
    rot_max_vel: float = 0.2  # rad/s
    filter_enabled: bool = True
    # None selects the Pico FIR convention: two 50-sample stages at 1000 Hz,
    # scaled to fps with a minimum window size of one sample.
    filter_window_sizes: list[int] | None = None

    def __post_init__(self) -> None:
        if isinstance(self.mode, str):
            self.mode = self.mode.lower()
        if self.mode not in ("wm0", "wm1", "both"):
            raise ValueError(
                f"ViveConfig.mode must be 'wm0', 'wm1', or 'both', got {self.mode!r}"
            )
        if self.initialization is not None:
            expected = {"left_arm", "right_arm"} if self.mode == "both" else {"single_arm"}
            if set(self.initialization.home_poses) != expected:
                raise ValueError(f"initialization.home_poses requires exactly {sorted(expected)}")
        sides = ("left", "right") if self.mode == "both" else ()
        for side in sides:
            name = f"{side}_arm_token"
            token = getattr(self, name)
            if not isinstance(token, str) or not token or any(char.isspace() for char in token):
                raise ValueError(f"ViveConfig.{name} must be a non-empty device token, got {token!r}")
        if self.mode == "both" and self.left_arm_token == self.right_arm_token:
            raise ValueError("ViveConfig requires a different tracker token for each arm in 'both' mode")

        for name in ("fps", "startup_timeout", "max_pose_age"):
            value = getattr(self, name)
            if not isfinite(value) or value <= 0:
                raise ValueError(f"ViveConfig.{name} must be finite and positive, got {value!r}")

        for name in ("xyz_scale_factor", "rot_scale_factor", "trans_max_vel", "rot_max_vel"):
            value = getattr(self, name)
            if not isfinite(value) or value < 0:
                raise ValueError(f"ViveConfig.{name} must be finite and non-negative, got {value!r}")

        if len(self.R_tracker_world) != 3 or not all(isfinite(angle) for angle in self.R_tracker_world):
            raise ValueError("ViveConfig.R_tracker_world must contain three finite Euler angles in degrees")

        if self.filter_window_sizes is not None:
            if len(self.filter_window_sizes) != 2 or any(
                type(size) is not int or size <= 0 for size in self.filter_window_sizes
            ):
                raise ValueError("ViveConfig.filter_window_sizes must contain exactly two positive integers")


# Preserve existing imports while matching LeRobot's device-factory naming.
ViveConfig = ViveTrackerConfig
