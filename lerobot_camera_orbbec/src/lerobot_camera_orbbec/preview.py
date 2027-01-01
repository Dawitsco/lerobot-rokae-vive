"""Main-thread OpenCV display of observation frames already read by LeRobot."""
import logging
import os
import sys

import cv2


class CameraPreview:
    """One window per configured camera; never opens or reads a camera itself."""

    def __init__(self, cameras):
        self.cameras = cameras
        self.windows = set()
        self.enabled = bool(cameras)
        if not self.enabled:
            return
        if sys.platform.startswith("linux") and not (
            os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
        ):
            logging.warning("Camera preview disabled: no desktop display. Use --display_cameras=false for headless recording.")
            self.enabled = False
            return
        gui = next((line.partition(":")[2].strip() for line in cv2.getBuildInformation().splitlines()
                    if line.strip().startswith("GUI:")), "NONE")
        if gui.upper() in ("NONE", "NO", ""):
            logging.warning("Camera preview disabled: OpenCV was built without GUI support.")
            self.enabled = False

    @staticmethod
    def _stop(events):
        events["stop_recording"] = True
        events["exit_early"] = True
        return True

    def update(self, observation, events):
        """Show raw HWC frames. Return True to stop before sending another action."""
        if not self.enabled:
            return False
        try:
            for name, camera in self.cameras.items():
                frame = observation.get(name)
                if frame is None:
                    continue
                title = f"LeRobot camera: {name}"
                if title in self.windows:
                    if cv2.getWindowProperty(title, cv2.WND_PROP_VISIBLE) < 1:
                        return self._stop(events)
                else:
                    cv2.namedWindow(title, cv2.WINDOW_NORMAL)
                    self.windows.add(title)
                    cv2.resizeWindow(title, frame.shape[1], frame.shape[0])
                config = getattr(camera, "config", camera)
                color_mode = getattr(config, "color_mode", "rgb")
                color_mode = getattr(color_mode, "value", color_mode)
                display_frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR) if color_mode == "rgb" else frame
                cv2.imshow(title, display_frame)
            if self.windows and cv2.waitKey(1) & 0xFF in (27, ord("q"), ord("Q")):
                return self._stop(events)
        except cv2.error:
            logging.warning("Camera preview failed; disabling preview for this session.", exc_info=True)
            self.close()
        return False

    def close(self):
        for title in self.windows:
            try:
                cv2.destroyWindow(title)
            except cv2.error:
                pass
        self.windows.clear()
        self.enabled = False
