#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source scripts/env.sh
export PYTHONDONTWRITEBYTECODE=1
python scripts/setup/apply_patches.py --check
python - <<'TESTS'
import unittest
from lerobot.utils.import_utils import register_third_party_plugins
register_third_party_plugins()
loader = unittest.TestLoader()
suite = unittest.TestSuite([
    loader.discover("tests", top_level_dir="tests"),
    loader.discover("lerobot_camera_orbbec/tests", top_level_dir="lerobot_camera_orbbec/tests"),
    loader.discover("lerobot_teleoperator_rokae/src/lerobot_teleoperator_rokae/devices/vive_tracker/tests",
                    top_level_dir="lerobot_teleoperator_rokae/src"),
])
result = unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(not result.wasSuccessful())
TESTS
