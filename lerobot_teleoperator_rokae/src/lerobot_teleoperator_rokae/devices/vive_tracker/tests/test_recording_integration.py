"""Offline tests for Vive registration and the Rokae recording entry point."""

from contextlib import ExitStack, nullcontext
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

import draccus
import numpy as np

from lerobot.processor import make_default_processors
from lerobot.scripts import lerobot_record
from lerobot.teleoperators.utils import make_teleoperator_from_config
from lerobot_robot_rokae.devices.rokae_robot.config_rokae_robot import (
    CallbackMode, ControlMode, RokaeRobotConfig,
)
from lerobot_robot_rokae.devices.bi_rokae_robot.config_bi_rokae_robot import BiRokaeRobotConfig
from lerobot_robot_rokae.devices.rokae_robot.rokae_robot import RokaeRobot
from lerobot_robot_rokae.record import rokae_record_plugin as plugin
from lerobot_teleoperator_rokae.teleop_common import pipeline_base
from lerobot_teleoperator_rokae.devices.spacemouse.pipeline import find_arm_pipeline

from .. import ViveConfig, ViveTracker, ViveTrackerConfig
from .test_pipeline import Solver, action, observation

ROOT = Path(__file__).resolve().parents[6]
CONFIG = ROOT / "config/record/single_vive_example.yaml"


class Client:
    def __init__(self):
        self.calls = []
        self.reset_count = 0
        self.running = False

    def get_robot_info(self):
        return {"joint_num": 7, "type": "AR5-5_07R-W4C1C1", "robot_ip": "192.0.2.1"}

    def get_state(self, quantities):
        values = {
            "joint_pos_real": [0.01 * i for i in range(7)],
            "cart_pos_real": [0.3, 0.1, 0.5, 0, 0, 0],
            "psi": 0.0, "gripper_pos": [1.0],
        }
        return {key: values[key] for key in quantities}

    def send_action_and_get_state(self, **kwargs):
        self.calls.append(kwargs)
        return self.get_state(kwargs["quantities"])

    def reset_position(self):
        self.reset_count += 1

    def is_in_realtime_loop(self):
        return self.running

    def start_realtime_loop(self, *args):
        self.running = True

    def stop_realtime_loop(self):
        self.running = False

    def open_gripper(self):
        raise AssertionError("Unexpected gripper command")

    def close_gripper(self):
        raise AssertionError("Unexpected gripper command")


def robot():
    result = object.__new__(RokaeRobot)
    result.id = "offline"
    result.robot_type = "rokae_robot"
    result.cfg = RokaeRobotConfig(control_mode=ControlMode.JOINT_POSITION)
    result.joint_num = 7
    result.client = Client()
    result.cameras = {}
    result.tool_end_pos = np.zeros(6)
    result.tool_ref_pos = np.zeros(6)
    result.base_frame_in_world = np.zeros(6)
    result.joint_position_lower_limits = None
    result.joint_position_upper_limits = None
    result.joint_coupling_limit = None
    result.callback_mode = CallbackMode.JOINT_POS
    result.interpolate_time = 1 / 30
    result.gripper_pos_cur = 1.0
    return result


class RecordingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.solver_patch = mock.patch.object(
            pipeline_base, "create_cartesian_ik_solver",
            side_effect=lambda joint_num, **kwargs: Solver(joint_num),
        )
        self.solver_patch.start()
        self.addCleanup(self.solver_patch.stop)

    def config(self):
        with mock.patch("sys.argv", ["record"]):
            cfg = draccus.parse(lerobot_record.RecordConfig, args=[f"--config_path={CONFIG}"])
        cfg.teleop.initialization = None  # Legacy reset coverage; homing has dedicated tests.
        cfg.teleop.calibration_dir = Path(self.temp.name)
        return cfg

    def pipelines(self, cfg, device):
        return plugin.maybe_make_rokae_pipelines(
            cfg, device, None, *make_default_processors()
        )

    def test_yaml_discovery_factory_and_backward_compatible_config_import(self):
        cfg = self.config()
        self.assertIs(ViveConfig, ViveTrackerConfig)
        self.assertIsInstance(cfg.teleop, ViveTrackerConfig)
        self.assertEqual(cfg.teleop.mode, "wm0")
        device = make_teleoperator_from_config(cfg.teleop)
        self.assertIsInstance(device, ViveTracker)
        self.assertEqual(device.input_specs["single_arm"].pose_source, "WM0")

    def test_single_pipeline_to_robot_sender_has_no_gripper_command(self):
        cfg = self.config()
        device = robot()
        teleop_processor, robot_processor, _ = self.pipelines(cfg, device)
        output = teleop_processor((action(delta=(.01, 0, 0, 0, 0, 0)), observation()))
        command = robot_processor((output, observation()))
        self.assertEqual(set(command), {f"joint_pos{i}" for i in range(7)})
        device.send_action(command)
        call = device.client.calls[-1]
        self.assertEqual(call["action_type"], "joint_pos")
        self.assertIsNone(call["gripper_pos"])
        self.assertAlmostEqual(call["interpolate_time"], 1 / 30)
        self.assertEqual(device.gripper_pos_cur, 1.0)

    def test_dual_pipeline_and_wrong_mode_validation(self):
        cfg = self.config()
        cfg.teleop = ViveConfig(mode="both")
        cfg.robot = BiRokaeRobotConfig(
            left_control_mode=ControlMode.JOINT_POSITION,
            right_control_mode=ControlMode.JOINT_POSITION,
        )
        device = SimpleNamespace(left_arm=robot(), right_arm=robot())
        teleop_processor, robot_processor, _ = self.pipelines(cfg, device)
        obs = observation("left_") | observation("right_")
        output = teleop_processor((action("left_") | action("right_"), obs))
        command = robot_processor((output, obs))
        self.assertEqual(set(command), {f"{side}_joint_pos{i}" for side in ("left", "right") for i in range(7)})
        cfg.robot = RokaeRobotConfig()
        with self.assertRaisesRegex(ValueError, "requires"):
            self.pipelines(cfg, robot())

    def test_episode_reset_clears_tracker_reference_and_skips_gripper(self):
        cfg = self.config()
        device = robot()
        processor, _, _ = self.pipelines(cfg, device)
        processor((action(), observation()))
        tracker = mock.Mock(name="tracker")
        tracker.name = "vive_tracker"
        tracker.cfg = cfg.teleop
        with mock.patch.object(plugin, "POSTURE_RESET_SETTLE_STEPS", 1):
            with mock.patch.object(plugin.time, "sleep"):
                plugin.reset_robot_and_grippers(device, tracker, processor)
        tracker.reset_for_new_episode.assert_called_once()
        self.assertEqual(device.client.reset_count, 1)
        self.assertIsNone(find_arm_pipeline(processor.steps).runtimes[0].session_start_pos_flan_in_base)
        self.assertTrue(all(call["gripper_pos"] is None for call in device.client.calls))

    def test_explicit_gripper_command_still_supported(self):
        device = robot()
        device.send_action({**{f"joint_pos{i}": 0.0 for i in range(7)}, "gripper_pos": 0.0})
        self.assertEqual(device.client.calls[-1]["gripper_pos"], 0.0)
        self.assertEqual(device.gripper_pos_cur, 0.0)

    def test_fallback_sender_omits_gripper_operations(self):
        device = robot()
        client = SimpleNamespace(
            set_target_joint_pos=mock.Mock(), get_state=device.client.get_state,
            open_gripper=mock.Mock(), close_gripper=mock.Mock(),
        )
        device.client = client
        device.send_action({f"joint_pos{i}": 0.0 for i in range(7)})
        client.set_target_joint_pos.assert_called_once()
        client.open_gripper.assert_not_called()
        client.close_gripper.assert_not_called()

    def test_episode_limit_and_unlimited_stop(self):
        for limit, stop_after, expected, empty in ((0, 103, 103, False), (3, 103, 3, False), (0, 0, 0, False), (0, 1, 1, True)):
            with self.subTest(limit=limit, stop_after=stop_after, empty=empty):
                cfg = self.config()
                cfg.dataset.num_episodes = limit
                cfg.dataset.push_to_hub = False
                cfg.play_sounds = False
                device = robot()
                tracker = ViveTracker(cfg.teleop)
                dataset = mock.Mock()
                dataset.num_episodes = 0
                dataset.episode_buffer = {"size": 0 if empty else 1}
                events = {"exit_early": False, "rerecord_episode": False,
                          "stop_recording": stop_after == 0}
                counts = {"record": 0, "reset": 0}
                def loop(**kwargs):
                    if kwargs.get("dataset") is not None:
                        counts["record"] += 1
                        if counts["record"] == stop_after:
                            events["stop_recording"] = True
                            events["exit_early"] = True
                        if counts["record"] > 105:
                            raise AssertionError("Recorder ignored stop event")
                    else:
                        counts["reset"] += 1
                def save():
                    if events["stop_recording"]:
                        self.assertFalse(device.is_connected)
                    dataset.num_episodes += 1
                dataset.save_episode.side_effect = save
                with ExitStack() as stack:
                    patches = [
                        mock.patch.object(lerobot_record, "make_robot_from_config", return_value=device),
                        mock.patch.object(lerobot_record, "make_teleoperator_from_config", return_value=tracker),
                        mock.patch.object(tracker, "connect"),
                        mock.patch.object(lerobot_record.LeRobotDataset, "create", return_value=dataset),
                        mock.patch.object(lerobot_record, "VideoEncodingManager", side_effect=lambda _: nullcontext()),
                        mock.patch.object(lerobot_record, "init_keyboard_listener", return_value=(None, events)),
                        mock.patch.object(lerobot_record, "record_loop", side_effect=loop),
                        mock.patch.object(lerobot_record, "log_say"),
                        mock.patch.object(lerobot_record, "init_logging"),
                        mock.patch.object(lerobot_record, "is_headless", return_value=True),
                        mock.patch.object(plugin, "reset_robot_and_grippers", return_value=True),
                    ]
                    for patch in patches:
                        stack.enter_context(patch)
                    lerobot_record.record.__wrapped__(cfg)
                self.assertEqual(counts["record"], expected)
                self.assertEqual(counts["reset"], max(0, expected - 1))
                self.assertEqual(dataset.num_episodes, 0 if empty else expected)
                dataset.finalize.assert_called_once()

    def test_interrupt_stops_devices_before_video_flush_and_finalization(self):
        from contextlib import contextmanager
        cfg = self.config()
        cfg.dataset.push_to_hub = False
        device = robot()
        tracker = ViveTracker(cfg.teleop)
        dataset = mock.Mock()
        dataset.num_episodes = 0
        events = {"exit_early": False, "stop_recording": False, "rerecord_episode": False}
        order = []
        disconnect_robot = device.disconnect
        def stop_robot():
            order.append("robot_stop")
            disconnect_robot()
        def stop_tracker():
            order.append("tracker_stop")
        @contextmanager
        def video_manager(_):
            try:
                yield
            finally:
                self.assertFalse(device.client.running)
                self.assertIn("tracker_stop", order)
                order.append("video_flush")
        def finalize():
            self.assertFalse(device.client.running)
            order.append("finalize")
        dataset.finalize.side_effect = finalize
        def say(message, *args, **kwargs):
            if message == "Stop recording":
                self.assertFalse(device.client.running)
                order.append("stop_speech")
        with ExitStack() as stack:
            for patch in (
                mock.patch.object(lerobot_record, "make_robot_from_config", return_value=device),
                mock.patch.object(lerobot_record, "make_teleoperator_from_config", return_value=tracker),
                mock.patch.object(tracker, "connect"),
                mock.patch.object(tracker, "disconnect", side_effect=stop_tracker),
                mock.patch.object(device, "disconnect", side_effect=stop_robot),
                mock.patch.object(lerobot_record.LeRobotDataset, "create", return_value=dataset),
                mock.patch.object(lerobot_record, "VideoEncodingManager", video_manager),
                mock.patch.object(lerobot_record, "init_keyboard_listener", return_value=(None, events)),
                mock.patch.object(lerobot_record, "record_loop", side_effect=KeyboardInterrupt),
                mock.patch.object(lerobot_record, "log_say", side_effect=say),
                mock.patch.object(lerobot_record, "init_logging"),
                mock.patch.object(plugin, "reset_robot_and_grippers", return_value=True),
            ):
                stack.enter_context(patch)
            with self.assertRaises(KeyboardInterrupt):
                lerobot_record.record.__wrapped__(cfg)
        self.assertLess(order.index("robot_stop"), order.index("video_flush"))
        self.assertLess(order.index("tracker_stop"), order.index("stop_speech"))
        self.assertLess(order.index("robot_stop"), order.index("finalize"))
        dataset.finalize.assert_called_once()
        dataset.save_episode.assert_not_called()

    def test_record_entry_point_runs_pipeline_and_saves_frames(self):
        cfg = self.config()
        cfg.dataset.num_episodes = 2
        cfg.dataset.episode_time_s = 0.04
        cfg.dataset.reset_time_s = 0.01
        cfg.dataset.push_to_hub = False
        cfg.play_sounds = False
        device = robot()
        tracker = ViveTracker(cfg.teleop)
        frames = []
        preview = mock.Mock()
        preview.update.return_value = False
        preview.close.side_effect = lambda: self.assertFalse(device.is_connected)
        dataset = mock.Mock()
        dataset.fps = cfg.dataset.fps
        dataset.num_episodes = 0
        dataset.add_frame.side_effect = frames.append

        def create_dataset(*args, **kwargs):
            dataset.features = kwargs["features"]
            return dataset

        def save_episode():
            dataset.num_episodes += 1

        dataset.save_episode.side_effect = save_episode
        events = {"exit_early": False, "stop_recording": False, "rerecord_episode": False}
        with ExitStack() as stack:
            stack.enter_context(mock.patch.object(lerobot_record, "make_robot_from_config", return_value=device))
            stack.enter_context(mock.patch.object(lerobot_record, "make_teleoperator_from_config", return_value=tracker))
            stack.enter_context(mock.patch.object(tracker, "connect"))
            stack.enter_context(mock.patch.object(tracker, "get_action", side_effect=lambda: action(delta=(.001, 0, 0, 0, 0, 0))))
            stack.enter_context(mock.patch.object(lerobot_record.LeRobotDataset, "create", side_effect=create_dataset))
            stack.enter_context(mock.patch.object(lerobot_record, "VideoEncodingManager", side_effect=lambda _: nullcontext()))
            stack.enter_context(mock.patch.object(lerobot_record, "init_keyboard_listener", return_value=(None, events)))
            stack.enter_context(mock.patch.object(lerobot_record, "log_say"))
            stack.enter_context(mock.patch.object(lerobot_record, "init_logging"))
            stack.enter_context(mock.patch.object(lerobot_record, "is_headless", return_value=True))
            stack.enter_context(mock.patch.object(plugin, "POSTURE_RESET_SETTLE_STEPS", 0))
            stack.enter_context(mock.patch("lerobot_camera_orbbec.preview.CameraPreview", return_value=preview))
            result = lerobot_record.record.__wrapped__(cfg)
        self.assertIs(result, dataset)
        self.assertGreater(preview.update.call_count, len(frames))  # Includes reset interval.
        preview.close.assert_called_once()
        self.assertGreater(len(frames), 0)
        self.assertEqual(dataset.num_episodes, 2)
        self.assertEqual(device.client.reset_count, 2)
        self.assertEqual(cfg.robot.control_loop_fps, cfg.dataset.fps)
        self.assertTrue(device.client.calls)
        self.assertTrue(all(call["gripper_pos"] is None for call in device.client.calls))
        names = dataset.features["action"]["names"]
        self.assertFalse(any("gripper" in name or "target_" in name for name in names))
        self.assertIn("joint_pos0", names)
        self.assertIn("cart_pos0", names)
        self.assertTrue(all(np.all(np.isfinite(frame["action"])) for frame in frames))
        dataset.finalize.assert_called_once()


if __name__ == "__main__":
    unittest.main()
