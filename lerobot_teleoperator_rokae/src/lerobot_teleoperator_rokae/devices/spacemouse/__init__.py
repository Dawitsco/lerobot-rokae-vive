"""Load the device implementation when requested."""

__all__ = ["Spacemouse"]


def __getattr__(name: str):
    if name == "Spacemouse":
        from .spacemouse import Spacemouse

        return Spacemouse
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
