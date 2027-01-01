#!/usr/bin/env bash
# Install into the CURRENT environment. Does not create environments or start hardware.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
python -c 'import sys; assert sys.version_info[:2] == (3, 11), "Use the Python 3.11 recording environment"'
python scripts/setup/apply_patches.py
python -m pip install 'setuptools>=71,<81' wheel
python -m pip install -e ./lerobot -r requirements-recording.txt
# The wrapper's dependencies are provided above; SDK server uses a separate Python 3.10 environment.
python -m pip install --no-deps --no-build-isolation \
  -e ./rokae_python_wrapper -e ./lerobot_robot_rokae \
  -e ./lerobot_teleoperator_rokae -e ./lerobot_camera_orbbec
# Install robot models only after all Python package installations succeed.
python scripts/setup/install_robot_models.py
printf '%s\n' 'Next: docs/vive_tracker_setup.md and docs/orbbec_setup.md (SDK wheel and optional desktop preview).'
