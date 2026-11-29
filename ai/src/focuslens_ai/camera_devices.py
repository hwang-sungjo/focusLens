"""Select a built-in camera using macOS or Windows device information."""
from __future__ import annotations

from dataclasses import dataclass
import sys


class CameraSelectionError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


@dataclass(frozen=True)
class CameraDevice:
    unique_id: str
    name: str
    is_builtin: bool | None
    index: int | None = None
    backend: int | None = None


@dataclass(frozen=True)
class CameraSelection:
    index: int
    unique_id: str | None = None
    name: str | None = None
    backend: int | None = None


def validate_camera_index(value: int | None) -> None:
    if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
        raise ValueError("camera_index must be None (automatic) or a nonnegative integer")


def camera_devices() -> list[CameraDevice]:
    """Return devices in OpenCV 4.11's AVFoundation order, without opening them.

    Match cap_avfoundation_mac.mm: video + muxed devices, sorted by NSString
    uniqueID comparison. DiscoverySession order is not an OpenCV camera index.
    """
    if sys.platform == "win32":
        from .windows_cameras import windows_camera_devices

        return windows_camera_devices()
    if sys.platform != "darwin":
        raise CameraSelectionError("builtin_camera_unsupported", "내장 카메라 자동 선택은 macOS와 Windows에서 지원합니다.")
    try:
        import AVFoundation as av
        from Foundation import NSArray, NSString
        import cv2

        if not cv2.__version__.startswith("4.11."):
            raise ImportError("Automatic selection requires the project's OpenCV 4.11 dependency")
        devices = list(av.AVCaptureDevice.devicesWithMediaType_(av.AVMediaTypeVideo))
        devices += list(av.AVCaptureDevice.devicesWithMediaType_(av.AVMediaTypeMuxed))
        devices = NSArray.arrayWithArray_(devices).sortedArrayUsingComparator_(
            lambda first, second: NSString.stringWithString_(first.uniqueID()).compare_(second.uniqueID())
        )
        builtin_types = {
            str(getattr(av, symbol))
            for symbol in ("AVCaptureDeviceTypeBuiltInWideAngleCamera", "AVCaptureDeviceTypeBuiltInUltraWideCamera")
            if getattr(av, symbol, None) is not None
        }
        return [CameraDevice(str(device.uniqueID()), str(device.localizedName()),
                             str(device.deviceType()) in builtin_types) for device in devices]
    except Exception as error:
        raise CameraSelectionError(
            "camera_discovery_unavailable",
            "내장 카메라 탐색 패키지를 확인하세요. 프로젝트 Python으로 pip install -e ./ai 를 실행하세요.",
        ) from error


def select_camera(camera_index: int | None = None) -> CameraSelection:
    """None selects a built-in device; explicit indices keep manual selection."""
    validate_camera_index(camera_index)
    if camera_index is not None:
        if sys.platform == "win32":
            import cv2

            return CameraSelection(camera_index, backend=cv2.CAP_MSMF)
        return CameraSelection(camera_index)
    devices = camera_devices()
    candidates = [(device.index if device.index is not None else index, device)
                  for index, device in enumerate(devices) if device.is_builtin]
    if not candidates:
        raise CameraSelectionError(
            "builtin_camera_not_found",
            "내장 카메라를 찾거나 판별하지 못했습니다. --list-cameras로 확인한 뒤 --camera 번호를 지정하세요.",
        )
    if len({device.unique_id for _, device in candidates}) != 1:
        raise CameraSelectionError("builtin_camera_ambiguous", "내장 카메라가 여러 개입니다. --camera 번호를 지정하세요.")
    index, device = candidates[0]
    return CameraSelection(index, device.unique_id, device.name, device.backend)


def check_camera_selection(selection: CameraSelection) -> None:
    """Reject changed device numbering instead of falling back to another camera."""
    if selection.unique_id is None:
        return
    devices = camera_devices()
    if not any((device.index if device.index is not None else index) == selection.index
               and device.unique_id == selection.unique_id
               and device.backend == selection.backend
               for index, device in enumerate(devices)):
        raise CameraSelectionError("camera_devices_changed", "카메라 연결 상태가 바뀌었습니다. 측정을 다시 시작하세요.")
