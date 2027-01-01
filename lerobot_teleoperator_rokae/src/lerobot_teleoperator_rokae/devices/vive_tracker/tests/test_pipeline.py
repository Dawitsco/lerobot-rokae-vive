"""Offline geometry, pipeline, and shared Rokae IK regression checks."""

from copy import deepcopy
import unittest
from unittest import mock

import numpy as np

from lerobot.configs.types import PipelineFeatureType
from lerobot.processor.core import TransitionKey
from lerobot.processor.pipeline import DataProcessorPipeline, ProcessorStepRegistry

from lerobot_teleoperator_rokae.teleop_common import ArmConfig
from lerobot_teleoperator_rokae.teleop_common import pipeline_base
from rokae_python_wrapper.rokae_kinematics.action_fields import read_action_cart_pos
from rokae_python_wrapper.rokae_kinematics.transform_utils import (
    pose_to_transform,
)

from ..pipeline import build_vive_arm_pipeline
from ..processor import (
    ViveDeltaPosEndInRefToFlanInBaseProcessor,
    ViveIntegrateFlanInBaseFromStartProcessor,
)

AXES = ("x", "y", "z", "wx", "wy", "wz")


def observation(prefix="", cart=(0.3, 0.1, 0.5, 0, 0, 0), joint_num=7):
    result = {f"{prefix}cart_pos{i}": float(value) for i, value in enumerate(cart)}
    result.update({f"{prefix}joint_pos{i}": 0.01 * i for i in range(joint_num)})
    result[f"{prefix}psi"] = 0.25
    return result


def action(prefix="", delta=(0, 0, 0, 0, 0, 0), active=True):
    result = {f"{prefix}target_{axis}": float(value) for axis, value in zip(AXES, delta)}
    result[f"{prefix}posture_active"] = active
    return result


def run_steps(pipeline, command, obs):
    processor = DataProcessorPipeline(
        steps=pipeline.steps, to_transition=lambda item: item, to_output=lambda item: item
    )
    return processor({TransitionKey.ACTION: command, TransitionKey.OBSERVATION: obs})[
        TransitionKey.ACTION
    ]


class Solver:
    def __init__(self, joint_num):
        self.joint_num = joint_num
        self.calls = []
        self.ok = True
        self.resets = 0

    def request_reset(self):
        self.resets += 1

    def solve(self, target, q_current, period, **kwargs):
        self.calls.append((target.copy(), q_current.copy(), period, kwargs))
        return (q_current + 0.1).tolist(), self.ok


class PipelineTests(unittest.TestCase):
    def build(self, arms=None):
        if arms is None:
            arms = [ArmConfig(robot_type="AR5-5_07R-W4C1C1")]
        with mock.patch.object(
            pipeline_base, "create_cartesian_ik_solver",
            side_effect=lambda joint_num, **kwargs: Solver(joint_num),
        ) as factory:
            pipeline = build_vive_arm_pipeline(arms=arms, control_period=1 / 30)
        return pipeline, factory

    def test_single_arm_cumulative_delta_is_applied_once_and_input_is_preserved(self):
        pipeline, _ = self.build()
        obs = observation()
        command = action(delta=(0.01, -0.02, 0, 0, 0, 0.2))
        original = deepcopy(command)
        first = run_steps(pipeline, command, obs)
        second = run_steps(pipeline, command, obs)
        self.assertEqual(command, original)
        self.assertEqual(first, second)
        np.testing.assert_allclose(read_action_cart_pos(first), [0.31, 0.08, 0.5, 0, 0, 0.2])
        self.assertFalse(any("target_" in key or "posture_active" in key for key in first))
        self.assertEqual(first["psi"], 0.25)
        self.assertAlmostEqual(first["joint_pos0"], 0.1)
        call = pipeline.runtimes[0].ik_solver.calls[-1]
        self.assertTrue(call[3]["posture_active"])
        np.testing.assert_allclose(call[3]["cart_vel"], np.zeros(6), atol=1e-12)

    def test_dual_arm_targets_and_runtime_are_independent(self):
        pipeline, _ = self.build([
            ArmConfig(key_prefix="left_", robot_type="left_model"),
            ArmConfig(key_prefix="right_", robot_type="right_model"),
        ])
        obs = observation("left_") | observation("right_", cart=(-0.3, 0, 0.4, 0, 0, 0))
        command = action("left_", (0.01, 0, 0, 0, 0, 0)) | action(
            "right_", (0, 0.02, 0, 0, 0, 0), active=False
        )
        output = run_steps(pipeline, command, obs)
        self.assertAlmostEqual(output["left_cart_pos0"], 0.31)
        self.assertAlmostEqual(output["right_cart_pos1"], 0.02)
        self.assertFalse(pipeline.runtimes[1].ik_solver.calls[0][3]["posture_active"])
        self.assertIsNot(
            pipeline.runtimes[0].session_start_pos_flan_in_base,
            pipeline.runtimes[1].session_start_pos_flan_in_base,
        )
        self.assertTrue(pipeline.is_bimanual)

    def test_tool_offset_and_rotated_reference_match_pico_geometry(self):
        cfg = ArmConfig(
            robot_type="test_model",
            tool_end_pos=np.array([0.1, 0, 0, 0, 0, 0]),
            tool_ref_pos=np.array([0, 0, 0, 0, 0, np.pi / 2]),
        )
        pipeline, _ = self.build([cfg])
        run_steps(pipeline, action(delta=(0.02, 0, 0, 0, 0, 0.1)), observation())
        # Initial flange x=.2. Reference +x maps to base +y.
        # Tool lever arm adds -.01m in base y for the .1rad z rotation.
        expected = pose_to_transform(np.array([0.2, 0.11, 0.5, 0, 0, 0.1]))
        np.testing.assert_allclose(pipeline.runtimes[0].ik_solver.calls[0][0], expected, atol=1e-12)

    def test_reset_recaptures_reference_and_resets_solver(self):
        pipeline, _ = self.build()
        run_steps(pipeline, action(delta=(0.1, 0, 0, 0, 0, 0)), observation())
        solver = pipeline.runtimes[0].ik_solver
        pipeline.reset_all()
        runtime = pipeline.runtimes[0]
        self.assertIsNone(runtime.session_start_pos_flan_in_base)
        self.assertIsNone(runtime.session_start_ori_flan_in_base)
        self.assertIsNone(runtime.cart_pos_flan_in_base)
        self.assertEqual(solver.resets, 1)
        output = run_steps(pipeline, action(), observation(cart=(0.8, 0, 0.4, 0, 0, 0)))
        self.assertAlmostEqual(output["cart_pos0"], 0.8)

    def test_failed_ik_holds_previous_pose_and_observed_joints(self):
        pipeline, _ = self.build()
        obs = observation()
        first = run_steps(pipeline, action(delta=(0.01, 0, 0, 0, 0, 0)), obs)
        pipeline.runtimes[0].ik_solver.ok = False
        failed = run_steps(pipeline, action(delta=(0.5, 0, 0, 0, 0, 0)), obs)
        np.testing.assert_allclose(read_action_cart_pos(failed), read_action_cart_pos(first))
        for i in range(7):
            self.assertEqual(failed[f"joint_pos{i}"], obs[f"joint_pos{i}"])

    def test_gripper_disabled_and_feature_schema_matches_output(self):
        for prefixes in (("",), ("left_", "right_")):
            with self.subTest(prefixes=prefixes):
                pipeline, _ = self.build([
                    ArmConfig(key_prefix=prefix, robot_type="test_model") for prefix in prefixes
                ])
                obs, command = {}, {}
                for prefix in prefixes:
                    obs.update(observation(prefix))
                    command.update(action(prefix))
                    command[f"{prefix}gripper_trigger"] = 1.0
                    command[f"{prefix}gripper_pos"] = 0.0
                features = {PipelineFeatureType.ACTION: {key: type(value) for key, value in command.items()}}
                for step in pipeline.steps:
                    features = step.transform_features(features)
                output = run_steps(pipeline, command, obs)
                self.assertEqual(set(output), set(features[PipelineFeatureType.ACTION]))
                self.assertFalse(any("gripper" in key for key in output))
                self.assertIsNone(pipeline.gripper_processor)

    def test_shared_solver_factory_receives_joint_limits_and_six_axis_connection(self):
        lower, upper = np.full(6, -1.0), np.full(6, 1.0)
        cfg = ArmConfig(
            joint_num=6, robot_ip="192.0.2.1", trans_max_vel=0.15,
            joint_position_lower_limits=lower, joint_position_upper_limits=upper,
        )
        pipeline, factory = self.build([cfg])
        self.assertEqual(factory.call_args.args, (6,))
        self.assertEqual(factory.call_args.kwargs["robot_ip"], "192.0.2.1")
        self.assertIs(factory.call_args.kwargs["joint_position_lower_limits"], lower)
        self.assertIs(factory.call_args.kwargs["joint_position_upper_limits"], upper)
        output = run_steps(pipeline, action(), observation(joint_num=6))
        self.assertEqual(len([key for key in output if key.startswith("joint_pos")]), 6)

    def test_bad_layout_or_period_fails_before_solver_initialization(self):
        with mock.patch.object(pipeline_base, "create_cartesian_ik_solver") as factory:
            for prefixes in ((), ("left_",), ("", ""), ("left_", "left_"), ("left_", "right_", "")):
                with self.subTest(prefixes=prefixes), self.assertRaises(ValueError):
                    build_vive_arm_pipeline(
                        arms=[ArmConfig(key_prefix=prefix) for prefix in prefixes], control_period=1 / 30
                    )
            for period in (0, -1, float("nan"), float("inf")):
                with self.subTest(period=period), self.assertRaises(ValueError):
                    build_vive_arm_pipeline(arms=[ArmConfig()], control_period=period)
            factory.assert_not_called()

    def test_nonfinite_delta_never_reaches_solver(self):
        pipeline, _ = self.build()
        for invalid in (float("nan"), float("inf")):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "finite"):
                run_steps(pipeline, action(delta=(invalid, 0, 0, 0, 0, 0)), observation())
        self.assertEqual(pipeline.runtimes[0].ik_solver.calls, [])

    def test_vive_processor_registry_names(self):
        self.assertIs(
            ProcessorStepRegistry.get("vive_delta_pos_end_in_ref_to_flan_in_base_processor"),
            ViveDeltaPosEndInRefToFlanInBaseProcessor,
        )
        self.assertIs(
            ProcessorStepRegistry.get("vive_integrate_flan_in_base_from_start_processor"),
            ViveIntegrateFlanInBaseFromStartProcessor,
        )


class PinkIntegrationTests(unittest.TestCase):
    def test_real_seven_axis_ik_for_single_and_dual_arm(self):
        for prefixes in (("",), ("left_", "right_")):
            with self.subTest(prefixes=prefixes):
                pipeline = build_vive_arm_pipeline(
                    arms=[
                        ArmConfig(key_prefix=prefix, robot_type="AR5-5_07R-W4C1C1")
                        for prefix in prefixes
                    ],
                    control_period=1 / 30,
                )
                obs, command, starts = {}, {}, []
                for cfg, rt in zip(pipeline.arms, pipeline.runtimes):
                    q = np.array([0.1, -0.3, 0.2, 0.6, -0.2, 0.2, 0.1])
                    rt.ik_solver.reset(q)
                    start = rt.ik_solver.get_solved_pose().copy()
                    starts.append(start)
                    obs.update(observation(cfg.key_prefix, start))
                    obs.update({f"{cfg.key_prefix}joint_pos{i}": float(value) for i, value in enumerate(q)})
                    command.update(action(cfg.key_prefix, (0.001, 0, 0, 0, 0, 0)))
                for _ in range(10):
                    output = run_steps(pipeline, command, obs)
                    for cfg in pipeline.arms:
                        for i in range(7):
                            obs[f"{cfg.key_prefix}joint_pos{i}"] = output[f"{cfg.key_prefix}joint_pos{i}"]
                for cfg, rt, start in zip(pipeline.arms, pipeline.runtimes, starts):
                    solved = rt.ik_solver.get_solved_pose()
                    self.assertTrue(np.all(np.isfinite(solved)))
                    self.assertGreater(solved[0] - start[0], 0.0005)
                    self.assertLess(np.linalg.norm(solved[:3] - (start[:3] + [0.001, 0, 0])), 0.0005)
                    np.testing.assert_allclose(read_action_cart_pos(output, cfg.key_prefix), solved)
                    self.assertFalse(any("gripper" in key for key in output))


if __name__ == "__main__":
    unittest.main()
