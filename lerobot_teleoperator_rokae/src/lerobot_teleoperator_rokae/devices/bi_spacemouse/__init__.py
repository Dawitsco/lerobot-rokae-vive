"""Load the device implementation when requested."""

__all__ = ["BiSpacemouse"]


def __getattr__(name: str):
    if name == "BiSpacemouse":
        from .bi_spacemouse import BiSpacemouse

        return BiSpacemouse
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
