"""Preview/record-loop checks with fake GUI and observations, never hardware."""
from types import SimpleNamespace
from unittest import TestCase, mock
import os

import numpy as np

from lerobot_camera_orbbec import preview


class PreviewTests(TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {"DISPLAY": ":test"})
        env.start()
        self.addCleanup(env.stop)
        cv = mock.patch.object(preview, "cv2")
        self.cv = cv.start()
        self.addCleanup(cv.stop)
        self.cv.error = RuntimeError
        self.cv.getBuildInformation.return_value = "  GUI: QT5\n"
        self.cv.COLOR_RGB2BGR = 4
        self.cv.cvtColor.side_effect = lambda image, _: image[..., ::-1].copy()
        self.cv.waitKey.return_value = -1
        self.cv.getWindowProperty.return_value = 1
        self.cameras = {
            name: SimpleNamespace(config=SimpleNamespace(color_mode=mode), async_read=mock.Mock())
            for name, mode in (("wrist_1", "rgb"), ("wrist_2", "rgb"), ("external", "bgr"))
        }
        self.images = {name: np.array([[[1, 2, 3]]], dtype=np.uint8) for name in self.cameras}
        self.events = {"stop_recording": False, "exit_early": False}
        self.display = preview.CameraPreview(self.cameras)
        self.addCleanup(self.display.close)

    def test_three_windows_reuse_frames_without_camera_reads_or_mutation(self):
        self.assertFalse(self.display.update(self.images, self.events))
        self.assertEqual(self.cv.namedWindow.call_count, 3)
        calls = self.cv.imshow.call_args_list
        self.assertEqual([call.args[0] for call in calls], [f"LeRobot camera: {n}" for n in self.cameras])
        np.testing.assert_array_equal(calls[0].args[1], [[[3, 2, 1]]])
        self.assertIs(calls[2].args[1], self.images["external"])
        for name, camera in self.cameras.items():
            camera.async_read.assert_not_called()
            np.testing.assert_array_equal(self.images[name], [[[1, 2, 3]]])
        self.display.update(self.images, self.events)
        self.assertEqual(self.cv.namedWindow.call_count, 3)
        self.display.close()
        self.assertEqual(self.cv.destroyWindow.call_count, 3)
        self.cv.destroyAllWindows.assert_not_called()
        self.display.close()
        self.assertEqual(self.cv.destroyWindow.call_count, 3)

    def test_escape_and_q_stop_session(self):
        for key in (27, ord('q'), ord('Q')):
            with self.subTest(key=key):
                self.events.update(stop_recording=False, exit_early=False)
                self.cv.waitKey.return_value = key
                self.assertTrue(self.display.update(self.images, self.events))
                self.assertTrue(self.events['stop_recording'])
                self.assertTrue(self.events['exit_early'])

    def test_window_close_stops_session(self):
        self.display.update(self.images, self.events)
        self.cv.getWindowProperty.return_value = 0
        self.assertTrue(self.display.update(self.images, self.events))
        self.assertTrue(self.events['stop_recording'])

    def test_absent_display_or_gui_never_opens_windows(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(preview.sys, 'platform', 'linux'):
            display = preview.CameraPreview(self.cameras)
        self.assertFalse(display.enabled)
        self.cv.getBuildInformation.return_value = "GUI: NONE"
        display = preview.CameraPreview(self.cameras)
        self.assertFalse(display.update(self.images, self.events))
        self.cv.namedWindow.assert_not_called()

    def test_gui_failure_disables_preview_and_cleans_up(self):
        self.cv.imshow.side_effect = RuntimeError('GUI unavailable')
        self.assertFalse(self.display.update(self.images, self.events))
        self.assertFalse(self.display.enabled)
        self.cv.destroyWindow.assert_called_once()
        self.assertFalse(self.events['stop_recording'])

    def test_empty_cameras_or_missing_images_do_not_pump_gui(self):
        self.assertFalse(preview.CameraPreview({}).enabled)
        self.assertFalse(self.display.update({}, self.events))
        self.cv.waitKey.assert_not_called()

    def test_record_loop_stop_happens_before_action(self):
        from lerobot.scripts.lerobot_record import record_loop
        robot = mock.Mock()
        robot.get_observation.return_value = self.images
        self.cv.waitKey.return_value = 27
        record_loop(robot=robot, events=self.events, fps=30,
                    teleop_action_processor=lambda pair: pair[0],
                    robot_action_processor=lambda pair: pair[0],
                    robot_observation_processor=lambda obs: obs,
                    control_time_s=1, camera_preview=self.display)
        robot.get_observation.assert_called_once()
        robot.send_action.assert_not_called()
        self.assertTrue(self.events['stop_recording'])

    def test_record_loop_uses_same_observation_and_one_read(self):
        from lerobot.scripts import lerobot_record
        from lerobot.teleoperators import Teleoperator
        robot = mock.Mock()
        robot.get_observation.return_value = self.images
        teleop = mock.Mock(spec=Teleoperator)
        teleop.get_action.return_value = {'joint_pos0': 0.1}
        processor = mock.Mock(side_effect=lambda obs: obs)
        with mock.patch.object(lerobot_record, 'precise_sleep',
                               side_effect=lambda _: self.events.update(exit_early=True)):
            lerobot_record.record_loop(robot=robot, events=self.events, fps=30,
                teleop_action_processor=lambda pair: pair[0],
                robot_action_processor=lambda pair: pair[0],
                robot_observation_processor=processor, teleop=teleop,
                control_time_s=1, camera_preview=self.display)
        robot.get_observation.assert_called_once()
        self.assertIs(processor.call_args.args[0], self.images)
        robot.send_action.assert_called_once_with({'joint_pos0': 0.1})
        self.assertEqual(self.cv.imshow.call_count, 3)
