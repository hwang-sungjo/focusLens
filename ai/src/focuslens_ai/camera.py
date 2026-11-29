from __future__ import annotations

from collections.abc import Callable
import sys
from time import monotonic, sleep

import cv2

from .camera_devices import CameraSelection, check_camera_selection, select_camera, validate_camera_index
from .config import FocusConfig
from .feature_extractor import extract_frame_measurement
from .mediapipe_runner import FaceLandmarkerRunner
from .models import FrameMeasurement
from .visualization import render_debug_frame


MeasurementCallback = Callable[[FrameMeasurement], None]


class WebcamPipeline:
    def __init__(
        self,
        runner: FaceLandmarkerRunner,
        config: FocusConfig,
        camera_index: int | None = None,
        preview: bool = True,
        selected_camera: CameraSelection | None = None,
    ) -> None:
        validate_camera_index(camera_index)
        self._runner = runner
        self._config = config
        self._camera_index = camera_index
        self._preview = preview
        self._selected_camera = selected_camera
        self._running = False

    def run(self, on_measurement: MeasurementCallback) -> None:
        selected = self._selected_camera or select_camera(self._camera_index)
        check_camera_selection(selected)
        backend = selected.backend
        if backend is None and sys.platform == "darwin":
            backend = cv2.CAP_AVFOUNDATION
        camera = (cv2.VideoCapture(selected.index, backend) if backend is not None
                  else cv2.VideoCapture(selected.index))
        last_inference_at = 0.0
        interval_seconds = 1 / self._config.inference_fps
        latest: FrameMeasurement | None = None
        latest_result: object | None = None
        try:
            if not camera.isOpened():
                raise RuntimeError(f"카메라 {selected.index}번을 열 수 없습니다.")
            check_camera_selection(selected)
            camera.set(cv2.CAP_PROP_FRAME_WIDTH, self._config.camera_width)
            camera.set(cv2.CAP_PROP_FRAME_HEIGHT, self._config.camera_height)
            self._running = True
            while self._running:
                success, frame = camera.read()
                if not success:
                    raise RuntimeError("웹캠 프레임을 읽지 못했습니다.")

                now = monotonic()
                if now - last_inference_at >= interval_seconds:
                    timestamp_ms = int(now * 1_000)
                    latest_result = self._runner.detect(frame, timestamp_ms)
                    height, width = frame.shape[:2]
                    latest = extract_frame_measurement(
                        latest_result, timestamp_ms, self._config.blink,
                        image_size=(width, height),
                    )
                    on_measurement(latest)
                    last_inference_at = now

                if self._preview:
                    debug_frame = render_debug_frame(
                        frame,
                        latest_result,
                        latest,
                        self._config.inference_fps,
                    )
                    cv2.imshow("FocusLens AI - q/ESC to quit", debug_frame)
                    if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                        self.stop()
                else:
                    sleep(0.001)
        finally:
            self._running = False
            camera.release()
            if self._preview:
                cv2.destroyAllWindows()

    def stop(self) -> None:
        self._running = False
