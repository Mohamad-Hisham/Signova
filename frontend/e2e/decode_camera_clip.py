"""Decode a short, authorized local KArSL clip for the browser camera test."""

import base64
import json
import sys

import cv2


def camera_frames(path: str) -> list[str]:
    """Decode up to 300 source frames, sample at about 10 fps, and resize oversized frames for the
    browser test.

    :param path: Local path to an authorized video fixture.
    :returns: List of base64 PNG data URLs in playback order.
    :raises ValueError: The clip cannot be opened, a frame cannot be encoded, or fewer than three
        sampled frames are available.
    """
    capture = cv2.VideoCapture(path)
    try:
        if not capture.isOpened():
            raise ValueError(f"Could not open the camera fixture at {path}")
        stride = max(1, round(capture.get(cv2.CAP_PROP_FPS) / 10))
        frames = []
        for index in range(300):
            ok, frame = capture.read()
            if not ok:
                break
            if index % stride:
                continue
            height, width = frame.shape[:2]
            scale = min(1, 512 / width, 480 / height)
            if scale < 1:
                frame = cv2.resize(frame, (round(width * scale), round(height * scale)))
            ok, png = cv2.imencode(".png", frame)
            if not ok:
                raise ValueError("Could not encode a camera fixture frame")
            frames.append(f"data:image/png;base64,{base64.b64encode(png).decode()}")
    finally:
        capture.release()
    if len(frames) < 3:
        raise ValueError("The camera fixture is too short")
    return frames


if __name__ == "__main__":
    print(json.dumps(camera_frames(sys.argv[1])))
