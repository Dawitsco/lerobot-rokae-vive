"""Convert cumulative Vive pose deltas into Rokae flange targets for IK."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.spatial.transform import Rotation as R

from lerobot.configs.types import PipelineFeatureType, PolicyFeature
from lerobot.processor.core import TransitionKey
from lerobot.processor.pipeline import ProcessorStep, ProcessorStepRegistry
from lerobot.utils.transition import Transition

from rokae_python_wrapper.rokae_kinematics.action_fields import (
    read_action_cart_pos,
    write_action_cart_pos,
)
from rokae_python_wrapper.rokae_kinematics.cartesian_frames import (
    apply_delta_pos_flan_in_base,
    delta_pos_end_in_ref_to_flan_in_base,
)
from lerobot_teleoperator_rokae.teleop_common import (
    ArmPipeline,
    ensure_cart_pos_flan_in_base,
)

from .runtime import ViveArmRuntime

_TARGET_AXES = ("x", "y", "z", "wx", "wy", "wz")


@ProcessorStepRegistry.register("vive_delta_pos_end_in_ref_to_flan_in_base_processor")
@dataclass
class ViveDeltaPosEndInRefToFlanInBaseProcessor(ProcessorStep):
    """Map cumulative end/reference deltas into flange/base deltas.

    The robot's observed end pose establishes a fixed episode reference.
    Rotation deltas use rotation vectors in radians, matching ViveTracker.
    Gripper fields are discarded while gripper control is disabled.
    """

    pipeline: ArmPipeline[ViveArmRuntime]

    def __call__(self, transition: Transition) -> Transition:
        transition = transition.copy()
        action = transition[TransitionKey.ACTION].copy()
        obs = transition[TransitionKey.OBSERVATION]

        for cfg, rt in zip(self.pipeline.arms, self.pipeline.runtimes):
            prefix = cfg.key_prefix
            delta = np.array(
                [action.pop(f"{prefix}target_{axis}", 0.0) for axis in _TARGET_AXES],
                dtype=np.float64,
            )
            if not np.all(np.isfinite(delta)):
                raise ValueError(f"Vive pose deltas for {prefix!r} must be finite")
            if (
                rt.session_start_pos_flan_in_base is None
                or rt.session_start_ori_flan_in_base is None
            ):
                ensure_cart_pos_flan_in_base(cfg, rt, obs)
                start = rt.cart_pos_flan_in_base
                rt.session_start_pos_flan_in_base = start[:3].copy()
                rt.session_start_ori_flan_in_base = np.roll(
                    R.from_euler("xyz", start[3:]).as_quat(), 1
                )
            delta_flan = delta_pos_end_in_ref_to_flan_in_base(
                delta,
                cfg.tool_end_pos,
                cfg.tool_ref_pos,
                cfg.base_frame_in_world,
                rt.session_start_pose(),
            )
            write_action_cart_pos(action, prefix, delta_flan)
            action.pop(f"{prefix}gripper_trigger", None)
            action.pop(f"{prefix}gripper_pos", None)

        transition[TransitionKey.ACTION] = action
        return transition

    def transform_features(
        self, features: dict[PipelineFeatureType, dict[str, PolicyFeature]]
    ) -> dict[PipelineFeatureType, dict[str, PolicyFeature]]:
        action_features = features[PipelineFeatureType.ACTION]
        for cfg in self.pipeline.arms:
            prefix = cfg.key_prefix
            for axis in _TARGET_AXES:
                action_features.pop(f"{prefix}target_{axis}", None)
            for i in range(6):
                action_features.setdefault(f"{prefix}cart_pos{i}", float)
            action_features.pop(f"{prefix}gripper_trigger", None)
            action_features.pop(f"{prefix}gripper_pos", None)
        return features


@ProcessorStepRegistry.register("vive_integrate_flan_in_base_from_start_processor")
@dataclass
class ViveIntegrateFlanInBaseFromStartProcessor(ProcessorStep):
    """Apply each cumulative delta to the fixed episode reference.

    Repeated tracker actions produce the same target, preventing repeated
    integration when the robot loop runs faster than the tracker.
    """

    pipeline: ArmPipeline[ViveArmRuntime]

    def __call__(self, transition: Transition) -> Transition:
        transition = transition.copy()
        action = transition[TransitionKey.ACTION].copy()
        for cfg, rt in zip(self.pipeline.arms, self.pipeline.runtimes):
            target = apply_delta_pos_flan_in_base(
                rt.session_start_pose(),
                read_action_cart_pos(action, cfg.key_prefix),
            )
            write_action_cart_pos(action, cfg.key_prefix, target)
        transition[TransitionKey.ACTION] = action
        return transition

    def transform_features(
        self, features: dict[PipelineFeatureType, dict[str, PolicyFeature]]
    ) -> dict[PipelineFeatureType, dict[str, PolicyFeature]]:
        # SolveArmProcessor consumes this flag before emitting robot actions.
        action_features = features[PipelineFeatureType.ACTION]
        for cfg in self.pipeline.arms:
            action_features.pop(f"{cfg.key_prefix}posture_active", None)
        return features


__all__ = [
    "ViveDeltaPosEndInRefToFlanInBaseProcessor",
    "ViveIntegrateFlanInBaseFromStartProcessor",
]
