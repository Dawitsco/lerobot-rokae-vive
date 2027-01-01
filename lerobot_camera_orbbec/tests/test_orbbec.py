import queue
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import cv2
import draccus
import numpy as np
from lerobot.cameras.configs import CameraConfig, ColorMode
from lerobot.cameras.utils import make_cameras_from_configs
from lerobot.utils.errors import DeviceNotConnectedError
from lerobot_camera_orbbec import OrbbecCamera, OrbbecCameraConfig
from lerobot_camera_orbbec.camera_orbbec import frame_to_image


class Frame:
    def __init__(self, index=1, fmt="RGB", data=None, width=2, height=2):
        self.index, self.fmt, self.width, self.height = index, fmt, width, height
        self.data = np.arange(12, dtype=np.uint8) if data is None else data
    def get_width(self): return self.width
    def get_height(self): return self.height
    def get_format(self): return self.fmt
    def get_data(self): return self.data
    def get_index(self): return self.index
    def get_timestamp_us(self): return self.index * 1000


class Profile:
    def __init__(self, fmt="RGB"): self.fmt = fmt
    def as_video_stream_profile(self): return self
    def get_width(self): return 2
    def get_height(self): return 2
    def get_fps(self): return 30
    def get_format(self): return self.fmt


class FakeSDK:
    OBSensorType = SimpleNamespace(COLOR_SENSOR="color")
    def __init__(self, serials=("cam1",), formats=("MJPG", "RGB")):
        self.serials, self.formats = serials, formats
        self.pipelines = []
        self.start_error = None
    def Context(self): return SimpleNamespace(query_devices=lambda: self)
    def get_count(self): return len(self.serials)
    def get_device_name_by_index(self, i): return "Fake Orbbec"
    def get_device_serial_number_by_index(self, i): return self.serials[i]
    def get_device_uid_by_index(self, i): return f"usb-{i}"
    def get_device_by_serial_number(self, serial): return serial
    def Config(self): return SimpleNamespace(enable_stream=lambda p: None)
    def Pipeline(self, device):
        sdk = self
        class Pipeline:
            def __init__(self):
                self.device = device
                self.queue = queue.Queue()
                self.stopped = False
            def get_stream_profile_list(self, sensor):
                profiles = [Profile(fmt) for fmt in sdk.formats]
                return SimpleNamespace(get_count=lambda: len(profiles), get_stream_profile_by_index=lambda i: profiles[i])
            def start(self, config):
                if sdk.start_error: raise sdk.start_error
            def stop(self): self.stopped = True
            def wait_for_frames(self, timeout):
                try: item = self.queue.get(timeout=timeout/1000)
                except queue.Empty: return None
                if isinstance(item, Exception): raise item
                return SimpleNamespace(get_color_frame=lambda: item)
        result = Pipeline()
        self.pipelines.append(result)
        return result


class CameraTests(unittest.TestCase):
    def setUp(self):
        self.sdk = FakeSDK()
        patch = mock.patch("lerobot_camera_orbbec.camera_orbbec._load_sdk", return_value=self.sdk)
        patch.start(); self.addCleanup(patch.stop)
        self.camera = OrbbecCamera(OrbbecCameraConfig(width=2, height=2))
        self.addCleanup(self.camera.disconnect)
    def connect(self):
        self.camera.connect(warmup=False)
        return self.sdk.pipelines[-1]
    def test_config_factory_and_no_usb_on_construction(self):
        cfg = draccus.decode(CameraConfig, {"type":"orbbec", "serial_number":"ABC", "width":640,"height":480,"fps":30})
        result = make_cameras_from_configs({"external":cfg})
        self.assertIsInstance(result['external'], OrbbecCamera)
        self.assertEqual((result['external'].height,result['external'].width),(480,640))
        self.assertEqual(self.sdk.pipelines,[])
        for kwargs in ({"fps":0},{"width":None},{"serial_number":""},{"pixel_format":"DEPTH"}):
            with self.assertRaises((ValueError,TypeError)): OrbbecCameraConfig(**kwargs)
    def test_list_and_profiles(self):
        self.assertEqual(OrbbecCamera.find_cameras()[0]['serial_number'],'cam1')
        self.assertEqual(len(self.camera.get_supported_profiles()),2)
        self.assertIsNone(self.camera._pipeline)
    def test_selection_missing_ambiguous_and_explicit(self):
        self.sdk.serials=()
        with self.assertRaisesRegex(RuntimeError,'No Orbbec'): self.camera.connect()
        self.sdk.serials=('a','b')
        with self.assertRaisesRegex(ValueError,'Multiple'): self.camera.connect()
        self.camera.config.serial_number='missing'
        with self.assertRaisesRegex(ValueError,'not found'): self.camera.connect()
        self.camera.config.serial_number='b'
        pipeline=self.connect()
        self.assertEqual(pipeline.device,'b')
    def test_unsupported_profile_cleans_resources(self):
        self.camera.width=3
        with self.assertRaisesRegex(ValueError,'available'): self.camera.connect()
        self.assertFalse(self.camera.is_connected)
        self.assertIsNone(self.camera._pipeline)
    def test_fresh_consumption_owned_memory_and_reconnect(self):
        for _ in range(2):
            pipeline=self.connect()
            self.assertEqual(self.camera.selected_profile['pixel_format'],'RGB')
            frame=Frame(); pipeline.queue.put(frame)
            image=self.camera.async_read(500)
            frame.data[:]=0
            self.assertGreater(image.sum(),0)
            self.assertTrue(image.flags.c_contiguous)
            image[:]=0
            self.assertGreater(self.camera.read_latest().sum(),0)
            with self.assertRaises(TimeoutError): self.camera.async_read(0)
            pipeline.queue.put(Frame(1))  # duplicate index AND device timestamp
            with self.assertRaises(TimeoutError): self.camera.async_read(40)
            pipeline.queue.put(Frame(2))
            self.assertEqual(self.camera.read().shape,(2,2,3))
            self.camera.disconnect()
            self.assertTrue(pipeline.stopped)
            self.assertIsNone(self.camera._thread)
            with self.assertRaises(DeviceNotConnectedError): self.camera.read()
    def test_stale_frame_rejected(self):
        pipeline=self.connect();pipeline.queue.put(Frame())
        self.camera.async_read(500)
        with self.camera._condition: self.camera._received_at=time.monotonic()-2
        with self.assertRaises(TimeoutError): self.camera.read_latest(500)
    def test_warmup_timeout_cleanup(self):
        self.camera.config.startup_timeout_ms=30
        with self.assertRaises(TimeoutError): self.camera.connect()
        self.assertTrue(self.sdk.pipelines[-1].stopped)
        self.assertFalse(self.camera.is_connected)
        self.assertIsNone(self.camera._thread)
    def test_capture_failure_surfaces_and_disconnects(self):
        pipeline=self.connect();pipeline.queue.put(RuntimeError('USB lost'))
        with self.assertRaisesRegex(RuntimeError,'USB lost'): self.camera.async_read(500)
        self.camera.disconnect();self.assertTrue(pipeline.stopped)
    def test_start_failure_cleanup(self):
        self.sdk.start_error=RuntimeError('in use')
        with self.assertRaisesRegex(RuntimeError,'in use'): self.camera.connect()
        self.assertTrue(self.sdk.pipelines[-1].stopped)
        self.assertFalse(self.camera.is_connected)
        self.assertIsNone(self.camera._pipeline)
    def test_rgb_bgr_mjpg_and_yuv(self):
        rgb=np.zeros((2,2,3),dtype=np.uint8);rgb[:,:,0]=240
        np.testing.assert_array_equal(frame_to_image(Frame(data=rgb)),rgb)
        bgr=rgb[:,:,::-1].copy()
        np.testing.assert_array_equal(frame_to_image(Frame(fmt='BGR',data=bgr)),rgb)
        np.testing.assert_array_equal(frame_to_image(Frame(data=rgb),ColorMode.BGR),bgr)
        ok, encoded=cv2.imencode('.jpg',bgr);self.assertTrue(ok)
        image=frame_to_image(Frame(fmt='MJPG',data=encoded))
        self.assertGreater(image[0,0,0],230);self.assertLess(image[0,0,2],10)
        for fmt in ('YUYV','UYVY'):
            packed=np.full((2,2,2),128,dtype=np.uint8)
            self.assertEqual(frame_to_image(Frame(fmt=fmt,data=packed)).shape,(2,2,3))
        with self.assertRaises(ValueError): frame_to_image(Frame(fmt='MJPG',data=np.zeros(10,dtype=np.uint8)))
    def test_two_cameras_keep_independent_buffers(self):
        self.sdk.serials = ('cam1', 'cam2')
        self.camera.config.serial_number = 'cam1'
        second = OrbbecCamera(OrbbecCameraConfig(serial_number='cam2', width=2, height=2))
        self.addCleanup(second.disconnect)
        first_pipeline = self.connect()
        second.connect(warmup=False)
        second_pipeline = self.sdk.pipelines[-1]
        first_pipeline.queue.put(Frame(data=np.full(12, 7, dtype=np.uint8)))
        second_pipeline.queue.put(Frame(data=np.full(12, 11, dtype=np.uint8)))
        self.assertTrue(np.all(self.camera.async_read(500) == 7))
        self.assertTrue(np.all(second.async_read(500) == 11))
        self.camera.disconnect()
        second_pipeline.queue.put(Frame(index=2))
        self.assertEqual(second.async_read(500).shape, (2, 2, 3))

    def test_disconnect_wakes_waiting_reader(self):
        import threading
        self.connect()
        errors = []
        def read():
            try:
                self.camera.async_read(5000)
            except Exception as exc:
                errors.append(exc)
        reader = threading.Thread(target=read)
        reader.start()
        self.camera.disconnect()
        reader.join(timeout=1)
        self.assertFalse(reader.is_alive())
        self.assertIsInstance(errors[0], DeviceNotConnectedError)

    def test_robot_observation_and_dataset_features(self):
        from lerobot_robot_rokae.devices.rokae_robot.rokae_robot import RokaeRobot
        from lerobot.datasets.utils import hw_to_dataset_features, build_dataset_frame
        robot=object.__new__(RokaeRobot)
        robot.id="offline"
        robot.cfg=SimpleNamespace(cameras={"external":self.camera.config})
        robot.joint_num=7
        robot.cameras={'external':self.camera}
        robot.client=SimpleNamespace(get_state=lambda _: {'joint_pos_real':[0]*7,'cart_pos_real':[0]*6,'psi':0,'gripper_pos':[1]})
        pipeline=self.connect();pipeline.queue.put(Frame())
        obs=robot.get_observation()
        self.assertEqual(obs['external'].shape,(2,2,3))
        features=hw_to_dataset_features(robot.observation_features,'observation',True)
        self.assertEqual(features['observation.images.external']['shape'],(2,2,3))
        frame=build_dataset_frame(features,obs,prefix='observation')
        self.assertEqual(frame['observation.images.external'].dtype,np.uint8)


if __name__ == '__main__': unittest.main()
