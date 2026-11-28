"""Version 1 MediaPipe extraction and deterministic 322-feature recipe."""

import os
import re

import numpy as np


N_POSE = 17
N_HAND = 21
N_JOINTS = N_POSE + 2 * N_HAND
L_HAND = slice(N_POSE, N_POSE + N_HAND)
R_HAND = slice(N_POSE + N_HAND, N_JOINTS)
LS, RS, LW, RW = 11, 12, 15, 16

SEQ_LEN = 32
FEATURE_DIM = 322
REST_Y = 1.2
PAD = 4
MIN_ACTIVE = 3

POSE_URL = ("https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
            "pose_landmarker_lite/float16/latest/pose_landmarker_lite.task")
HAND_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
            "hand_landmarker/float16/latest/hand_landmarker.task")
MODEL_DIR = os.path.dirname(os.path.dirname(__file__))


def signer_id(path):
    match = re.match(r"(\d+)", os.path.basename(path))
    return int(match.group(1)) if match else -1


def ensure_model(url, folder):
    import urllib.request

    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, os.path.basename(url))
    if not os.path.exists(path):
        urllib.request.urlretrieve(url, path)
    return path


class Detector:
    """MediaPipe pose and hand detectors for one video or webcam session."""

    def __init__(self, model_dir=None):
        import mediapipe as mp
        from mediapipe.tasks import python as mpp
        from mediapipe.tasks.python import vision

        model_dir = model_dir or MODEL_DIR
        pose_options = vision.PoseLandmarkerOptions(
            base_options=mpp.BaseOptions(model_asset_path=ensure_model(POSE_URL, model_dir)),
            running_mode=vision.RunningMode.VIDEO,
            num_poses=1,
            min_pose_detection_confidence=0.5,
            min_pose_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        hand_options = vision.HandLandmarkerOptions(
            base_options=mpp.BaseOptions(model_asset_path=ensure_model(HAND_URL, model_dir)),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=2,
            min_hand_detection_confidence=0.5,
            min_hand_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self._mp = mp
        self.pose = vision.PoseLandmarker.create_from_options(pose_options)
        self.hands = vision.HandLandmarker.create_from_options(hand_options)
        self._timestamp_ms = 0

    def process(self, rgb, ts_ms=None):
        self._timestamp_ms = (
            max(self._timestamp_ms + 1, int(ts_ms))
            if ts_ms is not None
            else self._timestamp_ms + 66
        )
        image = self._mp.Image(
            image_format=self._mp.ImageFormat.SRGB,
            data=np.ascontiguousarray(rgb),
        )
        pose_result = self.pose.detect_for_video(image, self._timestamp_ms)
        if not pose_result.pose_landmarks:
            return None
        hand_result = self.hands.detect_for_video(image, self._timestamp_ms)
        return pose_result.pose_landmarks[0], hand_result.hand_landmarks

    def reset(self):
        import mediapipe as mp

        image = self._mp.Image(
            image_format=mp.ImageFormat.SRGB,
            data=np.zeros((128, 128, 3), np.uint8),
        )
        for _ in range(2):
            self._timestamp_ms += 66
            self.pose.detect_for_video(image, self._timestamp_ms)
            self.hands.detect_for_video(image, self._timestamp_ms)

    def close(self):
        self.pose.close()
        self.hands.close()


def frame_to_joints(pose_landmarks, hand_landmarks, width, height):
    joints = np.zeros((N_JOINTS, 2), np.float32)
    present = np.zeros(2, bool)
    for index in range(N_POSE):
        joints[index] = (
            pose_landmarks[index].x * width,
            pose_landmarks[index].y * height,
        )

    hands = [
        np.array([[point.x * width, point.y * height] for point in hand], np.float32)
        for hand in (hand_landmarks or [])[:2]
    ]
    if len(hands) == 1:
        distances = (
            np.linalg.norm(hands[0][0] - joints[LW]),
            np.linalg.norm(hands[0][0] - joints[RW]),
        )
        slots = [int(np.argmin(distances))]
    elif len(hands) == 2:
        left_right = (
            np.linalg.norm(hands[0][0] - joints[LW])
            + np.linalg.norm(hands[1][0] - joints[RW])
        )
        right_left = (
            np.linalg.norm(hands[0][0] - joints[RW])
            + np.linalg.norm(hands[1][0] - joints[LW])
        )
        slots = [0, 1] if left_right <= right_left else [1, 0]
    else:
        slots = []

    for hand, slot in zip(hands, slots):
        start = N_POSE + slot * N_HAND
        joints[start:start + N_HAND] = hand
        present[slot] = True
    return joints, present


def extract_video(path, max_side=480, frame_skip=2, detector=None):
    import cv2

    capture = cv2.VideoCapture(path)
    if not capture.isOpened():
        return None

    fps = capture.get(cv2.CAP_PROP_FPS) or 30.0
    stride = max(1, int(round(fps / 30.0))) * frame_skip
    owns_detector = detector is None
    detector = Detector() if owns_detector else detector
    joint_frames = []
    presence_frames = []
    frame_index = -1

    while True:
        ok, frame = capture.read()
        if not ok:
            break
        frame_index += 1
        if frame_index % stride:
            continue

        height, width = frame.shape[:2]
        scale = max_side / max(height, width)
        if scale < 1:
            frame = cv2.resize(frame, (int(width * scale), int(height * scale)))
            height, width = frame.shape[:2]

        result = detector.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        if result is None:
            continue
        joints, presence = frame_to_joints(result[0], result[1], width, height)
        joint_frames.append(joints)
        presence_frames.append(presence)

    capture.release()
    if owns_detector:
        detector.close()
    if len(joint_frames) < 5:
        return None
    return np.stack(joint_frames), np.stack(presence_frames)


def wrist_rel_y(joints):
    middle_y = (joints[:, LS, 1] + joints[:, RS, 1]) / 2
    shoulder_width = np.maximum(
        np.linalg.norm(joints[:, LS] - joints[:, RS], axis=1),
        1.0,
    )
    return (np.minimum(joints[:, LW, 1], joints[:, RW, 1]) - middle_y) / shoulder_width


def raised_signal(joints, present, rest_y=REST_Y):
    return (wrist_rel_y(joints) < rest_y) & present.any(axis=1)


def segment_bounds(active, pad=PAD):
    indices = np.flatnonzero(active)
    if len(indices) < MIN_ACTIVE:
        return 0, len(active), False
    return (
        max(0, indices[0] - pad),
        min(len(active), indices[-1] + pad + 1),
        True,
    )


def zero_absent(joints, present):
    result = joints.copy()
    result[~present[:, 0], L_HAND] = 0.0
    result[~present[:, 1], R_HAND] = 0.0
    return result


def normalize(joints, present):
    joints = joints.astype(np.float32).copy()
    midpoint = (joints[:, LS] + joints[:, RS]) / 2
    scale = max(
        float(np.median(np.linalg.norm(joints[:, LS] - joints[:, RS], axis=1))),
        1.0,
    )
    joints = (joints - midpoint[:, None, :]) / scale
    return zero_absent(joints, present)


def resample_idx(length, count=SEQ_LEN, rng=None, jitter=0.0):
    positions = np.linspace(0, length - 1, count)
    if rng is not None and jitter > 0:
        positions = np.sort(positions + rng.uniform(-jitter, jitter, count))
    return np.clip(np.round(positions), 0, length - 1).astype(int)


def _hand_shape(hand, present):
    relative = hand - hand[:, :1]
    span = np.maximum(np.linalg.norm(relative[:, 9], axis=1), 1e-3)
    result = relative / span[:, None, None]
    result[~present] = 0.0
    return result.reshape(len(hand), -1)


def build_features(normalized_joints, present):
    velocity = np.diff(normalized_joints, axis=0, prepend=normalized_joints[:1])
    previous = np.vstack([present[:1], present[:-1]])
    continuous = present & previous
    velocity[~continuous[:, 0], L_HAND] = 0.0
    velocity[~continuous[:, 1], R_HAND] = 0.0
    shape = np.concatenate([
        _hand_shape(normalized_joints[:, L_HAND], present[:, 0]),
        _hand_shape(normalized_joints[:, R_HAND], present[:, 1]),
    ], axis=1)
    features = np.concatenate([
        normalized_joints.reshape(len(normalized_joints), -1),
        velocity.reshape(len(normalized_joints), -1),
        shape,
        present.astype(np.float32),
    ], axis=1)
    return features.astype(np.float32)


def prepare_features(joints, present):
    normalized = normalize(joints, present)
    indices = resample_idx(len(normalized))
    return build_features(normalized[indices], present[indices])


_PERM = np.arange(N_JOINTS)
for left, right in (
    (1, 4), (2, 5), (3, 6), (7, 8), (9, 10),
    (11, 12), (13, 14), (15, 16),
):
    _PERM[left], _PERM[right] = _PERM[right], _PERM[left]
_PERM[L_HAND] = np.arange(N_POSE + N_HAND, N_JOINTS)
_PERM[R_HAND] = np.arange(N_POSE, N_POSE + N_HAND)


def flip(normalized, present):
    normalized = normalized[:, _PERM].copy()
    normalized[..., 0] *= -1
    return normalized, present[:, ::-1].copy()


def augment(normalized, present, rng):
    normalized, present = normalized.copy(), present.copy()
    if rng.random() < 0.5:
        normalized, present = flip(normalized, present)
    angle = np.deg2rad(rng.uniform(-10, 10))
    cosine, sine = np.cos(angle), np.sin(angle)
    normalized = normalized @ np.array([[cosine, sine], [-sine, cosine]], np.float32)
    normalized = (
        normalized * rng.uniform(0.9, 1.1)
        + rng.uniform(-0.1, 0.1, (1, 1, 2))
    )
    normalized = normalized + rng.normal(0, 0.01, normalized.shape)
    for hand in (0, 1):
        present[:, hand] &= rng.random(len(normalized)) > 0.05
    return zero_absent(normalized.astype(np.float32), present), present
