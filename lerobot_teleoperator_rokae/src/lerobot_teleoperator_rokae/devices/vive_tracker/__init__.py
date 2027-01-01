"""Vive teleoperator configuration and lazy device import."""

from .config_vive_tracker import ViveConfig, ViveTrackerConfig

__all__ = ["ViveConfig", "ViveTrackerConfig", "ViveTracker"]


def __getattr__(name: str):
    if name == "ViveTracker":
        from .vive_tracker import ViveTracker

        return ViveTracker
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
