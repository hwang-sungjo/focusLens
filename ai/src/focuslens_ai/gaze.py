from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import hypot, isfinite
from typing import Protocol


class Landmark(Protocol):
    x: float
    y: float


@dataclass(frozen=True)
class GazePosition:
    x: float
    y: float


RIGHT_EYE = {
    "corners": (33, 133),
    "vertical": (159, 145),
    "iris": (468, 469, 470, 471, 472),
}
LEFT_EYE = {
    "corners": (362, 263),
    "vertical": (386, 374),
    "iris": (473, 474, 475, 476, 477),
}

# Extents are measured in image-height units, after correcting the aspect ratio.
_MIN_EYE_EXTENT = 1e-6


def _average_point(landmarks: Sequence[Landmark], indices: tuple[int, ...]) -> GazePosition | None:
    try:
        points = [landmarks[index] for index in indices]
    except IndexError:
        return None
    return GazePosition(
        x=sum(point.x for point in points) / len(points),
        y=sum(point.y for point in points) / len(points),
    )


def _normalize_eye(
    landmarks: Sequence[Landmark], eye: dict[str, tuple[int, ...]], aspect_ratio: float
) -> GazePosition | None:
    iris = _average_point(landmarks, eye["iris"])
    if iris is None:
        return None
    try:
        corner_a, corner_b = (landmarks[index] for index in eye["corners"])
        top, bottom = (landmarks[index] for index in eye["vertical"])
    except IndexError:
        return None

    points = (iris, corner_a, corner_b, top, bottom)
    if not all(isfinite(point.x) and isfinite(point.y) for point in points):
        return None

    # MediaPipe normalizes x by image width and y by image height. Express both
    # axes in image-height units before constructing an orthogonal eye frame.
    dx = (corner_b.x - corner_a.x) * aspect_ratio
    dy = corner_b.y - corner_a.y
    width = hypot(dx, dy)
    if width <= _MIN_EYE_EXTENT:
        return None
    ux, uy = dx / width, dy / width
    vx, vy = -uy, ux
    height = (bottom.x - top.x) * aspect_ratio * vx + (bottom.y - top.y) * vy
    if abs(height) <= _MIN_EYE_EXTENT:
        return None

    # Use the anatomical top/bottom lids to orient the frame. Unlike sorting by
    # screen x, this remains continuous as the head rolls through a vertical eye
    # axis. It also retains screen-left-to-right x for upright mirrored input.
    if height < 0:
        corner_a = corner_b
        ux, uy, vx, vy = -ux, -uy, -vx, -vy
        height = -height

    x = ((iris.x - corner_a.x) * aspect_ratio * ux + (iris.y - corner_a.y) * uy) / width
    y = ((iris.x - top.x) * aspect_ratio * vx + (iris.y - top.y) * vy) / height
    if not isfinite(x) or not isfinite(y):
        return None
    return GazePosition(x=x, y=y)


def extract_gaze(
    landmarks: Sequence[Landmark], *, image_size: tuple[int, int] | None = None
) -> GazePosition | None:
    """Return roll-compensated iris positions in each eye's local coordinates.

    ``image_size`` is the actual (width, height) of the inference frame. Omit it
    only for points already expressed in equal-scale coordinates or square images.
    The output keeps the existing relative-coordinate scale (center about 0.5),
    without clamping positions outside the eye bounds.
    """
    width, height = image_size if image_size is not None else (1, 1)
    if not (isfinite(width) and isfinite(height) and width > 0 and height > 0):
        raise ValueError("image_size must contain positive finite width and height")
    aspect_ratio = width / height
    left = _normalize_eye(landmarks, LEFT_EYE, aspect_ratio)
    right = _normalize_eye(landmarks, RIGHT_EYE, aspect_ratio)
    if left is None or right is None:
        return None
    return GazePosition(x=(left.x + right.x) / 2, y=(left.y + right.y) / 2)
