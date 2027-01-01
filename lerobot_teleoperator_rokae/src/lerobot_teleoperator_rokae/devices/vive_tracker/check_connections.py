"""Print Vive tracking output and read-only Rokae gateway information.

Start the robot server in one terminal from the repository root:
    cd rokae_python_wrapper
    ./scripts/rokae_run.sh --config config/server/single.example.yaml

In another terminal, run this combined check from the devices directory:
    python vive_tracker/check_connections.py --mode wm0

The default endpoint matches single.example.yaml (IPC port 5556).
Use --robot-address to select a different running server. For two arms:
    python vive_tracker/check_connections.py --mode both --left-robot-address ipc:///tmp/rokae_server_5555 --right-robot-address ipc:///tmp/rokae_server_5556

The Rokae ZMQ server must already be running for each selected robot.
Output is JSON Lines. Exit codes are 0 for success, 1 for a failed check,
2 for invalid arguments, and 130 for Ctrl+C. Robot calls are limited to
get_robot_info and get_state. Gripper control is inactive.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack
import json
import math
from pathlib import Path
import sys
import tempfile
import time

# Support running this file directly from a source checkout.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

_STATE_QUANTITIES = ["joint_pos_real", "cart_pos_real"]
_DEFAULT_ROBOT_ADDRESS = "ipc:///tmp/rokae_server_5556"


def _positive_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("must be finite and positive")
    return number


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mode", type=str.lower, choices=("wm0", "wm1", "both"), default="both")
    parser.add_argument(
        "--robot-address",
        help=f"Running ZMQ server for single-arm mode (default {_DEFAULT_ROBOT_ADDRESS})",
    )
    parser.add_argument("--left-robot-address", help="Left robot ZMQ endpoint for dual-arm mode")
    parser.add_argument("--right-robot-address", help="Right robot ZMQ endpoint for dual-arm mode")
    parser.add_argument("--libsurvive-dir", help="libsurvive checkout, defaults to LIBSURVIVE_DIR or ~/libsurvive")
    parser.add_argument("--left-arm-token", default="WM1", help="Left arm tracker in both mode")
    parser.add_argument("--right-arm-token", default="WM0", help="Right arm tracker in both mode")
    parser.add_argument("--fps", type=_positive_float, default=30.0, help="Tracker update rate (default 30 Hz)")
    parser.add_argument("--print-fps", type=_positive_float, default=2.0, help="Output and robot polling rate (default 2 Hz)")
    parser.add_argument("--duration", type=_positive_float, default=10.0, help="Streaming time after startup (default 10 seconds)")
    parser.add_argument("--startup-timeout", type=_positive_float, default=30.0)
    parser.add_argument("--robot-timeout", type=_positive_float, default=1.0, help="Timeout per robot request in seconds")
    parser.add_argument("--max-pose-age", type=_positive_float, default=0.25)
    args = parser.parse_args(argv)
    if args.mode == "both":
        if args.robot_address or not args.left_robot_address or not args.right_robot_address:
            parser.error("both mode requires --left-robot-address and --right-robot-address")
        if args.left_robot_address == args.right_robot_address:
            parser.error("dual-arm mode requires distinct robot gateway endpoints")
        args.robot_addresses = {"left": args.left_robot_address, "right": args.right_robot_address}
    else:
        if args.left_robot_address or args.right_robot_address:
            parser.error("single-arm mode uses --robot-address")
        args.robot_addresses = {args.mode: args.robot_address or _DEFAULT_ROBOT_ADDRESS}
    if args.robot_timeout < 0.001:
        parser.error("--robot-timeout must be at least 0.001 seconds")
    return args


def _emit(event: str, **fields) -> None:
    print(json.dumps({"event": event, **fields}, ensure_ascii=False, allow_nan=False), flush=True)


def _read_robot_state(client) -> dict:
    state = client.get_state(list(_STATE_QUANTITIES))
    for quantity in _STATE_QUANTITIES:
        values = state[quantity]
        if not values or not all(math.isfinite(float(value)) for value in values):
            raise ValueError(f"Robot returned invalid {quantity}")
    if len(state["cart_pos_real"]) != 6:
        raise ValueError("Robot cart_pos_real must have six values")
    return state


def run(args: argparse.Namespace) -> int:
    from lerobot_teleoperator_rokae.devices.vive_tracker import ViveConfig, ViveTracker
    # This client sends MessagePack requests over ZMQ to the separately running
    # rokae_run.sh server. Device checks and output are owned by this module.
    from rokae_python_wrapper.rokae_zmq_client import RokaeZmqClient

    config = ViveConfig(
        mode=args.mode,
        left_arm_token=args.left_arm_token,
        right_arm_token=args.right_arm_token,
        libsurvive_dir=args.libsurvive_dir,
        fps=args.fps,
        startup_timeout=args.startup_timeout,
        max_pose_age=args.max_pose_age,
    )
    passed = True
    samples = 0
    _emit(
        "check_started", mode=args.mode, robot_addresses=args.robot_addresses,
        duration_seconds=args.duration, gripper_control=False, robot_access="read_only",
        units={"position": "meters", "joint_angles": "radians", "cart_orientation": "Euler xyz radians",
               "tracker_quaternion": "wxyz", "action_rotation": "rotation vector radians"},
    )
    with ExitStack() as stack:
        robots = {}
        for side, address in args.robot_addresses.items():
            try:
                client = RokaeZmqClient(address=address, timeout=args.robot_timeout)
                stack.callback(client.close)
                info = client.get_robot_info()
                _emit("robot_info", arm=side, address=address, info=info)
                state = _read_robot_state(client)
                _emit("robot_state", arm=side, state=state)
                robots[side] = client
            except Exception as exc:
                passed = False
                _emit("error", component=f"robot_{side}", address=address, message=str(exc))

        # Diagnostic sessions need no persistent teleoperator calibration file.
        calibration_dir = stack.enter_context(tempfile.TemporaryDirectory(prefix="vive_connection_check_"))
        config.calibration_dir = Path(calibration_dir)
        tracker = ViveTracker(config)
        stack.callback(tracker.disconnect)
        tracker_ready = False
        try:
            _emit("tracker_connecting", tokens={
                name: spec.pose_source for name, spec in tracker.input_specs.items()
            }, timeout_seconds=args.startup_timeout)
            tracker.connect()
            tracker_ready = True
            _emit("tracker_connected")
        except Exception as exc:
            passed = False
            _emit("error", component="tracker", message=str(exc), diagnostics=tracker.client.diagnostics)

        started = time.monotonic()
        while tracker_ready or robots:
            tick = time.monotonic()
            if samples and tick - started >= args.duration:
                break
            if tracker_ready:
                try:
                    poses = tracker.client.get_poses()
                    action = tracker.get_action()
                    selected = {}
                    missing = []
                    for arm, spec in tracker.input_specs.items():
                        pose = poses.get(spec.pose_source)
                        if pose is None:
                            missing.append(spec.pose_source)
                            continue
                        selected[arm] = {
                            "device": pose.device,
                            "timestamp": pose.timestamp,
                            "age_seconds": pose.age,
                            "position_m": pose.position,
                            "quaternion_wxyz": pose.quaternion_wxyz,
                        }
                    if missing:
                        passed = False
                    _emit(
                        "tracker_sample", elapsed_seconds=round(tick - started, 3),
                        poses=selected, missing_tokens=missing, action=action,
                    )
                except Exception as exc:
                    passed = False
                    tracker_ready = False
                    _emit("error", component="tracker", message=str(exc), diagnostics=tracker.client.diagnostics)
                    tracker.disconnect()
            for side, client in list(robots.items()):
                try:
                    _emit("robot_state", arm=side, state=_read_robot_state(client))
                except Exception as exc:
                    passed = False
                    _emit("error", component=f"robot_{side}", message=str(exc))
                    del robots[side]
            samples += 1
            remaining = min(
                1.0 / args.print_fps - (time.monotonic() - tick),
                args.duration - (time.monotonic() - started),
            )
            if remaining > 0 and (tracker_ready or robots):
                time.sleep(remaining)
    _emit("check_finished", passed=passed, samples=samples)
    return 0 if passed else 1


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        return run(args)
    except KeyboardInterrupt:
        _emit("check_interrupted")
        return 130
    except Exception as exc:
        _emit("error", component="connection_check", message=str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
