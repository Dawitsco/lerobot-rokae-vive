**English** | [简体中文](zh-CN/orbbec_setup.md)

# Orbbec RGB cameras

Two components are needed: our editable `lerobot_camera_orbbec` plugin and the
vendor SDK. The known working SDK distribution is **pyorbbecsdk2 2.1.4**, imported
as `pyorbbecsdk`. Select an official wheel matching Linux, CPU architecture and
Python 3.11 from [Orbbec's Python SDK releases](https://github.com/orbbec/pyorbbecsdk/releases).
Do not confuse the older similarly named `pyorbbecsdk` distribution with SDK v2.

In the recording environment:

```bash
python -m pip install /path/to/the/matching/pyorbbecsdk2-2.1.4-wheel.whl
python -c 'import pyorbbecsdk; import importlib.metadata as m; print(m.version("pyorbbecsdk2"))'
```

Replace the wheel path with the actual downloaded filename. The installer does
not download an arbitrary SDK automatically or redistribute a wheel. Install the
vendor's udev rules following the official SDK instructions and reconnect cameras
if USB access is denied. Check model/firmware support with the SDK v2 release.

## Device discovery and exact profiles

```bash
source scripts/env.sh
python -m lerobot_camera_orbbec.check_camera
python -m lerobot_camera_orbbec.check_camera --serial-number YOUR_SERIAL --profiles
python -m lerobot_camera_orbbec.check_camera --serial-number YOUR_SERIAL --stream --duration 10
```

Set each camera's serial_number, width, height and fps in your ignored local YAML.
Each of wrist_1, wrist_2 and external needs a different real serial. AUTO chooses
a supported pixel format at the exact dimensions/fps; it does not silently resize
images. Omitting serial_number is allowed only when exactly one camera is found.
Depth is not recorded. Multiple cameras are read independently, not synchronized
by hardware; USB bandwidth and supported profiles limit achievable recording FPS.

## Desktop preview

LeRobot depends on headless OpenCV by default. For OpenCV windows in a dedicated
recording environment, install ONE GUI-enabled OpenCV distribution after installing
all packages (the wheel names share the same cv2 import):

```bash
python -m pip uninstall -y opencv-python-headless opencv-python
python -m pip install 'opencv-python==4.12.0.88'
python -c 'import cv2; print(cv2.getBuildInformation())'
```

This is an intentional desktop substitution; `pip check` can report LeRobot's
headless-distribution requirement as missing. Do not install both wheels to silence
that metadata warning. For headless recording, retain LeRobot's headless dependency
and set `display_cameras: false`. Installing dependencies again can reinstall the
headless wheel; recheck GUI support afterward. Use a working local desktop display.

`display_cameras: true` opens one window per observation camera when recording
receives its first frames. RGB-to-BGR conversion only affects display. Esc/q or
closing a window requests recording stop. `display_data` controls Rerun separately.
Standalone diagnostics also support `--preview` and `--save-frame /tmp/orbbec.png`.
No diagnostics here start robot movement.
