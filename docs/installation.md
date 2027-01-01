**English** | [简体中文](zh-CN/installation.md)

# Installation

## Supported arrangement

Target: Linux desktop, tested software APIs from LeRobot 0.4.4, Python 3.11 for
recording and Python 3.10 for the currently available Rokae SDK server binary.
The two processes communicate over ZMQ. HIL-SERL has its own environment and is
not required for this repository. Six-axis xCore IK also needs a compatible SDK
in the IK process; the documented client-only Python 3.11 path targets 7-axis
Pink/Pinocchio IK.

Install Git, Git LFS, patch, compiler/build tools and the libsurvive dependencies
listed in its guide. Then clone recursively and create the recording environment:

```bash
git clone --recurse-submodules https://github.com/Dawitsco/lerobot-rokae-vive.git
cd lerobot-rokae-vive
conda env create -f environment.yml
conda activate rokae-vive
./scripts/setup/install.sh
source scripts/env.sh
```

The installer verifies `dependencies.lock.json`, applies patches idempotently,
installs LeRobot from its submodule, resolves recording dependencies, and installs
our three integration packages plus the wrapper in editable mode. After those
steps succeed, it copies the [bundled URDF and mesh assets](robot_models.md) into
the wrapper model directory. Nothing is
installed into another conda environment. It does not build libsurvive, install
USB rules, install the Orbbec SDK wheel or start hardware; follow the linked guides.

`--no-deps` is used only for local plugins after their shared dependencies have
been installed. The camera SDK is an explicit later installation step. Editable
installation is required for camera discovery: PYTHONPATH alone does not create
the distribution metadata that LeRobot scans for `lerobot_camera_*` plugins.

The source launcher prefers this checkout's LeRobot and integration packages.
Avoid activating this source environment in a shell that is operating your
previous installation. To try it using an existing `dexjoco-dc`, activate that
environment and source `scripts/env.sh`; this changes that shell's import paths.
Do not reinstall editable packages into your working environment just to inspect
this copy. A separate `rokae-vive` environment keeps installations isolated.

## Dependency patches

- `lerobot-record.patch`: robot/teleop pipeline hooks, initialization, unlimited
  episodes, stop handling and camera preview.
- `rokae-client-python311.patch`: permits installation of the wrapper's Python
  client/7-axis kinematics on Python 3.11. It does not change or rebuild the
  Python 3.10 native server SDK.

```bash
python scripts/setup/apply_patches.py --check
python scripts/setup/apply_patches.py
```

`--check` accepts either pristine pinned source or an already applied patch;
normal mode applies missing patches. A mismatched commit or conflicting edit
fails without applying any patches. Submodules show expected local changes after
setup; those changes are preserved by the main repository's patch files, not by
creating unpublished dependency commits. Do not use `git submodule update --force`.

`dependencies.lock.json` pins source commits; `environment.yml` and requirements
are installation specifications, not a full platform lock. `tested_versions.json`
records selected versions from the original working environment for comparison.
Choose a PyTorch/CUDA build matching the target workstation when GPU training is
needed; this package preparation does not validate a fresh CUDA installation.

Finish [Vive](vive_tracker_setup.md), [camera](orbbec_setup.md), and
[robot](rokae_setup.md) setup, then run `./scripts/test_offline.sh`.
