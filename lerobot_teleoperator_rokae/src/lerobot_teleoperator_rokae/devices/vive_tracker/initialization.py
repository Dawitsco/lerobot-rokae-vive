"""Pre-episode Cartesian homing through SolveArmProcessor, then tracker capture."""
from __future__ import annotations

import logging
import time

import numpy as np
from scipy.spatial.transform import Rotation as R
from lerobot.processor.core import TransitionKey
from lerobot_teleoperator_rokae.teleop_common import SolveArmProcessor, ensure_cart_pos_flan_in_base
from rokae_python_wrapper.rokae_kinematics.action_fields import write_action_cart_pos
from rokae_python_wrapper.rokae_kinematics.cartesian_frames import (
    compute_tool_chain, flan_pose_from_end_observation,
)

logger = logging.getLogger(__name__)


def home_pose_si(values):
    """Convert config mm/degrees once to the wrapper's meters/xyz Euler radians.

    Robot feedback and tool transforms are already SI; do not convert those.
    """
    pose = np.asarray(values, dtype=float).copy()
    if pose.shape != (6,) or not np.all(np.isfinite(pose)):
        raise ValueError("Home pose requires six finite values: xyz mm, rx/ry/rz degrees")
    pose[:3] /= 1000.0
    pose[3:] = np.deg2rad(pose[3:])
    return pose


def pose_error(current, target):
    return (float(np.linalg.norm(target[:3] - current[:3])),
            float((R.from_euler("xyz", target[3:]) * R.from_euler("xyz", current[3:]).inv()).magnitude()))


def step_towards(current, target, linear_step, angular_step):
    delta = target[:3] - current[:3]
    rotation = R.from_euler("xyz", target[3:]) * R.from_euler("xyz", current[3:]).inv()
    vector = rotation.as_rotvec()
    fraction = min(1.0, linear_step / max(np.linalg.norm(delta), 1e-15),
                   angular_step / max(np.linalg.norm(vector), 1e-15))
    return np.r_[current[:3] + fraction * delta,
                 (R.from_rotvec(fraction * vector) * R.from_euler("xyz", current[3:])).as_euler("xyz")]


def read_pose(obs, prefix):
    pose = np.array([obs[f"{prefix}cart_pos{i}"] for i in range(6)], dtype=float)
    if not np.all(np.isfinite(pose)):
        raise ValueError("Nonfinite robot pose during initialization")
    return pose


def initialize_vive(robot, teleop, pipeline, events=None):
    """Return False on Escape; errors abort recording and leave trackers clutched.

    All robot observations here are raw tool/end-in-base feedback. Homing sends
    joint fields only, directly from the shared SolveArmProcessor. No frames or
    gripper commands are emitted. Runs before every episode when configured.
    """
    settings = teleop.cfg.initialization
    events = events if events is not None else {}
    devices = [robot.left_arm, robot.right_arm] if pipeline.is_bimanual else [robot]
    if any(str(getattr(d.callback_mode, "value", d.callback_mode)) != "joint_pos" for d in devices):
        raise ValueError("Vive initialization requires joint_position control for every arm")
    goals = []
    arm_names = []
    for cfg in pipeline.arms:
        key = cfg.key_prefix.rstrip("_") + "_arm" if cfg.key_prefix else "single_arm"
        goals.append(home_pose_si(settings.home_poses[key]))
        arm_names.append(key)
    teleop.set_active(False)
    pipeline.reset_all()
    dt = pipeline.control_period
    solver = SolveArmProcessor(pipeline)
    deadline = time.monotonic() + settings.home_timeout
    settled_since = None
    previous = None
    hold = None
    logger.info("Vive initialization: moving to tool/base home (mm, xyz Euler degrees): %s", settings.home_poses)
    logger.info("Home targets after unit conversion (tool in robot BASE; meters, xyz Euler radians): %s",
                {key: pose.tolist() for key, pose in zip(arm_names, goals)})
    while True:
        tick = time.monotonic()
        if events.get("stop_recording"):
            return False
        if tick >= deadline:
            raise TimeoutError("Robot did not reach and settle at Vive home before home_timeout")
        obs = robot.get_observation()
        current = [read_pose(obs, cfg.key_prefix) for cfg in pipeline.arms]
        if previous is None:
            for name, cfg, position, goal in zip(arm_names, pipeline.arms, current, goals):
                logger.info(
                    "%s initial tool/base feedback (m, rad): %s; home minus current XYZ (m): %s; "
                    "tool-in-flange offset (m, rad): %s",
                    name, position.tolist(), (goal[:3] - position[:3]).tolist(),
                    np.asarray(cfg.tool_end_pos).tolist(),
                )
        at_home = all(pose_error(p, g)[0] <= settings.position_tolerance and
                      pose_error(p, g)[1] <= settings.orientation_tolerance for p, g in zip(current, goals))
        stationary = previous is not None and all(
            pose_error(p, old)[0] <= settings.position_tolerance / 4 and
            pose_error(p, old)[1] <= settings.orientation_tolerance / 4 for p, old in zip(current, previous))
        settled_since = (settled_since if settled_since is not None else tick) if at_home and stationary else None
        previous = current
        if settled_since is not None and tick - settled_since >= settings.settle_seconds:
            hold = {f"{cfg.key_prefix}joint_pos{i}": float(obs[f"{cfg.key_prefix}joint_pos{i}"])
                    for cfg in pipeline.arms for i in range(cfg.joint_num)}
            break
        action = {}
        for cfg, rt, position, goal in zip(pipeline.arms, pipeline.runtimes, current, goals):
            _, inverse_tool, _, _ = compute_tool_chain(cfg.tool_end_pos, cfg.tool_ref_pos, cfg.base_frame_in_world)
            start = flan_pose_from_end_observation(position, inverse_tool)
            target = flan_pose_from_end_observation(goal, inverse_tool)
            # Bound rotation-induced tool translation as well as flange motion.
            angular_speed = min(settings.rotation_speed, cfg.rot_max_vel)
            linear_speed = min(settings.translation_speed, cfg.trans_max_vel)
            lever = np.linalg.norm(cfg.tool_end_pos[:3])
            fraction = linear_speed / max(linear_speed + angular_speed * lever, 1e-15)
            target = step_towards(start, target, linear_speed * fraction * dt, angular_speed * fraction * dt)
            rt.cart_pos_flan_in_base = start.copy()
            write_action_cart_pos(action, cfg.key_prefix, target)
            action[f"{cfg.key_prefix}posture_active"] = False
        result = solver({TransitionKey.ACTION: action, TransitionKey.OBSERVATION: obs})[TransitionKey.ACTION]
        if not all(rt.last_ik_success for rt in pipeline.runtimes):
            raise RuntimeError("IK failed during Vive homing; recording aborted")
        command = {f"{cfg.key_prefix}joint_pos{i}": result[f"{cfg.key_prefix}joint_pos{i}"]
                   for cfg in pipeline.arms for i in range(cfg.joint_num)}
        if not all(np.isfinite(v) for v in command.values()):
            raise ValueError("Nonfinite IK joint command during Vive homing")
        if events.get("stop_recording"):
            return False
        robot.send_action(command)
        time.sleep(max(0, dt - (time.monotonic() - tick)))

    logger.info(
        "\033[92mROBOT HOME REACHED. Hold all selected trackers STILL for %.1f seconds "
        "to match the tracker reference with the robot home position %s (mm, degrees). "
        "Recording starts automatically after synchronization. Escape cancels.\033[0m",
        settings.tracker_stable_seconds, settings.home_poses,
    )
    deadline = time.monotonic() + settings.tracker_timeout
    anchors = None
    stable_since = None
    tokens = [spec.pose_source for spec in teleop.input_specs.values()]
    while time.monotonic() < deadline:
        tick = time.monotonic()
        if events.get("stop_recording"):
            return False
        obs = robot.get_observation()
        if any(pose_error(read_pose(obs, cfg.key_prefix), goal)[0] > settings.position_tolerance or
               pose_error(read_pose(obs, cfg.key_prefix), goal)[1] > settings.orientation_tolerance
               for cfg, goal in zip(pipeline.arms, goals)):
            raise RuntimeError("Robot moved away from home while capturing tracker reference")
        robot.send_action(hold)
        teleop._check_connected()
        poses = teleop.client.get_poses()
        if not all(token in poses and poses[token].age <= teleop.cfg.max_pose_age for token in tokens):
            anchors = None
            stable_since = None
        else:
            def tracker_pose(p):
                return np.r_[p.position, R.from_quat(np.roll(p.quaternion_wxyz, -1)).as_euler("xyz")]
            moved = anchors is None or any(
                pose_error(tracker_pose(poses[t]), tracker_pose(anchors[t]))[0] > settings.tracker_position_tolerance or
                pose_error(tracker_pose(poses[t]), tracker_pose(anchors[t]))[1] > settings.tracker_orientation_tolerance
                for t in tokens)
            if moved:
                anchors = {t: poses[t] for t in tokens}
                stable_since = tick
            # Require advancing samples over the whole window, not cached data.
            if tick - stable_since >= settings.tracker_stable_seconds and all(
                poses[t].received_at - anchors[t].received_at >= settings.tracker_stable_seconds for t in tokens):
                if events.get("stop_recording"):
                    return False
                pipeline.reset_all()
                for cfg, rt in zip(pipeline.arms, pipeline.runtimes):
                    ensure_cart_pos_flan_in_base(cfg, rt, obs)
                    rt.session_start_pos_flan_in_base = rt.cart_pos_flan_in_base[:3].copy()
                    rt.session_start_ori_flan_in_base = np.roll(R.from_euler("xyz", rt.cart_pos_flan_in_base[3:]).as_quat(), 1)
                teleop.capture_reference(poses)
                events["exit_early"] = False
                events["rerecord_episode"] = False
                logger.info("Vive references synchronized. Starting recording; gripper disabled.")
                return True
        time.sleep(max(0, dt - (time.monotonic() - tick)))
    raise TimeoutError("No stable, fresh tracker reference before tracker_timeout")
