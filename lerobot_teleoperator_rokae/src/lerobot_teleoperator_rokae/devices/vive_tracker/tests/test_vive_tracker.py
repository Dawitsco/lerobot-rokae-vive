from dataclasses import replace
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import draccus
import numpy as np
from lerobot.teleoperators.config import TeleoperatorConfig
from scipy.spatial.transform import Rotation as R

from .. import ViveConfig, ViveTracker
from ..base import ViveArmState
from ..libsurvive_client import LibsurviveClient, StalePoseError, TrackerError, TrackerPose, parse_pose


def pose(device="WM0", timestamp=1.0, position=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0)):
    quaternion = np.roll(R.from_rotvec(rotation).as_quat(), 1)
    return TrackerPose(device, timestamp, time.monotonic(), position, tuple(quaternion))


class FakeClient:
    def __init__(self):
        self.is_connected = False
        self.poses = {device: pose(device) for device in ("WM0", "WM1")}

    def connect(self):
        self.is_connected = True

    def disconnect(self):
        self.is_connected = False

    def get_poses(self):
        return dict(self.poses)

    def wait_for_poses(self, devices, timeout):
        return {device: self.poses[device] for device in devices}


class PoseTests(unittest.TestCase):
    def test_parser_units_quaternion_and_diagnostics(self):
        parsed = parse_pose("1.25 WM0 POSE 1 2 3 0.70710678 0 0 0.70710678", received_at=5.0)
        self.assertEqual(parsed.device, "WM0")
        self.assertEqual(parsed.position, (1, 2, 3))
        self.assertEqual(parsed.received_at, 5.0)
        rotation = R.from_quat(np.roll(parsed.quaternion_wxyz, -1))
        np.testing.assert_allclose(rotation.apply([1, 0, 0]), [0, 1, 0], atol=1e-7)
        for line in (
            "startup diagnostic", "1 LH0 LH_POSE 1 2 3 1 0 0 0",
            "nan WM0 POSE 1 2 3 1 0 0 0", "1 WM0 POSE inf 2 3 1 0 0 0",
            "1 WM0 POSE 1 2 3 0 0 0 0", "1 WM0 POSE 1 2 3 2 0 0 0",
            "1 WM0 POSE 1 2 3 1 0 0", "x WM0 POSE 1 2 3 1 0 0 0",
        ):
            with self.subTest(line=line):
                self.assertIsNone(parse_pose(line))

    def test_source_timestamp_order_is_per_device(self):
        client = LibsurviveClient()
        client._accept_line("2 WM0 POSE 1 2 3 1 0 0 0")
        original = client._poses["WM0"]
        for line in (
            "2 WM0 POSE 9 2 3 1 0 0 0", "1 WM0 POSE 9 2 3 1 0 0 0",
            "1 WM1 POSE 4 5 6 1 0 0 0", "nan WM0 POSE 1 2 3 1 0 0 0",
        ):
            client._accept_line(line)
        self.assertIs(client._poses["WM0"], original)
        self.assertEqual(client._poses["WM1"].position, (4, 5, 6))
        self.assertEqual(client.rejected_poses, 3)


class ConfigTests(unittest.TestCase):
    def test_modes_and_selected_tracker_validation(self):
        self.assertEqual(ViveConfig().mode, "both")
        for invalid in ("", "single", "dual", "left", "right", None):
            with self.subTest(mode=invalid), self.assertRaisesRegex(ValueError, "mode"):
                ViveConfig(mode=invalid)
        for mode in ("wm0", "wm1", "WM0", "WM1"):
            with self.subTest(mode=mode):
                config = ViveConfig(mode=mode, left_arm_token="", right_arm_token="")
                self.assertEqual(config.mode, mode.lower())
        with self.assertRaisesRegex(ValueError, "left_arm_token"):
            ViveConfig(mode="both", left_arm_token="")
        with self.assertRaisesRegex(ValueError, "different tracker token"):
            ViveConfig(mode="both", left_arm_token="WM0", right_arm_token="WM0")

    def test_mode_cli_parsing_and_config_round_trip(self):
        for mode in ("wm0", "wm1", "both"):
            with self.subTest(mode=mode):
                config = draccus.parse(ViveConfig, args=["--mode", mode])
                self.assertEqual(config.mode, mode)
                self.assertEqual(draccus.decode(TeleoperatorConfig, draccus.encode(config)), config)

    def test_standalone_cli_selects_mode_and_disconnects(self):
        from .. import vive_tracker

        for mode in ("wm0", "wm1", "both"):
            with self.subTest(mode=mode):
                with mock.patch.object(sys, "argv", ["vive_tracker", "--mode", mode]):
                    with mock.patch.object(vive_tracker, "ViveTracker") as constructor:
                        device = constructor.return_value
                        device.get_action.side_effect = KeyboardInterrupt
                        vive_tracker.main()
                        self.assertEqual(constructor.call_args.args[0].mode, mode)
                        device.connect.assert_called_once()
                        device.disconnect.assert_called_once()


class TeleopTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def make_teleop(self, **overrides):
        values = dict(
            calibration_dir=Path(self.temp.name), filter_enabled=False,
            xyz_scale_factor=1.0, rot_scale_factor=1.0,
            trans_max_vel=1000.0, rot_max_vel=1000.0,
        )
        values.update(overrides)
        client = FakeClient()
        teleop = ViveTracker(ViveConfig(**values), client=client)
        self.addCleanup(teleop.disconnect)
        # Deterministic math tests drive the same update method as the worker.
        with mock.patch("threading.Thread.start"):
            teleop.connect()
        return teleop, client

    def test_single_arm_action_schema_clutch_and_episode_reset(self):
        for mode, token in (("wm0", "WM0"), ("wm1", "WM1")):
            with self.subTest(mode=mode):
                teleop, client = self.make_teleop(
                    mode=mode, left_arm_token="WM0", right_arm_token="WM1",
                )
                self.assertEqual(set(teleop.arm_states), {"single_arm"})
                client.poses[token] = pose(token, 2, (0.1, 0, 0))
                teleop._update_inputs_from_libsurvive()
                action = teleop.get_action()
                expected = {
                    "target_x", "target_y", "target_z", "target_wx",
                    "target_wy", "target_wz", "posture_active",
                }
                self.assertEqual(set(action), expected)
                self.assertEqual(set(teleop.action_features), expected)
                self.assertAlmostEqual(action["target_x"], 0.1)
                teleop.set_active(False)
                self.assertFalse(teleop.get_action()["posture_active"])
                client.poses[token] = pose(token, 3, (5, 0, 0))
                teleop.set_active(True)
                teleop._update_inputs_from_libsurvive()
                self.assertAlmostEqual(teleop.get_action()["target_x"], 0.1)
                teleop.reset_for_new_episode()
                teleop._update_inputs_from_libsurvive()
                self.assertEqual(teleop.get_action()["target_x"], 0)

    def test_gripper_actions_and_features_are_inactive_in_every_mode(self):
        for mode in ("wm0", "wm1", "both"):
            with self.subTest(mode=mode):
                teleop, _ = self.make_teleop(mode=mode)
                self.assertFalse(any("gripper" in key for key in teleop.get_action()))
                self.assertFalse(any("gripper" in key for key in teleop.action_features))
                self.assertEqual(teleop.feedback_features, {})

    def test_arm_mapping_scaling_world_transform_and_features(self):
        teleop, client = self.make_teleop(
            left_arm_token="WM0", right_arm_token="WM1",
            R_tracker_world=[0, 0, 90], xyz_scale_factor=2.0, rot_scale_factor=0.5,
        )
        client.poses["WM0"] = pose("WM0", 2, (0.1, 0, 0), (0.2, 0, 0))
        teleop._update_inputs_from_libsurvive()
        action = teleop.get_action()
        self.assertEqual(set(action), set(teleop.action_features))
        self.assertTrue(all(isinstance(action[key], kind) for key, kind in teleop.action_features.items()))
        np.testing.assert_allclose(
            [action["left_target_x"], action["left_target_y"], action["left_target_z"]],
            [0, 0.2, 0], atol=1e-12,
        )
        np.testing.assert_allclose(
            [action["left_target_wx"], action["left_target_wy"], action["left_target_wz"]],
            [0, 0.1, 0], atol=1e-12,
        )
        self.assertEqual(action["right_target_y"], 0)
        self.assertTrue(action["left_posture_active"])

    def test_noncommuting_rotation_steps_compose_in_world_frame(self):
        teleop, client = self.make_teleop()
        first = R.from_rotvec([0.4, 0, 0])
        second = R.from_rotvec([0, 0.3, 0]) * first
        for timestamp, rotation in ((2, first), (3, second)):
            client.poses["WM0"] = pose("WM0", timestamp, rotation=rotation.as_rotvec())
            teleop._update_inputs_from_libsurvive()
        action = teleop.get_action()
        actual = R.from_rotvec([action[f"right_target_{axis}"] for axis in ("wx", "wy", "wz")])
        self.assertLess((actual * second.inv()).magnitude(), 1e-12)

    def test_duplicate_sample_does_not_integrate_twice(self):
        teleop, client = self.make_teleop()
        client.poses["WM0"] = pose("WM0", 2, (0.1, 0, 0))
        teleop._update_inputs_from_libsurvive()
        first = teleop.get_action()
        teleop._update_inputs_from_libsurvive()
        self.assertEqual(first, teleop.get_action())

    def test_velocity_limits_apply_to_vector_norm(self):
        teleop, client = self.make_teleop(fps=10, trans_max_vel=0.1, rot_max_vel=0.2)
        client.poses["WM0"] = pose("WM0", 2, (1, 1, 1), (1, 1, 1))
        teleop._update_inputs_from_libsurvive()
        state = teleop.arm_states["right_arm"]
        self.assertAlmostEqual(np.linalg.norm(state.current_delta_xyz), 0.01)
        self.assertAlmostEqual(np.linalg.norm(state.current_delta_rot), 0.02)

    def test_clutch_holds_target_and_rebases_on_resume(self):
        teleop, client = self.make_teleop()
        client.poses["WM0"] = pose("WM0", 2, (0.1, 0, 0))
        teleop._update_inputs_from_libsurvive()
        teleop.set_active(False, "right_arm")
        client.poses["WM0"] = pose("WM0", 3, (5, 0, 0))
        teleop._update_inputs_from_libsurvive()
        self.assertFalse(teleop.get_action()["right_posture_active"])
        self.assertTrue(teleop.get_action()["left_posture_active"])
        teleop.set_active(True, "right_arm")
        teleop._update_inputs_from_libsurvive()
        self.assertAlmostEqual(teleop.get_action()["right_target_x"], 0.1)
        client.poses["WM0"] = pose("WM0", 4, (5.2, 0, 0))
        teleop._update_inputs_from_libsurvive()
        self.assertAlmostEqual(teleop.get_action()["right_target_x"], 0.3)

    def test_stale_pose_freezes_filter_and_recovery_does_not_jump(self):
        teleop, client = self.make_teleop(filter_enabled=True, filter_window_sizes=[2, 2])
        client.poses["WM0"] = pose("WM0", 2, (0.4, 0, 0))
        teleop._update_inputs_from_libsurvive()
        held = teleop.get_action()["right_target_x"]
        self.assertAlmostEqual(held, 0.1)
        client.poses["WM0"] = replace(client.poses["WM0"], received_at=time.monotonic() - 1)
        teleop._update_inputs_from_libsurvive()
        self.assertFalse(teleop.get_action()["right_posture_active"])
        for _ in range(5):
            teleop._update_inputs_from_libsurvive()
            self.assertAlmostEqual(teleop.get_action()["right_target_x"], held)
        client.poses["WM0"] = pose("WM0", 3, (10, 0, 0))
        teleop._update_inputs_from_libsurvive()
        self.assertTrue(teleop.get_action()["right_posture_active"])
        self.assertAlmostEqual(teleop.get_action()["right_target_x"], held)

    def test_get_action_checks_age_if_worker_has_not_run(self):
        teleop, _ = self.make_teleop()
        teleop.arm_states["right_arm"].received_at = time.monotonic() - 1
        action = teleop.get_action()
        self.assertFalse(action["right_posture_active"])
        self.assertTrue(action["left_posture_active"])

    def test_gap_between_fresh_samples_rebases(self):
        teleop, client = self.make_teleop()
        teleop.arm_states["right_arm"].received_at = time.monotonic() - 1
        client.poses["WM0"] = pose("WM0", 2, (10, 0, 0))
        teleop._update_inputs_from_libsurvive()
        self.assertEqual(teleop.get_action()["right_target_x"], 0)

    def test_fir_settles_on_repeated_pose_and_episode_reset_clears_history(self):
        teleop, client = self.make_teleop(filter_enabled=True, filter_window_sizes=[2, 2])
        client.poses["WM0"] = pose("WM0", 2, (0.4, 0, 0), (0, 0, 0.4))
        for expected in (0.1, 0.3, 0.4):
            teleop._update_inputs_from_libsurvive()
            action = teleop.get_action()
            self.assertAlmostEqual(action["right_target_x"], expected)
            self.assertAlmostEqual(action["right_target_wz"], expected)
        teleop.reset_for_new_episode()
        teleop._update_inputs_from_libsurvive()
        self.assertEqual(teleop.get_action()["right_target_x"], 0)
        self.assertEqual(teleop.get_action()["right_target_wz"], 0)

    def test_default_filter_window_rate_and_independent_states(self):
        teleop, _ = self.make_teleop(filter_enabled=True, fps=60)
        self.assertEqual(teleop._resolve_filter_window_sizes(), [3, 3])
        self.assertIsNot(teleop.arm_states["left_arm"].delta_filter, teleop.arm_states["right_arm"].delta_filter)
        left, right = ViveArmState(), ViveArmState()
        left.raw_delta_xyz[0] = 1
        self.assertEqual(right.raw_delta_xyz[0], 0)

    def test_disconnected_actions_raise_and_reconnect_resets(self):
        teleop, _ = self.make_teleop()
        teleop.disconnect()
        with self.assertRaises(TrackerError):
            teleop.get_action()
        with mock.patch("threading.Thread.start"):
            teleop.connect()
        self.assertEqual(teleop.get_action()["right_target_x"], 0)


@unittest.skipUnless(shutil.which("stdbuf") and shutil.which("pgrep"), "Linux CLI utilities required")
class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "bin").mkdir()
        # Only isolate the machine-wide existing-reader check.
        guard = mock.patch(
            "subprocess.run", return_value=subprocess.CompletedProcess([], 1)
        )
        guard.start()
        self.addCleanup(guard.stop)

    def make_teleop(self, body, **overrides):
        executable = self.root / "bin" / "survive-cli"
        executable.write_text(f"#!{sys.executable}\n" + body)
        executable.chmod(0o755)
        values = dict(
            calibration_dir=self.root / "calibration", libsurvive_dir=str(self.root),
            startup_timeout=1.0, fps=100.0, filter_enabled=False,
        )
        values.update(overrides)
        teleop = ViveTracker(ViveConfig(**values))
        self.addCleanup(teleop.disconnect)
        return teleop

    def wait_until(self, predicate, timeout=2.0):
        deadline = time.monotonic() + timeout
        while not predicate():
            if time.monotonic() >= deadline:
                self.fail("Timed out waiting for worker state")
            time.sleep(0.005)

    def streaming_body(self, devices=("WM0", "WM1")):
        return (
            "import os, time\n"
            "print('diagnostic from fake libsurvive', flush=True)\n"
            "print('nan WM0 POSE 0 0 0 1 0 0 0', flush=True)\n"
            "n = 0\n"
            "while True:\n"
            f"    for token in {devices!r}:\n"
            "        line = f'{n} {token} POSE {n * 0.001} 0 0 1 0 0 0\\n'.encode()\n"
            "        os.write(1, line[:8])\n"
            "        time.sleep(.001)\n"
            "        os.write(1, line[8:])\n"
            "    n += 1\n"
            "    time.sleep(.005)\n"
        )

    def test_fragmented_stream_through_connect_get_action_disconnect_and_reconnect(self):
        teleop = self.make_teleop(self.streaming_body())
        for _ in range(2):
            teleop.connect()
            process = teleop.client._process
            import os
            self.assertEqual(os.getsid(process.pid), process.pid)
            self.assertNotEqual(os.getsid(process.pid), os.getsid(0))
            reader = teleop.client._thread
            updater = teleop._update_thread
            teleop.connect()
            self.assertIs(teleop.client._process, process)
            self.wait_until(lambda: teleop.get_action()["right_target_x"] > 0)
            self.assertTrue(teleop.get_action()["left_posture_active"])
            self.assertEqual(teleop.client.rejected_poses, 1)
            self.assertIn("diagnostic from fake libsurvive", teleop.client.diagnostics)
            teleop.disconnect()
            self.assertIsNotNone(process.poll())
            self.assertTrue(process.stdout.closed)
            self.assertFalse(reader.is_alive())
            self.assertFalse(updater.is_alive())
            self.assertFalse(teleop.is_connected)

    def test_single_arm_connects_with_only_selected_tracker_and_reconnects(self):
        for mode in ("wm0", "wm1"):
            with self.subTest(mode=mode):
                teleop = self.make_teleop(
                    self.streaming_body((mode.upper(),)), mode=mode,
                )
                for _ in range(2):
                    teleop.connect()
                    self.wait_until(lambda: teleop.get_action()["target_x"] > 0)
                    action = teleop.get_action()
                    self.assertTrue(action["posture_active"])
                    self.assertEqual(len(action), 7)
                    self.assertEqual(set(teleop.client.get_poses()), {mode.upper()})
                    self.assertEqual(set(teleop.arm_states), {"single_arm"})
                    teleop.disconnect()
                    self.assertIsNone(teleop.client._process)

    def test_single_arm_requires_its_selected_token(self):
        teleop = self.make_teleop(
            self.streaming_body(("WM0",)), mode="wm1", startup_timeout=0.1,
        )
        with self.assertRaisesRegex(StalePoseError, "WM1"):
            teleop.connect()
        self.assertIsNone(teleop.client._process)

    def test_missing_arm_times_out_and_cleans_up(self):
        teleop = self.make_teleop(
            "import time\n"
            "while True:\n"
            "    print(f'{time.monotonic()} WM0 POSE 0 0 0 1 0 0 0', flush=True)\n"
            "    time.sleep(.01)\n",
            startup_timeout=0.1,
        )
        with self.assertRaisesRegex(StalePoseError, "WM1"):
            teleop.connect()
        self.assertIsNone(teleop.client._process)
        self.assertFalse(teleop.is_connected)

    def test_native_failure_preserves_diagnostics_and_cleans_up(self):
        teleop = self.make_teleop("print('USB permission denied', flush=True)\nraise SystemExit(7)\n")
        with self.assertRaises(TrackerError):
            teleop.connect()
        self.assertIn("USB permission denied", teleop.client.diagnostics)
        self.assertIsNone(teleop.client._process)

    def test_existing_reader_is_not_started_again(self):
        teleop = self.make_teleop(self.streaming_body())
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)):
            with mock.patch("subprocess.Popen") as spawn:
                with self.assertRaisesRegex(TrackerError, "already using"):
                    teleop.connect()
                spawn.assert_not_called()

    def test_worker_failure_surfaces_and_allows_reconnect(self):
        teleop = self.make_teleop(self.streaming_body())
        teleop.connect()
        with self.assertLogs(f"{ViveTracker.__module__.rsplit('.', 1)[0]}.base", level="ERROR"):
            teleop.client._process.terminate()
            self.wait_until(lambda: not teleop._update_thread.is_alive())
        with self.assertRaisesRegex(TrackerError, "pose update failed"):
            teleop.get_action()
        self.assertIsNone(teleop.client._process)
        teleop.connect()
        self.assertTrue(teleop.is_connected)
        self.assertTrue(teleop.get_action()["right_posture_active"])


if __name__ == "__main__":
    unittest.main()
