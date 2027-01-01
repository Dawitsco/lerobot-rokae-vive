# Orbbec RGB camera plugin for LeRobot

The plugin implements LeRobot's Camera interface and registers camera type
`orbbec`. Install it in editable mode through `scripts/setup/install.sh`.
The official `pyorbbecsdk2` SDK wheel is installed separately; it imports as
`pyorbbecsdk`. See [camera setup](../docs/orbbec_setup.md).

Each camera has a background reader and a latest-frame buffer. `async_read()`
returns a new fresh frame, `read_latest()` peeks with an age check. Images are
owned contiguous HxWx3 uint8 arrays. RGB is the default; depth is not recorded.
Exact width/height/fps profiles are required. AUTO tries RGB/BGR/MJPG/YUYV/UYVY.
Multiple cameras are not hardware synchronized.

The patched recorder accepts `display_cameras: true` and displays observation
frames without extra camera reads. Esc/q or closing a window stops recording.
GUI updates can pause while episodes are being encoded. Missing desktop/GUI
support disables preview with a warning. `display_data` controls Rerun separately.

Use `python -m lerobot_camera_orbbec.check_camera --help` for diagnostics.
Run `./scripts/test_offline.sh` from the repository root for simulated tests.
