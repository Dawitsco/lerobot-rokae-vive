#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
python scripts/setup/apply_patches.py --check
cmake -S third_party/libsurvive -B third_party/libsurvive/bin -DCMAKE_BUILD_TYPE=RelWithDebInfo
cmake --build third_party/libsurvive/bin --parallel "${BUILD_JOBS:-2}"
test -x third_party/libsurvive/bin/survive-cli
printf '%s\n' 'Built survive-cli. Follow docs/vive_tracker_setup.md for udev rules and calibration.'
