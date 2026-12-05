"""Collect one completed sign from an ordered stream of pose/hand samples."""

import math
from collections import deque

import numpy as np

from .preprocessing import MIN_ACTIVE, PAD, REST_Y, raised_signal

# The notebook's webcam reference used eight frames, ten release frames and a
# 150-frame limit at approximately 30 fps. Use time bounds for browser sampling.
MIN_SEGMENT_MS = 7 * 1000 / 30
RELEASE_MS = 10 * 1000 / 30
MAX_SEGMENT_MS = 5000
MAX_SEGMENT_FRAMES = 150

Landmarks = tuple[np.ndarray, np.ndarray]
TimedLandmarks = tuple[float, np.ndarray, np.ndarray]


class WordSegmenter:
    """Per-stream segmentation. A release ends a sign without emitting neutral evidence."""

    def __init__(self, *, rest_y: float = REST_Y, pad: int = PAD):
        """Initialize a segmenter with bounded preroll and empty capture evidence.

        :param rest_y: Relative wrist height used to detect rest.
        :param pad: Number of context frames to retain around active evidence.
        """
        self._rest_y = rest_y
        self._pad = pad
        self._preroll: deque[TimedLandmarks] = deque(maxlen=pad + MIN_ACTIVE)
        self._segment: list[TimedLandmarks] = []
        self._last_timestamp: float | None
        self.reset()

    def reset(self) -> None:
        """Discard pending observations, timing, and release state before starting a fresh capture
        stream.
        """
        self._preroll.clear()
        self._segment.clear()
        self._active_frames = 0
        self._last_timestamp = None
        self._last_active_ms = 0.0
        self._last_active_index = 0
        self._waiting_for_release = False

    def observe(self, sample: Landmarks | None, capture_ms: float) -> Landmarks | None:
        """Track pose and hand activity and emit a padded clip after release or when the segment
        reaches its limit.

        :param sample: Joint and presence arrays for the current frame, or None when no pose is
            available.
        :param capture_ms: Nonnegative, strictly increasing capture time in milliseconds.
        :returns: Stacked joint and presence arrays for a completed sign of sufficient duration,
            otherwise None.
        :raises ValueError: The capture time is invalid or does not increase.
        """
        if not math.isfinite(capture_ms) or capture_ms < 0 or (
            self._last_timestamp is not None and capture_ms <= self._last_timestamp
        ):
            raise ValueError("Word samples require strictly increasing timestamps")
        self._last_timestamp = capture_ms

        active = False
        if sample is not None:
            joints, presence = sample
            active = bool(raised_signal(joints[None], presence[None], self._rest_y)[0])
        if active:
            self._last_active_ms = capture_ms

        released = capture_ms - self._last_active_ms >= RELEASE_MS
        if self._waiting_for_release:
            if not released:
                return None
            self._waiting_for_release = False

        if not self._segment:
            if sample is None:
                self._preroll.clear()
            else:
                self._preroll.append((capture_ms, *sample))
            self._active_frames = self._active_frames + 1 if active else 0
            if self._active_frames == MIN_ACTIVE:
                self._segment = list(self._preroll)
                self._last_active_index = len(self._segment) - 1
            return None

        if sample is not None:
            self._segment.append((capture_ms, *sample))
        if active:
            self._last_active_index = len(self._segment) - 1

        if (
            not released
            and capture_ms - self._segment[0][0] < MAX_SEGMENT_MS
            and len(self._segment) < MAX_SEGMENT_FRAMES
        ):
            return None

        completed = self._segment[: self._last_active_index + self._pad + 1]
        self._segment.clear()
        self._preroll.clear()
        self._active_frames = 0
        self._waiting_for_release = not released
        if completed[-1][0] - completed[0][0] < MIN_SEGMENT_MS:
            return None

        return (
            np.stack([joints for _, joints, _ in completed]),
            np.stack([presence for _, _, presence in completed]),
        )
