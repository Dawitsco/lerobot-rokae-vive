# Rokae + Vive teleoperation with LeRobot

Record Rokae robot demonstrations using Vive trackers through **libsurvive**,
Cartesian-to-joint IK, and Orbbec RGB cameras. Supports WM0, WM1 and dual-arm
operation. Gripper commands are disabled in the Vive path. Optional OpenCV
windows preview each recording camera.

This repository contains the integration packages and public examples. LeRobot,
the Rokae Python wrapper and libsurvive are pinned public Git submodules. Local
calibration, camera serials, datasets and vendor-specific robot models are not
included. The older Pico/SpaceMouse integrations remain as upstream components;
Vive does not require Pico's SDK.

## Installation

```bash
git clone --recurse-submodules https://github.com/YOUR_USERNAME/YOUR_REPO.git
cd YOUR_REPO
conda env create -f environment.yml
conda activate rokae-vive
./scripts/setup/install.sh
source scripts/env.sh
```

Continue with these guides before connecting hardware:

1. [Installation and environment split](docs/installation.md)
2. [Rokae server, SDK and robot models](docs/rokae_setup.md)
3. [Vive trackers and libsurvive](docs/vive_tracker_setup.md)
4. [Orbbec drivers and camera setup](docs/orbbec_setup.md)
5. [Recording, previews and stop keys](docs/recording.md)

Do not run the examples unchanged: configure IP addresses, robot model, payload,
coordinate alignment and camera serials in ignored `*.local.yaml` copies.
Public home positions are placeholders and initialization is disabled.

## Quick use after setup

In the server's Python 3.10 environment, start the wrapper as described in
[the Rokae guide](docs/rokae_setup.md). In the recording environment:

```bash
conda activate rokae-vive
source scripts/env.sh
./scripts/check_connections.sh --mode wm0
./scripts/record/rokae_record.sh --config_path=config/record/single_vive.local.yaml
```

The connection check reads tracker poses and robot information/state; recording
sends motion commands. No setup script starts robot motion automatically.

## Repository layout

```text
lerobot/                         # pinned LeRobot 0.4.4 submodule
rokae_python_wrapper/             # pinned wrapper submodule
third_party/libsurvive/           # pinned tracking backend submodule
lerobot_teleoperator_rokae/        # Vive + shared processors; upstream teleoperators
lerobot_robot_rokae/              # ZMQ robot integration and recording hooks
lerobot_camera_orbbec/            # Orbbec RGB adapter and OpenCV preview
config/                          # public single/dual-arm examples
patches/                         # reproducible dependency changes
scripts/                         # install, diagnostics, recording and tests
docs/                            # setup, troubleshooting and GitHub publication
```

Validation: **89 offline tests passed** using a clean recursive source checkout.
Run `./scripts/test_offline.sh` for mocked SDK/tracker/robot tests. See
[validation](docs/validation.md) for what has and has not been checked.
HIL-SERL's proposed Vive intervention server is not implemented here yet.

[GitHub upload instructions](docs/github_upload.md) ·
[Troubleshooting](docs/troubleshooting.md) ·
[Upstream attribution](UPSTREAM.md) · [License](LICENSE)
