#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
source scripts/env.sh
python scripts/setup/apply_patches.py --check
# --check accepts clean source, so also require the recording integration to be installed.
python -c 'from lerobot.scripts.lerobot_record import RecordConfig; assert "display_cameras" in RecordConfig.__dataclass_fields__, "Run python scripts/setup/apply_patches.py first"'
if [[ -n "${RECORD_TASKSET_CPUS:-}" ]]; then
  exec taskset -c "$RECORD_TASKSET_CPUS" python -m lerobot.scripts.lerobot_record "$@"
fi
exec python -m lerobot.scripts.lerobot_record "$@"
