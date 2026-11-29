"""Windows camera discovery; native dependencies are imported only on Windows."""
from __future__ import annotations

import asyncio

from .camera_devices import CameraDevice, CameraSelectionError


def _device_id(value: str) -> str:
    # Device interface paths are case-insensitive on Windows.
    return value.rstrip("\0").casefold()


def _builtin_location(location, front_panel) -> bool | None:
    if location is None:
        return None  # Some drivers do not publish physical placement information.
    if location.in_dock:
        return False
    if location.in_lid or location.panel == front_panel:
        return True
    return None


def _camera_locations() -> dict[str, bool | None]:
    from winrt.runtime import ApartmentType, init_apartment, uninit_apartment
    from winrt.windows.devices.enumeration import DeviceClass, DeviceInformation, Panel
    import winrt.windows.foundation  # Registers async interface projections.
    import winrt.windows.foundation.collections

    async def query():
        found = await DeviceInformation.find_all_async_device_class(DeviceClass.VIDEO_CAPTURE)
        return {_device_id(device.id): _builtin_location(device.enclosure_location, Panel.FRONT)
                for device in found}

    init_apartment(ApartmentType.MULTI_THREADED)
    try:
        return asyncio.run(asyncio.wait_for(query(), timeout=5))
    finally:
        uninit_apartment()


def windows_camera_devices() -> list[CameraDevice]:
    """Match WinRT placement metadata to the Media Foundation device path.

    Keep the enumerator's index and backend together. WinRT list order is not an
    OpenCV camera number, and a DirectShow number need not match Media Foundation.
    """
    try:
        import cv2
        from cv2_enumerate_cameras import enumerate_cameras

        locations = _camera_locations()
        return [CameraDevice(_device_id(device.path), device.name,
                             locations.get(_device_id(device.path)), device.index, device.backend)
                for device in enumerate_cameras(cv2.CAP_MSMF) if device.path]
    except Exception as error:
        raise CameraSelectionError(
            "camera_discovery_unavailable",
            "Windows 카메라 탐색을 실행하지 못했습니다. AI 의존성과 카메라 권한을 확인하거나 --camera 번호를 지정하세요.",
        ) from error
