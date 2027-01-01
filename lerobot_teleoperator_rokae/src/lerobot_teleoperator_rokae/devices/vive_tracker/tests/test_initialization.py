"""Offline homing, feedback gating, tracker stability and cancellation checks."""
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest import mock

import draccus
import numpy as np
from scipy.spatial.transform import Rotation as R
from lerobot.scripts import lerobot_record
from lerobot_teleoperator_rokae.teleop_common import ArmConfig, pipeline_base
from rokae_python_wrapper.rokae_kinematics.transform_utils import transform_to_pose, pose_to_transform
from lerobot_robot_rokae.record import rokae_record_plugin as plugin

from ..config_vive_tracker import ViveConfig, ViveInitializationConfig
from ..initialization import initialize_vive, home_pose_si, pose_error, step_towards
from ..pipeline import build_vive_arm_pipeline
from ..libsurvive_client import TrackerPose
from ..vive_tracker import ViveTracker
from .test_pipeline import observation, run_steps, action


class Clock:
    def __init__(self): self.now = 100.0
    def monotonic(self): return self.now
    def sleep(self, seconds): self.now += max(seconds, 0.001)


class HomingTests(unittest.TestCase):
    def setup_system(self, dual=False, moving=False, missing=False, frozen=False, stalled=False, fail_ik=False, tool=None):
        stack = ExitStack(); self.addCleanup(stack.close)
        self.clock = Clock()
        stack.enter_context(mock.patch('time.monotonic', self.clock.monotonic))
        stack.enter_context(mock.patch('time.sleep', self.clock.sleep))
        keys = ['left_arm', 'right_arm'] if dual else ['single_arm']
        prefixes = ['left_', 'right_'] if dual else ['']
        poses = {k: [302, 100, 500, 0, 0, 0.5] for k in keys}
        settings = ViveInitializationConfig(home_poses=poses, settle_seconds=.06, home_timeout=2,
            tracker_stable_seconds=.1, tracker_timeout=.4)
        cfg = ViveConfig(mode='both' if dual else 'wm0', initialization=settings, filter_enabled=False)
        directory = stack.enter_context(tempfile.TemporaryDirectory())
        cfg.calibration_dir = Path(directory)
        self.robot_poses = {p: np.array([.3, .1, .5, 0, 0, 0.]) for p in prefixes}
        self.pending = {}; self.commands = []; self.targets = []
        self.tool = np.zeros(6) if tool is None else np.array(tool)
        def factory(joint_num, **kwargs):
            prefix = prefixes[len(self.solvers)]
            def solve(target, joints, period, **options):
                self.targets.append((prefix, target.copy()))
                self.pending[prefix] = transform_to_pose(target @ pose_to_transform(self.tool))
                return joints.tolist(), not fail_ik
            solver = SimpleNamespace(solve=solve, request_reset=lambda: None)
            self.solvers.append(solver)
            return solver
        self.solvers=[]
        with mock.patch.object(pipeline_base, 'create_cartesian_ik_solver', side_effect=factory):
            pipeline = build_vive_arm_pipeline(arms=[ArmConfig(key_prefix=p, robot_type='fake', tool_end_pos=self.tool) for p in prefixes],control_period=.02)
        def get_observation():
            obs={}
            for p, pose in self.robot_poses.items(): obs.update(observation(p, cart=pose))
            return obs
        def send(command):
            self.commands.append(command.copy())
            if not stalled: self.robot_poses.update({p:v.copy() for p,v in self.pending.items()})
        robot = SimpleNamespace(get_observation=get_observation, send_action=send, callback_mode='joint_pos')
        if dual: robot.left_arm=robot.right_arm=SimpleNamespace(callback_mode='joint_pos')
        self.poses_calls=0
        def get_poses():
            self.poses_calls+=1
            if missing: return {}
            now = 100 if frozen else self.clock.now
            x = self.poses_calls*.01 if moving else .4
            return {t: TrackerPose(t, now, now, (x, .2, .3), (1,0,0,0)) for t in ('WM0','WM1')}
        client=SimpleNamespace(is_connected=True, get_poses=get_poses)
        tracker=ViveTracker(cfg, client=client);tracker._is_connected=True
        self.robot,self.tracker,self.pipeline=robot,tracker,pipeline
        return robot,tracker,pipeline

    def test_public_example_disables_homing_and_conversion_uses_si(self):
        from pathlib import Path
        from unittest import mock
        import draccus
        from lerobot.scripts.lerobot_record import RecordConfig
        with mock.patch("sys.argv", ["record"]):
            cfg = draccus.parse(RecordConfig, args=[f"--config_path={Path(__file__).resolve().parents[6] / 'config/record/single_vive_example.yaml'}"])
        self.assertFalse(cfg.teleop.initialization.enabled)
        self.assertEqual(cfg.teleop.initialization.home_poses['single_arm'], [0] * 6)
        pose = home_pose_si([300, -100, 500, 90, 0, -45])
        np.testing.assert_allclose(pose[:3], [.3, -.1, .5], atol=1e-12)
        np.testing.assert_allclose(pose[3:], [np.pi / 2, 0, -np.pi / 4], atol=1e-12)
        with self.assertRaises(ValueError): ViveConfig(mode="both", initialization=cfg.teleop.initialization)
        with self.assertRaises(ValueError): ViveInitializationConfig(home_timeout=-1)

    def test_user_home_reaches_solver_in_si_with_tool_offset(self):
        robot, tracker, pipeline = self.setup_system(tool=[.01, -.02, .03, .1, -.2, .3])
        supplied = [533.254849784473, -100.801755124334, 495.382799703325, 73.904284102627, 72.535342064532, 73.621692930504]
        tracker.cfg.initialization.home_poses['single_arm'] = supplied.copy()
        expected = np.array([0.5332548497844731, -0.10080175512433401, 0.49538279970332527, 1.2898730889201484, 1.265980543086429, 1.2849409425295246])
        self.robot_poses[''] = expected.copy()
        with self.assertLogs('lerobot_teleoperator_rokae.devices.vive_tracker.initialization', level='INFO') as logs:
            self.assertTrue(initialize_vive(robot, tracker, pipeline))
        expected_flange = pose_to_transform(expected) @ np.linalg.inv(pose_to_transform(self.tool))
        self.assertTrue(self.targets)
        for _, target in self.targets:
            np.testing.assert_allclose(target, expected_flange, atol=1e-12)
        self.assertEqual(tracker.cfg.initialization.home_poses['single_arm'], supplied)
        prompt = next(line for line in logs.output if 'ROBOT HOME REACHED' in line)
        self.assertIn('\033[92m', prompt)
        self.assertIn('\033[0m', prompt)
        self.assertIn('Hold all selected trackers STILL', prompt)
        self.assertIn(str(tracker.cfg.initialization.home_poses), prompt)

    def test_invalid_home_units_input_rejected(self):
        for values in ([1, 2, 3], [0, 0, 0, 0, float('nan'), 0], [[0] * 6]):
            with self.assertRaises(ValueError):
                home_pose_si(values)

    def test_single_and_dual_home_capture_zero_and_follow(self):
        for dual in (False,True):
            with self.subTest(dual=dual):
                robot,tracker,pipeline=self.setup_system(dual=dual)
                self.assertTrue(initialize_vive(robot,tracker,pipeline))
                self.assertTrue(self.targets)
                self.assertTrue(all('joint_pos' in k for cmd in self.commands for k in cmd))
                for name in tracker.input_specs:
                    np.testing.assert_allclose(tracker.arm_states[name].current_delta_xyz,0)
                    self.assertTrue(tracker.arm_states[name].enabled)
                command=tracker.get_action()
                for k,v in command.items():
                    if 'target_' in k: self.assertEqual(v,0)
                out=run_steps(pipeline,command,robot.get_observation())
                self.assertFalse(any('gripper' in k for k in out))
                for cfg,rt in zip(pipeline.arms,pipeline.runtimes):
                    self.assertIsNotNone(rt.session_start_pos_flan_in_base)
                tracker.client.get_poses=lambda: {t:TrackerPose(t,self.clock.now+1,self.clock.now,(.401,.2,.3),(1,0,0,0)) for t in ('WM0','WM1')}
                tracker._update_inputs_from_libsurvive()
                self.assertTrue(any(v>0 for k,v in tracker.get_action().items() if k.endswith('target_x')))

    def test_tool_offset_and_velocity_bound(self):
        robot,tracker,pipeline=self.setup_system(tool=[.05,0,0,0,0,0])
        self.assertTrue(initialize_vive(robot,tracker,pipeline))
        for cfg, goal in zip(pipeline.arms,tracker.cfg.initialization.home_poses.values()):
            self.assertLess(pose_error(self.robot_poses[cfg.key_prefix],home_pose_si(goal))[0],.002)
        prev=transform_to_pose(pose_to_transform(np.array([.3,.1,.5,0,0,0]))@np.linalg.inv(pose_to_transform(self.tool)))
        for _, target in self.targets:
            pose=transform_to_pose(target)
            linear,angular=pose_error(prev,pose)
            self.assertLessEqual(linear,.02*.02+1e-9)
            self.assertLessEqual(angular,.08*.02+1e-9)
            prev=pose

    def test_missing_moving_or_frozen_tracker_never_arms(self):
        for kwargs in ({'missing':True},{'moving':True},{'frozen':True}):
            with self.subTest(kwargs=kwargs):
                robot,tracker,pipeline=self.setup_system(**kwargs)
                with self.assertRaisesRegex(TimeoutError,'tracker'): initialize_vive(robot,tracker,pipeline)
                self.assertTrue(all(not state.enabled for state in tracker.arm_states.values()))

    def test_failed_ik_sends_no_command(self):
        robot,tracker,pipeline=self.setup_system(fail_ik=True)
        with self.assertRaisesRegex(RuntimeError,'IK failed'): initialize_vive(robot,tracker,pipeline)
        self.assertEqual(self.commands,[])

    def test_unreached_home_times_out_without_tracker_capture(self):
        robot,tracker,pipeline=self.setup_system(stalled=True)
        tracker.cfg.initialization.home_poses['single_arm'][0]=400
        with self.assertRaisesRegex(TimeoutError,'home_timeout'): initialize_vive(robot,tracker,pipeline)
        self.assertEqual(self.poses_calls,0)

    def test_escape_before_or_during_motion_and_capture(self):
        for stop_stage in ('before','motion','capture'):
            robot,tracker,pipeline=self.setup_system()
            events={'stop_recording':stop_stage=='before'}
            send=robot.send_action
            def stop(command):
                send(command)
                if stop_stage=='motion' or (stop_stage=='capture' and self.poses_calls):events['stop_recording']=True
            robot.send_action=stop
            self.assertFalse(initialize_vive(robot,tracker,pipeline,events))
            self.assertTrue(all(not s.enabled for s in tracker.arm_states.values()))

    def test_disabled_initialization_skips_all_robot_motion(self):
        robot, tracker, pipeline = self.setup_system()
        tracker.cfg.initialization.enabled = False
        robot.reset_position = mock.Mock(side_effect=AssertionError('unexpected reset'))
        robot.send_action = mock.Mock(side_effect=AssertionError('unexpected motion'))
        tracker.arm_states['single_arm'].current_delta_xyz[:] = 1
        self.assertTrue(plugin.reset_robot_and_grippers(
            robot, tracker, SimpleNamespace(steps=pipeline.steps), events={}))
        robot.reset_position.assert_not_called()
        robot.send_action.assert_not_called()
        np.testing.assert_allclose(tracker.arm_states['single_arm'].current_delta_xyz, 0)
        self.assertIsNone(pipeline.runtimes[0].session_start_pos_flan_in_base)

    def test_hook_uses_configured_home_not_server_reset(self):
        robot,tracker,pipeline=self.setup_system()
        robot.reset_position=mock.Mock(side_effect=AssertionError('unexpected reset'))
        self.assertTrue(plugin.reset_robot_and_grippers(robot,tracker,SimpleNamespace(steps=pipeline.steps),events={}))
        robot.reset_position.assert_not_called()

    def test_step_rotation_shortest_path(self):
        current=np.array([0,0,0,0,0,np.deg2rad(179)])
        target=np.array([1,0,0,0,0,np.deg2rad(-179)])
        step=step_towards(current,target,.01,.001)
        linear,angular=pose_error(current,step)
        self.assertLessEqual(linear,.01+1e-12)
        self.assertLessEqual(angular,.001+1e-12)

if __name__=='__main__': unittest.main()
