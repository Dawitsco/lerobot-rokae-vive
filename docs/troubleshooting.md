**English** | [简体中文](zh-CN/troubleshooting.md)

# Troubleshooting

| Symptom | Check |
| --- | --- |
| Empty dependency directory | `git submodule update --init --recursive` |
| Wrong source revision/patch conflict | Match dependencies.lock.json; preserve your edits before resolving |
| `display_cameras` unknown | Activate the intended environment, source scripts/env.sh and apply patches |
| Camera type `orbbec` unknown | Editable-install the camera distribution; PYTHONPATH alone is insufficient |
| SDK import fails | Official pyorbbecsdk2 wheel must match Python, OS and architecture |
| No camera windows | Desktop display and GUI-enabled cv2; disable preview for headless use |
| Unsupported camera profile | List --profiles for that exact serial; do not assume 640x480@30 support |
| `known devices: []` / stale tracker | Pairing, USB rules, lighthouse visibility, calibration, CLI output |
| `Another survive-cli process` | Stop manual CLI/other tracker consumers before recording |
| Robot info timeout | Server environment running, IPC/TCP address and port match |
| Missing `AR5-5_08R-W4C5C7-ZY2` URDF | Run scripts/setup/install_robot_models.py; see robot_models.md for other models |
| Native SDK ABI error | Server binary is Python 3.10; use server environment, not recording Python 3.11 |
| Wrong direction or unexpected distance | Check frames/calibration, R_tracker_world, tool offset and units |
| Reset moves robot unexpectedly | Explicitly disable initialization to skip legacy server reset; do not omit it |
| Slow loop | Camera FPS/USB bandwidth, encoding load, preview overhead and control frequency |

Do not treat connection checks as validation of frame alignment or physical
motion. Recheck mapping after changing tracker pairing, lighthouse placement,
robot mounting, TCP or model files. See each setup guide for concrete commands.
