"""Single- and dual-arm Vive teleoperation using libsurvive pose feedback."""

from __future__ import annotations

import argparse
import json
import logging
import time
from typing import Any

from .base import ViveInputSpec, ViveTeleopBase
from .config_vive_tracker import ViveConfig
from .libsurvive_client import LibsurviveClient


def _build_input_specs(config: ViveConfig) -> dict[str, ViveInputSpec]:
    if config.mode != "both":
        return {"single_arm": ViveInputSpec(pose_source=config.mode.upper(), action_prefix="")}
    return {
        f"{side}_arm": ViveInputSpec(
            pose_source=getattr(config, f"{side}_arm_token"),
            action_prefix=side,
        )
        for side in ("left", "right")
    }


class ViveTracker(ViveTeleopBase):
    """Emit cumulative Cartesian pose deltas for each tracked arm.

    Translation is in meters and rotation is a world-frame rotation vector in
    radians. Fresh tracking enables motion by default. set_active(False) clutches
    the trackers; set_active(True) resumes from a new tracker reference.

    mode="wm0" or "wm1" selects a single tracker and uses unprefixed action
    keys, following PicoSingle. mode="both" uses left_ and right_ action keys.
    Gripper control is disabled in every mode.
    """

    config_class = ViveConfig
    name = "vive_tracker"

    def __init__(
        self, config: ViveConfig, *, client: LibsurviveClient | None = None
    ) -> None:
        super().__init__(config, input_specs=_build_input_specs(config), client=client)

    def get_action(self) -> dict[str, Any]:
        """Return target_{x,y,z,wx,wy,wz} and posture_active for selected arms."""
        action = {}
        with self._state_lock:
            self._check_connected()
            now = time.monotonic()
            for arm_name, input_spec in self.input_specs.items():
                state = self.arm_states[arm_name]
                if state.received_at is None or now - state.received_at > self.cfg.max_pose_age:
                    state.hold_pose()
                prefix = f"{input_spec.action_prefix}_" if input_spec.action_prefix else ""
                action[f"{prefix}target_x"] = float(state.current_delta_xyz[0])
                action[f"{prefix}target_y"] = float(state.current_delta_xyz[1])
                action[f"{prefix}target_z"] = float(state.current_delta_xyz[2])
                action[f"{prefix}target_wx"] = float(state.current_delta_rot[0])
                action[f"{prefix}target_wy"] = float(state.current_delta_rot[1])
                action[f"{prefix}target_wz"] = float(state.current_delta_rot[2])
                action[f"{prefix}posture_active"] = bool(state.was_active)
        return action


def main() -> None:
    """Print tracker actions for a standalone device check."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode", type=str.lower, choices=("wm0", "wm1", "both"), default="both",
        help="Select WM0, WM1, or both trackers (default: both). Gripper control is disabled.",
    )
    parser.add_argument("--libsurvive-dir")
    parser.add_argument("--left-arm-token", default="WM1", help="Left arm tracker in both mode")
    parser.add_argument("--right-arm-token", default="WM0", help="Right arm tracker in both mode")
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--startup-timeout", type=float, default=30.0)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    teleop = ViveTracker(ViveConfig(**vars(args)))
    try:
        teleop.connect()
        while True:
            print(json.dumps(teleop.get_action()), flush=True)
            time.sleep(1.0 / teleop.cfg.fps)
    except KeyboardInterrupt:
        pass
    finally:
        teleop.disconnect()


if __name__ == "__main__":
    main()
