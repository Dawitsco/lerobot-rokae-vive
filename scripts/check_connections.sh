#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source scripts/env.sh
exec python -m lerobot_teleoperator_rokae.devices.vive_tracker.check_connections "$@"
