from unittest.mock import Mock, patch

import pytest

from focuslens_ai import camera_devices as devices
from focuslens_ai.camera_devices import CameraDevice, CameraSelection, CameraSelectionError


PHONE = CameraDevice("phone-id", "iPhone Camera", False)
BUILTIN = CameraDevice("mac-id", "FaceTime HD Camera", True)
USB = CameraDevice("usb-id", "USB Camera", False)


def test_automatic_selection_uses_device_type_even_when_phone_is_zero():
    with patch.object(devices, "camera_devices", return_value=[PHONE, BUILTIN, USB]):
        selected = devices.select_camera()
    assert selected == CameraSelection(1, "mac-id", "FaceTime HD Camera")


def test_ai_cli_defaults_to_automatic_and_retains_manual_override():
    from focuslens_ai.main import build_parser

    assert build_parser().parse_args([]).camera is None
    assert build_parser().parse_args(["--camera", "1"]).camera == 1


def test_a_builtin_camera_is_found_again_after_device_numbers_change():
    with patch.object(devices, "camera_devices", side_effect=[[PHONE, BUILTIN], [BUILTIN]]):
        assert devices.select_camera().index == 1
        assert devices.select_camera().index == 0


@pytest.mark.parametrize("available", [[], [PHONE], [USB, PHONE]])
def test_missing_builtin_camera_never_falls_back_to_phone_or_usb(available):
    with patch.object(devices, "camera_devices", return_value=available):
        with pytest.raises(CameraSelectionError) as caught:
            devices.select_camera()
    assert caught.value.code == "builtin_camera_not_found"


def test_multiple_distinct_builtin_cameras_require_manual_selection():
    other = CameraDevice("other-mac-id", "Other Built-in Camera", True)
    with patch.object(devices, "camera_devices", return_value=[BUILTIN, other]):
        with pytest.raises(CameraSelectionError) as caught:
            devices.select_camera()
    assert caught.value.code == "builtin_camera_ambiguous"


def test_manual_selection_does_not_require_native_discovery():
    with patch.object(devices, "camera_devices", side_effect=AssertionError("must not discover")):
        assert devices.select_camera(0) == CameraSelection(0)
        assert devices.select_camera(2) == CameraSelection(2)
        devices.check_camera_selection(CameraSelection(2))


@pytest.mark.parametrize("value", [-1, True, False, 1.5, "0"])
def test_invalid_indices_are_rejected_without_discovery(value):
    with patch.object(devices, "camera_devices", side_effect=AssertionError("must not discover")):
        with pytest.raises(ValueError):
            devices.select_camera(value)


@pytest.mark.parametrize("available", [[], [BUILTIN], [BUILTIN, PHONE]])
def test_changed_numbering_or_disconnection_is_rejected(available):
    with patch.object(devices, "camera_devices", return_value=available):
        with pytest.raises(CameraSelectionError) as caught:
            devices.check_camera_selection(CameraSelection(1, BUILTIN.unique_id))
    assert caught.value.code == "camera_devices_changed"


def test_unchanged_selected_camera_is_accepted():
    with patch.object(devices, "camera_devices", return_value=[PHONE, BUILTIN]):
        devices.check_camera_selection(CameraSelection(1, BUILTIN.unique_id))


def test_unsupported_platform_does_not_silently_use_camera_zero():
    with patch.object(devices.sys, "platform", "linux"):
        with pytest.raises(CameraSelectionError) as caught:
            devices.select_camera()
        assert devices.select_camera(0) == CameraSelection(0)
    assert caught.value.code == "builtin_camera_unsupported"


def test_pipeline_opens_selected_index_with_avfoundation_and_releases_on_read_failure():
    from focuslens_ai import camera
    from focuslens_ai.config import DEFAULT_CONFIG

    selected = CameraSelection(1, BUILTIN.unique_id)
    capture = Mock()
    capture.read.return_value = (False, None)
    with patch.object(camera, "select_camera", return_value=selected), \
            patch.object(camera, "check_camera_selection") as check, \
            patch.object(camera.sys, "platform", "darwin"), \
            patch.object(camera.cv2, "VideoCapture", return_value=capture) as open_camera:
        pipeline = camera.WebcamPipeline(Mock(), DEFAULT_CONFIG, preview=False)
        with pytest.raises(RuntimeError, match="웹캠 프레임"):
            pipeline.run(Mock())
    open_camera.assert_called_once_with(1, camera.cv2.CAP_AVFOUNDATION)
    assert check.call_count == 2
    capture.release.assert_called_once()


def test_pipeline_closes_camera_if_devices_change_during_open():
    from focuslens_ai import camera
    from focuslens_ai.config import DEFAULT_CONFIG

    capture = Mock()
    changed = CameraSelectionError("camera_devices_changed", "changed")
    with patch.object(camera, "check_camera_selection", side_effect=[None, changed]), \
            patch.object(camera.cv2, "VideoCapture", return_value=capture):
        pipeline = camera.WebcamPipeline(Mock(), DEFAULT_CONFIG, preview=False,
                                         selected_camera=CameraSelection(1, BUILTIN.unique_id))
        with pytest.raises(CameraSelectionError):
            pipeline.run(Mock())
    capture.read.assert_not_called()
    capture.release.assert_called_once()


def test_pipeline_does_not_open_any_device_if_builtin_selection_fails():
    from focuslens_ai import camera
    from focuslens_ai.config import DEFAULT_CONFIG

    missing = CameraSelectionError("builtin_camera_not_found", "missing")
    with patch.object(camera, "select_camera", side_effect=missing), \
            patch.object(camera.cv2, "VideoCapture") as open_camera:
        with pytest.raises(CameraSelectionError):
            camera.WebcamPipeline(Mock(), DEFAULT_CONFIG, preview=False).run(Mock())
    open_camera.assert_not_called()
