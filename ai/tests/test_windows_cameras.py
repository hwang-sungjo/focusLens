import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from focuslens_ai import camera_devices, windows_cameras
from focuslens_ai.camera_devices import CameraDevice, CameraSelection, CameraSelectionError


MSMF = 1400


def location(*, lid=False, dock=False, panel="unknown"):
    return SimpleNamespace(in_lid=lid, in_dock=dock, panel=panel)


@pytest.mark.parametrize("placement, expected", [
    (None, None), (location(lid=True), True), (location(panel="front"), True),
    (location(dock=True, panel="front"), False), (location(), None),
])
def test_windows_placement_metadata_does_not_guess_from_camera_name(placement, expected):
    assert windows_cameras._builtin_location(placement, "front") is expected


def test_native_query_uses_the_projected_device_class_overload_and_releases_apartment():
    root = ModuleType("winrt")
    root.__path__ = []
    windows = ModuleType("winrt.windows")
    windows.__path__ = []
    runtime = ModuleType("winrt.runtime")
    runtime.ApartmentType = SimpleNamespace(MULTI_THREADED="mta")
    runtime.init_apartment = Mock()
    runtime.uninit_apartment = Mock()
    enumeration = ModuleType("winrt.windows.devices.enumeration")
    enumeration.DeviceClass = SimpleNamespace(VIDEO_CAPTURE="video")
    enumeration.Panel = SimpleNamespace(FRONT="front")
    query = AsyncMock(return_value=[
        SimpleNamespace(id=r"\\?\BUILTIN", enclosure_location=location(lid=True)),
        SimpleNamespace(id=r"\\?\USB", enclosure_location=None),
    ])
    enumeration.DeviceInformation = SimpleNamespace(find_all_async_device_class=query)
    foundation = ModuleType("winrt.windows.foundation")
    foundation.__path__ = []
    modules = {"winrt": root, "winrt.runtime": runtime, "winrt.windows": windows,
               "winrt.windows.devices.enumeration": enumeration,
               "winrt.windows.foundation": foundation,
               "winrt.windows.foundation.collections": ModuleType("winrt.windows.foundation.collections")}
    with patch.dict(sys.modules, modules):
        found = windows_cameras._camera_locations()
    assert found == {r"\\?\builtin": True, r"\\?\usb": None}
    query.assert_awaited_once_with("video")
    runtime.init_apartment.assert_called_once_with("mta")
    runtime.uninit_apartment.assert_called_once()


def test_windows_enumerator_matches_by_device_path_and_keeps_backend_and_real_index():
    enumerate_cameras = Mock(return_value=[
        SimpleNamespace(index=0, name="Phone Camera", path=r"\\?\phone", backend=MSMF),
        SimpleNamespace(index=4, name="Integrated Camera", path=r"\\?\BUILTIN", backend=MSMF),
        SimpleNamespace(index=7, name="Unknown Camera", path=None, backend=MSMF),
    ])
    with patch.dict(sys.modules, {"cv2_enumerate_cameras": SimpleNamespace(enumerate_cameras=enumerate_cameras)}), \
            patch.object(windows_cameras, "_camera_locations", return_value={r"\\?\builtin": True}):
        found = windows_cameras.windows_camera_devices()
    assert found == [CameraDevice(r"\\?\phone", "Phone Camera", None, 0, MSMF),
                     CameraDevice(r"\\?\builtin", "Integrated Camera", True, 4, MSMF)]
    enumerate_cameras.assert_called_once_with(MSMF)
    with patch.object(camera_devices, "camera_devices", return_value=found):
        selected = camera_devices.select_camera()
        assert selected == CameraSelection(4, r"\\?\builtin", "Integrated Camera", MSMF)
        camera_devices.check_camera_selection(selected)


def test_windows_dispatch_does_not_use_macos_discovery():
    with patch.object(camera_devices.sys, "platform", "win32"), \
            patch.object(windows_cameras, "windows_camera_devices", return_value=[]) as native:
        assert camera_devices.camera_devices() == []
    native.assert_called_once()


def test_manual_windows_selection_works_without_native_enumeration():
    with patch.object(camera_devices.sys, "platform", "win32"), \
            patch.object(camera_devices, "camera_devices", side_effect=AssertionError("must not discover")):
        assert camera_devices.select_camera(2) == CameraSelection(2, backend=MSMF)


def test_unknown_windows_placement_requires_manual_choice_instead_of_camera_zero():
    with patch.object(camera_devices, "camera_devices", return_value=[CameraDevice("phone", "Phone", None, 0, MSMF)]):
        with pytest.raises(CameraSelectionError, match="--list-cameras"):
            camera_devices.select_camera()


def test_windows_discovery_error_is_reported_without_falling_back():
    with patch.object(windows_cameras, "_camera_locations", side_effect=OSError("native failure")), \
            patch.dict(sys.modules, {"cv2_enumerate_cameras": SimpleNamespace(enumerate_cameras=Mock())}):
        with pytest.raises(CameraSelectionError) as caught:
            windows_cameras.windows_camera_devices()
    assert caught.value.code == "camera_discovery_unavailable"


def test_camera_backend_is_part_of_device_identity():
    selected = CameraSelection(0, "builtin", backend=MSMF)
    with patch.object(camera_devices, "camera_devices", return_value=[CameraDevice("builtin", "Camera", True, 0, 700)]):
        with pytest.raises(CameraSelectionError) as caught:
            camera_devices.check_camera_selection(selected)
    assert caught.value.code == "camera_devices_changed"


def test_pipeline_uses_windows_backend_and_releases_an_unavailable_camera():
    from focuslens_ai import camera
    from focuslens_ai.config import DEFAULT_CONFIG

    capture = Mock()
    capture.isOpened.return_value = False
    with patch.object(camera.cv2, "VideoCapture", return_value=capture) as opened:
        pipeline = camera.WebcamPipeline(Mock(), DEFAULT_CONFIG, preview=False,
                                         selected_camera=CameraSelection(3, backend=MSMF))
        with pytest.raises(RuntimeError, match="카메라 3번"):
            pipeline.run(Mock())
    opened.assert_called_once_with(3, MSMF)
    capture.release.assert_called_once()


def test_list_cameras_exits_before_model_download_or_inference(capsys):
    from focuslens_ai import main

    with patch.object(sys, "argv", ["focuslens-ai", "--list-cameras"]), \
            patch.object(main, "camera_devices", return_value=[CameraDevice("id", "Camera", None, 4, MSMF)]), \
            patch.object(main, "ensure_model") as model, \
            patch.object(main, "FaceLandmarkerRunner") as inference:
        main.main()
    assert "4: Camera (내장 여부 확인 불가)" in capsys.readouterr().out
    model.assert_not_called()
    inference.assert_not_called()
