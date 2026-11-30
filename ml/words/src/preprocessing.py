"""Version 1 MediaPipe extraction and deterministic 322-feature recipe."""

import re
from pathlib import Path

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
MAX_SIDE = 480

_ML_ROOT = Path(__file__).resolve().parents[2]
POSE_MODEL = _ML_ROOT / "words" / "assets" / "pose_landmarker_lite.task"
HAND_MODEL = _ML_ROOT / "common" / "assets" / "hand_landmarker.task"


def signer_id(path):
    match = re.match(r"(\d+)", Path(path).name)
    return int(match.group(1)) if match else -1


class Detector:
    """Stateful MediaPipe Tasks for one ordered stream of frames."""

    def __init__(self, model_dir=None, *, pose_model_path=None, hand_model_path=None):
        """Accept task paths or already loaded bytes for immutable runtime assets."""
        import mediapipe as mp
        from mediapipe.tasks import python as mpp
        from mediapipe.tasks.python import vision

        def base_options(asset, default):
            if isinstance(asset, bytes):
                return mpp.BaseOptions(model_asset_buffer=asset)
            if asset is None:
                asset = default if model_dir is None else Path(model_dir) / default.name
            path = Path(asset)
            if not path.is_file():
                raise FileNotFoundError(path)
            return mpp.BaseOptions(model_asset_path=str(path))

        pose_options = vision.PoseLandmarkerOptions(
            base_options=base_options(pose_model_path, POSE_MODEL),
            running_mode=vision.RunningMode.VIDEO,
            num_poses=1,
            min_pose_detection_confidence=0.5,
            min_pose_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        hand_options = vision.HandLandmarkerOptions(
            base_options=base_options(hand_model_path, HAND_MODEL),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=2,
            min_hand_detection_confidence=0.5,
            min_hand_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self._mp = mp
        self.pose = vision.PoseLandmarker.create_from_options(pose_options)
        try:
            self.hands = vision.HandLandmarker.create_from_options(hand_options)
        except Exception:
            self.pose.close()
            raise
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

    def extract_bgr(self, frame, ts_ms=None, *, max_side=MAX_SIDE):
        """Extract `(joints, present)` or None if the pose is unavailable."""
        import cv2

        height, width = frame.shape[:2]
        scale = max_side / max(height, width)
        if scale < 1:
            width = max(1, int(width * scale))
            height = max(1, int(height * scale))
            frame = cv2.resize(frame, (width, height))

        result = self.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), ts_ms=ts_ms)
        if result is None:
            return None
        return frame_to_joints(*result, width, height)

    def extract_jpeg(self, frame: bytes, capture_ms: float):
        """Decode an unmirrored capture frame and retain its stream timestamp."""
        import cv2

        if not frame.startswith(b"\xff\xd8"):
            raise ValueError("Word capture frame must be a JPEG")
        image = cv2.imdecode(
            np.frombuffer(frame, np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION
        )
        if image is None:
            raise ValueError("Unable to decode word JPEG frame")
        return self.extract_bgr(image, ts_ms=capture_ms)

    def reset(self):
        image = self._mp.Image(
            image_format=self._mp.ImageFormat.SRGB,
            data=np.zeros((128, 128, 3), np.uint8),
        )
        for _ in range(2):
            self._timestamp_ms += 66
            self.pose.detect_for_video(image, self._timestamp_ms)
            self.hands.detect_for_video(image, self._timestamp_ms)

    def close(self):
        try:
            self.pose.close()
        finally:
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


def extract_video(path, max_side=MAX_SIDE, frame_skip=2, detector=None):
    import cv2

    capture = cv2.VideoCapture(str(path))
    owns_detector = detector is None
    joint_frames = []
    presence_frames = []
    try:
        if not capture.isOpened():
            return None

        fps = capture.get(cv2.CAP_PROP_FPS) or 30.0
        stride = max(1, round(fps / 30.0)) * frame_skip
        if detector is None:
            detector = Detector()
        else:
            detector.reset()

        frame_index = -1
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            frame_index += 1
            if frame_index % stride:
                continue

            sample = detector.extract_bgr(frame, max_side=max_side)
            if sample is not None:
                joints, presence = sample
                joint_frames.append(joints)
                presence_frames.append(presence)
    finally:
        capture.release()
        if owns_detector and detector is not None:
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
_ARM = np.arange(13, N_JOINTS)


def flip(normalized, present):
    normalized = normalized[:, _PERM].copy()
    normalized[..., 0] *= -1
    return normalized, present[:, ::-1].copy()


def augment(normalized, present, rng):
    """Apply the notebook's stronger training-only landmark augmentation."""
    normalized, present = normalized.copy(), present.copy()
    if rng.random() < 0.5:
        normalized, present = flip(normalized, present)
    angle = np.deg2rad(rng.uniform(-10, 10))
    cosine, sine = np.cos(angle), np.sin(angle)
    scale_x, scale_y = rng.uniform(0.85, 1.15, 2)
    shear = rng.uniform(-0.15, 0.15)
    rotation = np.array([[cosine, sine], [-sine, cosine]], np.float32)
    distortion = np.array([[scale_x, shear], [0, scale_y]], np.float32)
    normalized = normalized @ (rotation @ distortion)
    normalized[:, _ARM] = (
        normalized[:, _ARM] * rng.uniform(0.9, 1.12)
        + rng.uniform(-0.12, 0.12, (1, 1, 2))
    )
    normalized += rng.normal(0, 0.01, normalized.shape)
    for hand in (0, 1):
        present[:, hand] &= rng.random(len(normalized)) > 0.05
    return zero_absent(normalized.astype(np.float32), present), present
