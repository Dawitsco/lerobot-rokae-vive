"""List Orbbec cameras/profiles or test RGB streaming without a robot."""
import argparse
import json
import time

from .camera_orbbec import OrbbecCamera
from .configuration_orbbec import OrbbecCameraConfig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial-number")
    parser.add_argument("--profiles", action="store_true")
    parser.add_argument("--stream", action="store_true")
    parser.add_argument("--preview", action="store_true", help="Show OpenCV preview; q or Escape stops")
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=480)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--pixel-format", default="AUTO")
    parser.add_argument("--duration", type=float, default=5.0)
    parser.add_argument("--save-frame", help="Optional PNG/JPEG path for the last RGB frame")
    args = parser.parse_args()
    import math
    if not math.isfinite(args.duration) or args.duration <= 0:
        parser.error("--duration must be finite and positive")
    camera = None
    try:
        print(json.dumps({"event": "cameras", "devices": OrbbecCamera.find_cameras()}), flush=True)
        if not (args.profiles or args.stream or args.preview or args.save_frame):
            return 0
        camera = OrbbecCamera(OrbbecCameraConfig(
            serial_number=args.serial_number, width=args.width, height=args.height,
            fps=args.fps, pixel_format=args.pixel_format,
        ))
        if args.profiles:
            print(json.dumps({"event": "profiles", "profiles": camera.get_supported_profiles()}), flush=True)
        if not (args.stream or args.preview or args.save_frame):
            return 0
        camera.connect()
        print(json.dumps({"event": "connected", "serial_number": camera.serial_number,
                          "profile": camera.selected_profile, "output_color_mode": "rgb"}), flush=True)
        started = time.monotonic()
        count = 0
        last = None
        while time.monotonic() - started < args.duration:
            last = camera.async_read()
            count += 1
            if args.preview:
                import cv2
                cv2.imshow("Orbbec RGB", cv2.cvtColor(last, cv2.COLOR_RGB2BGR))
                if cv2.waitKey(1) & 0xff in (27, ord('q')):
                    break
        elapsed = time.monotonic() - started
        if count == 0:
            raise TimeoutError("No frames captured during the requested interval")
        if args.save_frame:
            import cv2
            if not cv2.imwrite(args.save_frame, cv2.cvtColor(last, cv2.COLOR_RGB2BGR)):
                raise OSError(f"Could not save {args.save_frame}")
        print(json.dumps({"event": "stream_complete", "frames": count,
                          "measured_fps": count / elapsed, "shape": list(last.shape),
                          "dtype": str(last.dtype)}), flush=True)
        return 0
    except KeyboardInterrupt:
        print(json.dumps({"event": "interrupted"}), flush=True)
        return 130
    except Exception as exc:
        print(json.dumps({"event": "error", "message": str(exc)}), flush=True)
        return 1
    finally:
        if camera is not None:
            camera.disconnect()
        if args.preview:
            import cv2
            cv2.destroyAllWindows()


if __name__ == "__main__":
    raise SystemExit(main())
