from __future__ import annotations

import argparse
from dataclasses import replace
import json
import os
from pathlib import Path

from .camera import WebcamPipeline
from .camera_devices import CameraSelectionError, camera_devices
from .config import DEFAULT_CONFIG
from .mediapipe_runner import FaceLandmarkerRunner
from .model_store import ensure_model
from .models import FrameMeasurement


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="FocusLens 웹캠 feature 측정 도구")
    parser.add_argument("--camera", type=int, default=None, help="생략하면 내장 카메라 자동 선택, 지정하면 OpenCV 번호")
    parser.add_argument("--list-cameras", action="store_true", help="카메라 목록과 번호를 표시하고 종료합니다")
    parser.add_argument(
        "--model",
        type=Path,
        default=Path(os.getenv("FOCUSLENS_MODEL_PATH", str(DEFAULT_CONFIG.model_path))),
        help="Face Landmarker .task 모델 경로",
    )
    parser.add_argument("--no-preview", action="store_true", help="OpenCV 미리보기 창을 끕니다")
    parser.add_argument("--print-values", action="store_true", help="프레임 측정값을 JSON으로 출력합니다")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.camera is not None and args.camera < 0:
        raise SystemExit("카메라 번호는 0 이상이어야 합니다.")
    if args.list_cameras:
        try:
            devices = camera_devices()
        except CameraSelectionError as error:
            raise SystemExit(str(error)) from None
        if not devices:
            print("사용 가능한 카메라가 없습니다.")
        for index, device in enumerate(devices):
            kind = "내장" if device.is_builtin is True else "외부" if device.is_builtin is False else "내장 여부 확인 불가"
            number = device.index if device.index is not None else index
            print(f"{number}: {device.name} ({kind})")
        return
    model_path = ensure_model(args.model)
    config = replace(DEFAULT_CONFIG, model_path=model_path)

    def handle_measurement(measurement: FrameMeasurement) -> None:
        if args.print_values:
            print(json.dumps(measurement.to_dict(), ensure_ascii=False), flush=True)

    print(f"모델: {model_path}")
    print("카메라를 시작합니다. 종료하려면 미리보기 창에서 q 또는 ESC를 누르세요.")
    with FaceLandmarkerRunner(model_path) as runner:
        pipeline = WebcamPipeline(
            runner=runner,
            config=config,
            camera_index=args.camera,
            preview=not args.no_preview,
        )
        try:
            pipeline.run(handle_measurement)
        except CameraSelectionError as error:
            raise SystemExit(str(error)) from None
        except KeyboardInterrupt:
            pipeline.stop()


if __name__ == "__main__":
    main()
