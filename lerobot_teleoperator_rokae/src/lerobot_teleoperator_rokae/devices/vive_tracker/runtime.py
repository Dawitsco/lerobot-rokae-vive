"""Persistent IK and episode-reference state for each Vive-controlled arm."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.spatial.transform import Rotation as R

from lerobot_teleoperator_rokae.teleop_common import CoreArmRuntime


@dataclass
class ViveArmRuntime(CoreArmRuntime):
    # Flange pose captured from robot feedback at the start of the episode.
    # Translation is in meters and orientation is a scalar-first quaternion.
    session_start_pos_flan_in_base: np.ndarray | None = None
    session_start_ori_flan_in_base: np.ndarray | None = None

    def session_start_pose(self) -> np.ndarray:
        """Return the captured flange pose as xyz and Euler xyz radians."""
        if (
            self.session_start_pos_flan_in_base is None
            or self.session_start_ori_flan_in_base is None
        ):
            raise RuntimeError("Capture the Vive session reference before applying pose deltas")
        orientation = R.from_quat(
            np.roll(self.session_start_ori_flan_in_base, -1)
        ).as_euler("xyz")
        return np.concatenate([self.session_start_pos_flan_in_base, orientation])
