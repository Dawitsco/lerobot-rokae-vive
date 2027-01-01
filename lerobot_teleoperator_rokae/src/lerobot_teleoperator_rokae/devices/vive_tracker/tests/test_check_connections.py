"""Exercise the connection diagnostic through real IPC and simulated pose output."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

import msgpack
import zmq

from .. import check_connections
from ..vive_tracker import ViveTracker


class FakeGateway:
    def __init__(self, address, label="test_robot", fail_state=False):
        self.address = address
        self.label = label
        self.fail_state = fail_state
        self.requests = []
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.error = None
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        if not self.ready.wait(2):
            raise RuntimeError("Fake gateway startup timed out")
        if self.error is not None:
            raise self.error

    def _run(self):
        context = zmq.Context()
        socket = context.socket(zmq.REP)
        socket.setsockopt(zmq.LINGER, 0)
        try:
            socket.bind(self.address)
            self.ready.set()
            while not self.stop.is_set():
                if not socket.poll(20):
                    continue
                request = msgpack.unpackb(socket.recv(), raw=False)
                self.requests.append(request)
                method = request["method"]
                if method == "get_robot_info":
                    response = {"success": True, "result": {
                        "type": self.label, "joint_num": 7,
                        "version": "test", "robot_ip": "192.0.2.1",
                    }}
                elif method == "get_state" and not self.fail_state:
                    values = {
                        "joint_pos_real": [0.1] * 7,
                        "cart_pos_real": [0.3, 0.1, 0.5, 0.0, 0.0, 0.0],
                    }
                    response = {"success": True, "result": {
                        key: values[key] for key in request["params"]["quantities"]
                    }}
                else:
                    response = {"success": False, "error": "Request rejected by test gateway"}
                socket.send(msgpack.packb(response, use_bin_type=True))
        except Exception as exc:
            self.error = exc
            self.ready.set()
        finally:
            socket.close()
            context.term()

    def close(self):
        self.stop.set()
        self.thread.join(timeout=2)
        if self.thread.is_alive():
            raise RuntimeError("Fake gateway did not stop")


@unittest.skipUnless(shutil.which("stdbuf") and shutil.which("pgrep"), "Linux utilities required")
class ConnectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "bin").mkdir()
        self.trackers = []
        self.robot_clients = []
        self.processes = []

        from rokae_python_wrapper.rokae_zmq_client import RokaeZmqClient
        original_connect = ViveTracker.connect

        def remember_tracker(*args, **kwargs):
            tracker = ViveTracker(*args, **kwargs)
            self.trackers.append(tracker)
            return tracker

        def remember_robot(*args, **kwargs):
            client = RokaeZmqClient(*args, **kwargs)
            self.robot_clients.append(client)
            return client

        def remember_process(tracker, *args, **kwargs):
            original_connect(tracker, *args, **kwargs)
            self.processes.append(tracker.client._process)

        for patch in (
            mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 1)),
            mock.patch("lerobot_teleoperator_rokae.devices.vive_tracker.ViveTracker", side_effect=remember_tracker),
            mock.patch("rokae_python_wrapper.rokae_zmq_client.RokaeZmqClient", side_effect=remember_robot),
            mock.patch.object(ViveTracker, "connect", remember_process),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def gateway(self, label="robot", fail_state=False):
        gateway = FakeGateway(f"ipc://{self.root}/{label}.sock", label, fail_state)
        self.addCleanup(gateway.close)
        return gateway

    def stream(self, devices=("WM0",), body=None):
        if body is None:
            body = (
                "import time\n"
                "n = 0\n"
                "while True:\n"
                f"    for token in {devices!r}:\n"
                "        print(f'{n} {token} POSE {n * .001} 0 0 1 0 0 0', flush=True)\n"
                "    n += 1\n"
                "    time.sleep(.005)\n"
            )
        executable = self.root / "bin" / "survive-cli"
        executable.write_text(f"#!{sys.executable}\n{body}")
        executable.chmod(0o755)

    def invoke(self, *args, duration="0.08"):
        output = io.StringIO()
        with redirect_stdout(output):
            result = check_connections.main([
                "--libsurvive-dir", str(self.root),
                "--duration", duration, "--print-fps", "50",
                "--startup-timeout", "0.2", "--robot-timeout", "0.1",
                *args,
            ])
        return result, [json.loads(line) for line in output.getvalue().splitlines()]

    def assert_closed(self):
        for tracker in self.trackers:
            self.assertFalse(tracker.is_connected)
            self.assertIsNone(tracker.client._process)
            self.assertIsNone(tracker._update_thread)
            self.assertFalse(tracker.calibration_dir.exists())
        for process in self.processes:
            self.assertIsNotNone(process.poll())
            self.assertTrue(process.stdout.closed)
        for client in self.robot_clients:
            self.assertTrue(client.socket.closed)
            self.assertTrue(client.context.closed)

    def assert_read_only(self, gateway):
        self.assertTrue(gateway.requests)
        self.assertEqual({request["method"] for request in gateway.requests}, {"get_robot_info", "get_state"})
        for request in gateway.requests:
            if request["method"] == "get_state":
                self.assertEqual(request["params"]["quantities"], ["joint_pos_real", "cart_pos_real"])

    def test_single_arm_prints_tracker_robot_and_action(self):
        gateway = self.gateway()
        self.stream()
        code, records = self.invoke("--mode", "wm0", "--robot-address", gateway.address)
        self.assertEqual(code, 0)
        info = next(record for record in records if record["event"] == "robot_info")
        self.assertEqual(info["info"]["joint_num"], 7)
        sample = next(record for record in records if record["event"] == "tracker_sample")
        self.assertEqual(sample["poses"]["single_arm"]["device"], "WM0")
        self.assertEqual(sample["poses"]["single_arm"]["quaternion_wxyz"], [1, 0, 0, 0])
        self.assertIn("target_x", sample["action"])
        self.assertFalse(any("gripper" in key for key in sample["action"]))
        self.assertTrue(records[-1]["passed"])
        self.assert_read_only(gateway)
        self.assert_closed()

    def test_dual_arm_reads_both_gateways(self):
        left, right = self.gateway("left"), self.gateway("right")
        self.stream(("WM0", "WM1"))
        code, records = self.invoke(
            "--mode", "both", "--left-robot-address", left.address, "--right-robot-address", right.address
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            {record["arm"] for record in records if record["event"] == "robot_info"}, {"left", "right"}
        )
        sample = next(record for record in records if record["event"] == "tracker_sample")
        self.assertEqual(set(sample["poses"]), {"left_arm", "right_arm"})
        self.assertIn("left_target_x", sample["action"])
        self.assertIn("right_target_x", sample["action"])
        self.assert_read_only(left)
        self.assert_read_only(right)
        self.assert_closed()

    def test_robot_timeout_still_checks_tracker(self):
        self.stream()
        code, records = self.invoke(
            "--mode", "wm0", "--robot-address", f"ipc://{self.root}/absent.sock",
        )
        self.assertEqual(code, 1)
        self.assertTrue(any(record["event"] == "tracker_sample" for record in records))
        self.assertTrue(any(record.get("component") == "robot_wm0" for record in records))
        self.assertFalse(records[-1]["passed"])
        self.assert_closed()

    def test_tracker_failure_still_prints_robot_feedback(self):
        gateway = self.gateway()
        self.stream(body="print('USB connection failed', flush=True)\nraise SystemExit(7)\n")
        code, records = self.invoke("--mode", "wm0", "--robot-address", gateway.address)
        self.assertEqual(code, 1)
        self.assertTrue(any(record["event"] == "robot_state" for record in records))
        error = next(record for record in records if record.get("component") == "tracker")
        self.assertIn("USB connection failed", error["diagnostics"])
        self.assert_read_only(gateway)
        self.assert_closed()

    def test_missing_selected_tracker_reports_failure(self):
        gateway = self.gateway()
        self.stream(("WM0",))
        code, records = self.invoke("--mode", "wm1", "--robot-address", gateway.address)
        self.assertEqual(code, 1)
        error = next(record for record in records if record.get("component") == "tracker")
        self.assertIn("WM1", error["message"])
        self.assert_closed()

    def test_stale_pose_marks_check_failed(self):
        gateway = self.gateway()
        self.stream(body=(
            "import time\n"
            "print('1 WM0 POSE 0 0 0 1 0 0 0', flush=True)\n"
            "time.sleep(10)\n"
        ))
        code, records = self.invoke(
            "--mode", "wm0", "--robot-address", gateway.address,
            "--max-pose-age", "0.05", duration="0.12",
        )
        self.assertEqual(code, 1)
        self.assertTrue(any(record.get("missing_tokens") == ["WM0"] for record in records))
        self.assert_closed()

    def test_robot_state_error_preserves_info_and_checks_tracker(self):
        gateway = self.gateway(fail_state=True)
        self.stream()
        code, records = self.invoke("--mode", "wm0", "--robot-address", gateway.address)
        self.assertEqual(code, 1)
        self.assertTrue(any(record["event"] == "robot_info" for record in records))
        self.assertTrue(any(record["event"] == "tracker_sample" for record in records))
        self.assert_closed()

    def test_interrupt_cleans_up_all_connections(self):
        gateway = self.gateway()
        self.stream()
        original_emit = check_connections._emit

        def interrupt_on_sample(event, **fields):
            original_emit(event, **fields)
            if event == "tracker_sample":
                raise KeyboardInterrupt

        with mock.patch.object(check_connections, "_emit", side_effect=interrupt_on_sample):
            code, records = self.invoke("--mode", "wm0", "--robot-address", gateway.address)
        self.assertEqual(code, 130)
        self.assertEqual(records[-1]["event"], "check_interrupted")
        self.assert_closed()


class ArgumentTests(unittest.TestCase):
    def test_default_endpoint_matches_single_server_example(self):
        for side in ("wm0", "wm1"):
            with self.subTest(side=side):
                args = check_connections.parse_args(["--mode", side])
                self.assertEqual(args.robot_addresses, {side: "ipc:///tmp/rokae_server_5556"})

    def test_explicit_zmq_endpoint_overrides_default(self):
        args = check_connections.parse_args([
            "--mode", "wm0", "--robot-address", "tcp://192.0.2.10:5556",
        ])
        self.assertEqual(args.robot_addresses, {"wm0": "tcp://192.0.2.10:5556"})

    def test_bad_values_and_ambiguous_endpoints_are_rejected(self):
        examples = [
            ["--mode", "both"],
            ["--mode", "both", "--left-robot-address", "tcp://host:5555", "--right-robot-address", "tcp://host:5555"],
            ["--mode", "wm0", "--left-robot-address", "tcp://host:5555"],
        ]
        for option in ("--fps", "--print-fps", "--duration", "--startup-timeout", "--robot-timeout", "--max-pose-age"):
            examples.extend(["--mode", "wm0", option, value] for value in ("0", "-1", "nan", "inf"))
        examples.append(["--mode", "wm0", "--robot-timeout", "0.0001"])
        for args in examples:
            with self.subTest(args=args), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                check_connections.parse_args(args)
            self.assertEqual(error.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
