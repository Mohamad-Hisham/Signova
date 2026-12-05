"""Hand detection and crop geometry for camera alphabet inference."""

from collections.abc import Sequence
from math import isfinite
from pathlib import Path
from typing import Protocol

HAND_MODEL_PATH = (
    Path(__file__).resolve().parents[2] / "common" / "assets" / "hand_landmarker.task"
)
MIN_SCORE = 0.70
MIN_MARGIN = 0.20

HandBox = tuple[int, int, int, int]


class Landmark(Protocol):
    x: float
    y: float


def build_hand_landmarker(model_path: Path, *, video: bool = False):
    """Create the MediaPipe hand detector for up to two hands using camera confidence thresholds.

    :param model_path: Path to the hand landmarker task file.
    :param video: Select timestamped video tracking when true or independent image detection
        otherwise.
    :returns: Initialized hand landmarker that the caller must close.
    """
    import mediapipe as mp

    modes = mp.tasks.vision.RunningMode
    return mp.tasks.vision.HandLandmarker.create_from_options(
        mp.tasks.vision.HandLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path)),
            running_mode=modes.VIDEO if video else modes.IMAGE,
            num_hands=2,
            min_hand_detection_confidence=0.55,
            min_hand_presence_confidence=0.55,
            min_tracking_confidence=0.55,
        )
    )


def largest_hand_box(
    hands: Sequence[Sequence[Landmark]], width: int, height: int
) -> HandBox | None:
    """Find the largest padded hand box after projecting normalized landmarks to pixels and clipping to
    the image.

    :param hands: Landmark sequences for the detected hands.
    :param width: Image width in pixels.
    :param height: Image height in pixels.
    :returns: Pixel bounds (left, top, right, bottom) or None if no valid hand box exists.
    """
    boxes = []
    for hand in hands:
        if not hand or not all(
            isfinite(point.x) and isfinite(point.y) for point in hand
        ):
            continue
        xs = [point.x * width for point in hand]
        ys = [point.y * height for point in hand]
        side = max(max(xs) - min(xs), max(ys) - min(ys)) * 1.35
        cx = (min(xs) + max(xs)) / 2
        cy = (min(ys) + max(ys)) / 2
        left, top = max(0, int(cx - side / 2)), max(0, int(cy - side / 2))
        right = min(width, int(cx + side / 2))
        bottom = min(height, int(cy + side / 2))
        if right > left and bottom > top:
            area = (right - left) * (bottom - top)
            boxes.append((area, (left, top, right, bottom)))
    return max(boxes)[1] if boxes else None
