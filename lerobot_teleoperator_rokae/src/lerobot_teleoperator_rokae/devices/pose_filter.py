"""Pose filtering shared by the Pico and Vive teleoperators."""

from __future__ import annotations

import numpy as np
from rokae_python_wrapper.joint_fir_filter import SlideWindowFilter
from scipy.spatial.transform import Rotation as R

_ROT_EPS = 1e-12


def continuous_rotvec_for_rotation(rotation: R, previous: np.ndarray) -> np.ndarray:
    """Return a rotvec for ``rotation`` using the branch closest to ``previous``."""
    rotvec = rotation.as_rotvec()
    previous = np.asarray(previous, dtype=np.float64).reshape(3)
    norm = float(np.linalg.norm(rotvec))
    if norm < _ROT_EPS:
        return rotvec

    axis = rotvec / norm
    projected_prev = float(np.dot(previous, axis))
    k_center = int(round((projected_prev - norm) / (2.0 * np.pi)))
    candidates = [
        rotvec + (2.0 * np.pi * k) * axis
        for k in range(k_center - 2, k_center + 3)
    ]
    return min(candidates, key=lambda candidate: float(np.linalg.norm(candidate - previous)))


class PoseDeltaFirFilter:
    """FIR filter for cumulative Cartesian delta targets.

    Translation is filtered on increments. Rotation input/output is a rotvec target,
    and the filter smooths SO(3) increments using left-multiplied deltas to match
    the downstream flange/base delta application semantics.
    """

    def __init__(self, init_pos: np.ndarray, window_sizes: list[int]) -> None:
        if len(window_sizes) != 2:
            raise ValueError("window_sizes must contain exactly two values")

        init_pos = np.asarray(init_pos, dtype=np.float64).reshape(6)
        self._trans_filter1 = SlideWindowFilter(window_sizes[0])
        self._trans_filter2 = SlideWindowFilter(window_sizes[1])
        self._rot_filter1 = SlideWindowFilter(window_sizes[0])
        self._rot_filter2 = SlideWindowFilter(window_sizes[1])
        self._last_pos_in = init_pos.copy()
        self._last_pos_out = init_pos.copy()
        self._last_pos_out_stage1 = init_pos.copy()
        self._last_R_in = R.from_rotvec(init_pos[3:])
        self._last_R_out = R.from_rotvec(init_pos[3:])
        self._last_R_out_stage1 = R.from_rotvec(init_pos[3:])

    def update(self, delta_pose: np.ndarray) -> np.ndarray:
        delta_pose = np.asarray(delta_pose, dtype=np.float64).reshape(6)

        delta_trans_in = delta_pose[:3] - self._last_pos_in[:3]
        delta_trans_1 = self._trans_filter1.filter(delta_trans_in)
        delta_trans_out = self._trans_filter2.filter(delta_trans_1)
        trans_stage1 = self._last_pos_out_stage1[:3] + delta_trans_1
        trans_out = self._last_pos_out[:3] + delta_trans_out

        R_in = R.from_rotvec(delta_pose[3:])
        rotvec_delta_in = (R_in * self._last_R_in.inv()).as_rotvec()
        rotvec_delta_1 = self._rot_filter1.filter(rotvec_delta_in)
        rotvec_delta_out = self._rot_filter2.filter(rotvec_delta_1)
        R_stage1 = R.from_rotvec(rotvec_delta_1) * self._last_R_out_stage1
        R_out = R.from_rotvec(rotvec_delta_out) * self._last_R_out
        rot_stage1 = continuous_rotvec_for_rotation(R_stage1, self._last_pos_out_stage1[3:])
        rot_out = continuous_rotvec_for_rotation(R_out, self._last_pos_out[3:])

        pos_stage1 = np.concatenate([trans_stage1, rot_stage1])
        pos_out = np.concatenate([trans_out, rot_out])

        self._last_pos_in = delta_pose.copy()
        self._last_pos_out = pos_out.copy()
        self._last_pos_out_stage1 = pos_stage1.copy()
        self._last_R_in = R_in
        self._last_R_out = R_out
        self._last_R_out_stage1 = R_stage1
        return pos_out

    def reset(self, init_pos: np.ndarray) -> None:
        init_pos = np.asarray(init_pos, dtype=np.float64).reshape(6)
        self._trans_filter1.reset()
        self._trans_filter2.reset()
        self._rot_filter1.reset()
        self._rot_filter2.reset()
        self._last_pos_in = init_pos.copy()
        self._last_pos_out = init_pos.copy()
        self._last_pos_out_stage1 = init_pos.copy()
        self._last_R_in = R.from_rotvec(init_pos[3:])
        self._last_R_out = R.from_rotvec(init_pos[3:])
        self._last_R_out_stage1 = R.from_rotvec(init_pos[3:])
