#!/usr/bin/env bash
# Source this after activating the recording environment, from any directory.
ROKAE_PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export ROKAE_PROJECT_ROOT
export PYTHONPATH="$ROKAE_PROJECT_ROOT/lerobot/src:$ROKAE_PROJECT_ROOT/lerobot_teleoperator_rokae/src:$ROKAE_PROJECT_ROOT/lerobot_robot_rokae/src:$ROKAE_PROJECT_ROOT/lerobot_camera_orbbec/src:$ROKAE_PROJECT_ROOT/rokae_python_wrapper/src${PYTHONPATH:+:$PYTHONPATH}"
export LIBSURVIVE_DIR="${LIBSURVIVE_DIR:-$ROKAE_PROJECT_ROOT/third_party/libsurvive}"
