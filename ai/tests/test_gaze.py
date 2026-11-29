from dataclasses import dataclass
from math import cos, radians, sin
from types import SimpleNamespace

import pytest

from focuslens_ai.feature_extractor import extract_frame_measurement
from focuslens_ai.gaze import LEFT_EYE, RIGHT_EYE, extract_gaze


@dataclass
class Landmark:
    x: float = 0.5
    y: float = 0.5


def eye_landmarks(
    *,
    angle=0,
    image_size=(640, 480),
    left=(0.2, 0.25),
    right=(0.6, 0.35),
    scale=1,
    offset=(0, 0),
    mirrored=False,
):
    """Project two fixed eyes into pixels, then encode MediaPipe coordinates."""
    width, height = image_size
    c, s = cos(radians(angle)), sin(radians(angle))
    landmarks = [Landmark() for _ in range(478)]

    def project(x, y):
        pixel_x = (c * x - s * y) * scale + width / 2 + offset[0]
        pixel_y = (s * x + c * y) * scale + height / 2 + offset[1]
        return Landmark(1 - pixel_x / width if mirrored else pixel_x / width, pixel_y / height)

    for eye, center_x, gaze in [(LEFT_EYE, 100, left), (RIGHT_EYE, -100, right)]:
        a, b = eye["corners"]
        top, bottom = eye["vertical"]
        landmarks[a] = project(center_x - 50, 0)
        landmarks[b] = project(center_x + 50, 0)
        landmarks[top] = project(center_x, -20)
        landmarks[bottom] = project(center_x, 20)
        iris_x, iris_y = center_x - 50 + 100 * gaze[0], -20 + 40 * gaze[1]
        for index, (dx, dy) in zip(eye["iris"], [(0, 0), (-3, 0), (3, 0), (0, -3), (0, 3)]):
            landmarks[index] = project(iris_x + dx, iris_y + dy)
    return landmarks


@pytest.mark.parametrize("angle", [-120, -90, -35, 0, 35, 90, 120])
@pytest.mark.parametrize("image_size", [(640, 480), (1280, 720), (480, 640)])
def test_same_eye_position_is_invariant_to_roll_on_real_image_axes(angle, image_size):
    landmarks = eye_landmarks(angle=angle, image_size=image_size)
    gaze = extract_gaze(landmarks, image_size=image_size)
    assert gaze is not None
    assert (gaze.x, gaze.y) == pytest.approx((0.4, 0.3))


@pytest.mark.parametrize("position", [(0, 0), (0.5, 0.5), (1, 1), (1.2, -0.2)])
def test_horizontal_eyes_keep_existing_scale_and_do_not_clamp(position):
    gaze = extract_gaze(eye_landmarks(left=position, right=position), image_size=(640, 480))
    assert gaze is not None
    assert (gaze.x, gaze.y) == pytest.approx(position)


def test_square_coordinate_callers_can_omit_image_size():
    gaze = extract_gaze(eye_landmarks(angle=35, image_size=(640, 640)))
    assert gaze is not None
    assert (gaze.x, gaze.y) == pytest.approx((0.4, 0.3))


@pytest.mark.parametrize("angle", [-60, 0, 60])
def test_mirrored_input_keeps_horizontal_direction_consistent(angle):
    gaze = extract_gaze(eye_landmarks(angle=angle, mirrored=True), image_size=(640, 480))
    assert gaze is not None
    assert (gaze.x, gaze.y) == pytest.approx((0.6, 0.3))


def test_translation_and_uniform_scale_do_not_change_eye_position():
    gaze = extract_gaze(
        eye_landmarks(angle=40, scale=0.7, offset=(70, -30)), image_size=(640, 480),
    )
    assert gaze is not None
    assert (gaze.x, gaze.y) == pytest.approx((0.4, 0.3))


def test_actual_eye_movement_is_preserved_when_head_is_tilted():
    before = extract_gaze(eye_landmarks(angle=40, left=(0.2, 0.3), right=(0.2, 0.3)), image_size=(640, 480))
    after = extract_gaze(eye_landmarks(angle=40, left=(0.7, 0.6), right=(0.7, 0.6)), image_size=(640, 480))
    assert before is not None and after is not None
    assert (after.x - before.x, after.y - before.y) == pytest.approx((0.5, 0.3))


@pytest.mark.parametrize("missing", [[], [Landmark() for _ in range(477)]])
def test_incomplete_landmarks_return_no_gaze(missing):
    assert extract_gaze(missing) is None


@pytest.mark.parametrize("index", [33, 159, 468, 473])
@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_nonfinite_eye_coordinates_return_no_gaze(index, value):
    landmarks = eye_landmarks()
    landmarks[index].x = value
    assert extract_gaze(landmarks, image_size=(640, 480)) is None


def test_collapsed_eye_width_returns_no_gaze():
    landmarks = eye_landmarks(angle=35)
    landmarks[133] = landmarks[33]
    assert extract_gaze(landmarks, image_size=(640, 480)) is None


def test_nearly_collapsed_projected_height_returns_no_gaze():
    landmarks = eye_landmarks(angle=35)
    landmarks[145] = Landmark(landmarks[159].x + 1e-10, landmarks[159].y)
    assert extract_gaze(landmarks, image_size=(640, 480)) is None


@pytest.mark.parametrize("image_size", [(0, 480), (640, -1), (float("nan"), 480), (640, float("inf"))])
def test_invalid_frame_dimensions_are_rejected(image_size):
    with pytest.raises(ValueError, match="image_size"):
        extract_gaze(eye_landmarks(), image_size=image_size)


def model_result(landmarks):
    return SimpleNamespace(
        face_landmarks=[landmarks],
        face_blendshapes=[[
            SimpleNamespace(category_name="eyeBlinkLeft", score=0.9),
            SimpleNamespace(category_name="eyeBlinkRight", score=0.85),
        ]],
        facial_transformation_matrixes=[[
            [1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1],
        ]],
    )


def test_frame_measurement_uses_real_aspect_ratio_and_keeps_other_features():
    frame = extract_frame_measurement(model_result(eye_landmarks(angle=35)), 1000, image_size=(640, 480))
    assert (frame.gaze_x, frame.gaze_y) == pytest.approx((0.4, 0.3))
    assert frame.timestamp_ms == 1000 and frame.face_detected is True
    assert frame.eye_blink_left == 0.9 and frame.eye_blink_right == 0.85
    assert frame.eye_closed is True
    assert (frame.yaw, frame.pitch, frame.roll) == (0, 0, 0)


def test_closed_eye_without_gaze_still_provides_blink_and_head_features():
    landmarks = eye_landmarks(angle=35)
    landmarks[145] = landmarks[159]
    frame = extract_frame_measurement(model_result(landmarks), 1000, image_size=(640, 480))
    assert frame.face_detected is True
    assert frame.gaze_x is None and frame.gaze_y is None
    assert frame.eye_closed is True
    assert frame.eye_blink_left == 0.9 and frame.eye_blink_right == 0.85
    assert (frame.yaw, frame.pitch, frame.roll) == (0, 0, 0)


def test_capture_pipeline_compensates_using_actual_frame_size_instead_of_requested_size():
    from unittest.mock import Mock, patch

    import numpy as np

    from focuslens_ai import camera
    from focuslens_ai.camera_devices import CameraSelection
    from focuslens_ai.config import DEFAULT_CONFIG

    # Requested capture size is 1280x720, but a device may return 640x480.
    capture = Mock()
    capture.read.return_value = (True, np.zeros((480, 640, 3), dtype=np.uint8))
    runner = Mock()
    runner.detect.return_value = model_result(eye_landmarks(angle=35))
    pipeline = camera.WebcamPipeline(
        runner, DEFAULT_CONFIG, preview=False, selected_camera=CameraSelection(0),
    )
    observed = []

    def observe(frame):
        observed.append(frame)
        pipeline.stop()

    with patch.object(camera.cv2, "VideoCapture", return_value=capture), \
            patch.object(camera, "check_camera_selection"):
        pipeline.run(observe)

    assert len(observed) == 1
    assert (observed[0].gaze_x, observed[0].gaze_y) == pytest.approx((0.4, 0.3))
    capture.release.assert_called_once()
