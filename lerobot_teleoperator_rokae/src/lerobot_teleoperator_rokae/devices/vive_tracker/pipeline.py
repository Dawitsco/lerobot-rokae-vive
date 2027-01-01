"""Build the Vive Cartesian-to-joint pipeline using shared Rokae IK."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

from lerobot_teleoperator_rokae.teleop_common import (
    ArmConfig,
    ArmPipeline,
    PosFlanInBaseToEndInRefProcessor,
    SolveArmProcessor,
    init_arm_pipeline,
)

from .processor import (
    ViveDeltaPosEndInRefToFlanInBaseProcessor,
    ViveIntegrateFlanInBaseFromStartProcessor,
)
from .runtime import ViveArmRuntime


@dataclass
class ViveArmPipeline(ArmPipeline[ViveArmRuntime]):
    def reset_kinematics(self) -> None:
        """Reset IK and recapture robot references on the next observation."""
        super().reset_kinematics()
        for runtime in self.runtimes:
            runtime.session_start_pos_flan_in_base = None
            runtime.session_start_ori_flan_in_base = None


def _runtime_factory(initial_gripper_state: int) -> ViveArmRuntime:
    return ViveArmRuntime(gripper_state=initial_gripper_state)


def build_vive_arm_pipeline(
    *, arms: list[ArmConfig], control_period: float
) -> ViveArmPipeline:
    """Build a pose-only pipeline for one arm or two arms.

    Use key_prefix="" for either single-arm Vive mode. For dual-arm mode use
    "left_" and "right_". ArmConfig supplies robot type/IP, tool transforms and
    joint limits to the shared 6-axis xCore or 7-axis Pink IK backend.

    Pass steps to the LeRobot teleop action processor and its resulting action
    to the existing Rokae robot action processor. Call reset_all alongside
    ViveTracker.reset_for_new_episode when starting a new episode.
    """
    if not isfinite(control_period) or control_period <= 0:
        raise ValueError("Vive control_period must be finite and positive")
    prefixes = [arm.key_prefix for arm in arms]
    if prefixes != [""] and not (
        len(prefixes) == 2 and set(prefixes) == {"left_", "right_"}
    ):
        raise ValueError(
            "Vive arms must use one empty key_prefix for single-arm mode "
            "or 'left_' and 'right_' for dual-arm mode"
        )
    pipeline = ViveArmPipeline(arms=arms, control_period=control_period)
    init_arm_pipeline(pipeline, _runtime_factory)
    pipeline.steps = [
        ViveDeltaPosEndInRefToFlanInBaseProcessor(pipeline),
        ViveIntegrateFlanInBaseFromStartProcessor(pipeline),
        SolveArmProcessor(pipeline),
        PosFlanInBaseToEndInRefProcessor(pipeline),
    ]
    return pipeline


__all__ = ["ViveArmPipeline", "build_vive_arm_pipeline"]
