**English** | [简体中文](zh-CN/vive_tracker_setup.md)

# Vive trackers using libsurvive

Our backend starts `bin/survive-cli` as a subprocess and reads its POSE stream.
It does not use a Pico client or Python libsurvive binding. The matching backend
source is pinned at `third_party/libsurvive` with its own upstream license.

## Build and USB access (Ubuntu/Debian)

From the repository root:

```bash
sudo apt update
sudo apt install build-essential cmake zlib1g-dev libx11-dev libusb-1.0-0-dev \
  freeglut3-dev liblapacke-dev libopenblas-dev libatlas-base-dev coreutils procps
git submodule update --init --recursive
./scripts/setup/build_libsurvive.sh
sudo cp third_party/libsurvive/useful_files/81-vive.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules
sudo udevadm trigger
```

Reconnect the receivers after installing rules. Do not run the recorder as root.
Close SteamVR and other tracker consumers before using libsurvive. Pair each
tracker to its receiver using your supported pairing workflow; pairing and
lighthouse calibration are different operations.

## Calibration and identifying trackers

With powered lighthouses and visible trackers:

```bash
cd third_party/libsurvive
./bin/survive-cli
```

Allow the trackers to remain stationary in view of the lighthouses while
calibration converges. The pinned upstream documents calibration storage as
`$XDG_CONFIG_HOME/libsurvive/config.json` (normally `~/.config/libsurvive`);
some driver modes use other files. Do not publish these room-specific files.
If lighthouses move, recalibrate with `./bin/survive-cli --force-calibrate`.
Inspect tracking quality and units before robot operation; impossible distances
are a calibration/tracking issue, not a reason to blindly change meter scaling.

Stop this manual CLI before starting the checker or recorder: our backend starts
its own CLI and rejects a second active `survive-cli` process. From the main root:

```bash
conda activate rokae-vive
source scripts/env.sh
./scripts/check_connections.sh --mode wm0 --duration 10
```

A missing robot server produces robot timeout diagnostics; tracker startup still
requires valid poses. `known devices: []` means no fresh recognized pose has
arrived. Check USB, pairing, visibility and calibration before increasing timeout.

`LIBSURVIVE_DIR` defaults to this repo's `third_party/libsurvive` when sourcing
`scripts/env.sh`. To use a separately built checkout, set it before sourcing:

```bash
export LIBSURVIVE_DIR=/path/to/libsurvive
source scripts/env.sh
```

`teleop.libsurvive_dir` overrides that environment variable. The directory must
contain executable `bin/survive-cli`. The adapter supplies record-stdout flags,
checks process health and rejects stale/malformed pose updates.

## Tracker mapping and motion

- `mode: wm0`: one robot controlled by WM0.
- `mode: wm1`: one robot controlled by WM1.
- `mode: both`: defaults to WM1 for left arm and WM0 for right arm; override
  `left_arm_token` and `right_arm_token` based on observed device tokens.

Verify device mapping after pairing/reconnecting; WM tokens are not camera-style
persistent serial configuration. Single and dual robot types must match the mode.
Tracker positions are meters; quaternions are wxyz. `R_tracker_world` specifies
extrinsic xyz Euler degrees for the tracking-frame-to-robot-world rotation.
`xyz_scale_factor`, `rot_scale_factor`, velocity limits and filter settings are
in `config_vive_tracker.py`. Reference capture is not axis calibration.

Cartesian tracker actions pass through `SolveArmProcessor` to generate joint
position commands. Gripper commands are omitted. The public examples explicitly
set `initialization.enabled: false`, following the current robot pose at each
new reference. Do not omit initialization expecting the same behavior: omitted
initialization retains the upstream episode-reset path.

For optional homing, replace ALL placeholder home poses with validated measured
poses, then enable initialization in a local config. Single mode requires
`home_poses.single_arm`; dual requires `left_arm` and `right_arm`. Home values are
mm/degrees in the relevant robot's base frame, converted before IK. After reaching
home and settling, follow the green prompt to hold trackers still for reference
capture. Timeout/IK failure aborts. The approach is not a collision planner.

See [recording](recording.md) for stop keys and [upstream libsurvive docs](../third_party/libsurvive/README.md)
for supported hardware and calibration details. A standalone HIL-SERL intervention
server is future work; this package currently feeds the LeRobot recording pipeline.
