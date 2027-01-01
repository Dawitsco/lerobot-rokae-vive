"""LeRobot discovers this installed package and registers the Orbbec config."""
from .configuration_orbbec import OrbbecCameraConfig
from .camera_orbbec import OrbbecCamera

__all__ = ["OrbbecCamera", "OrbbecCameraConfig"]
