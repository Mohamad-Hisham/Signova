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
    """Parse leading digits from a clip file or directory name as its signer ID.

    :param path: Path whose basename contains the ID prefix.
    :returns: Integer signer ID or -1 if there is no numeric prefix.
    """
    match = re.match(r"(\d+)", Path(path).name)
    return int(match.group(1)) if match else -1


class Detector:
    """Stateful MediaPipe Tasks for one ordered stream of frames."""

    def __init__(self, model_dir=None, *, pose_model_path=None, hand_model_path=None):
        """Open stateful MediaPipe pose and hand detectors for one ordered video stream.

        :param model_dir: Optional directory overriding the defaults for both task filenames.
        :param pose_model_path: Pose task file path or loaded bytes, defaulting to the bundled pose
            task.
        :param hand_model_path: Hand task file path or loaded bytes, defaulting to the bundled hand
            task.
        """
        import mediapipe as mp
        from mediapipe.tasks import python as mpp
        from mediapipe.tasks.python import vision

        def base_options(asset, default):
            """Build MediaPipe task options from in-memory bytes or a resolved asset path.

            :param asset: Task bytes or explicit path, or None to select the default.
            :param default: Default task path supplying the fallback path and filename.
            :returns: MediaPipe BaseOptions identifying the model asset.
            :raises FileNotFoundError: The resolved file path does not exist.
            """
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
        """Advance the detector timestamp and run pose and hand tracking on one RGB frame.

        :param rgb: Contiguous or convertible RGB image array.
        :param ts_ms: Optional capture time in milliseconds. The internal timestamp always
            increases.
        :returns: Pair of first-pose landmarks and detected hand landmarks, or None without a pose.
        """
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
        """Resize the BGR image if necessary, convert to RGB, and extract pose and hand joints.

        :param frame: OpenCV BGR image array.
        :param ts_ms: Optional sample timestamp in milliseconds.
        :param max_side: Maximum length of the resized image's largest side.
        :returns: Pair of [59, 2] pixel coordinates and two Boolean hand flags, or None without a
            pose.
        """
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
        """Decode an unmirrored JPEG while ignoring orientation metadata and pass it to the detector.

        :param frame: JPEG bytes from the capture stream.
        :param capture_ms: Capture timestamp in milliseconds.
        :returns: Pair of joint coordinates and hand presence flags, or None without a pose.
        :raises ValueError: The image does not have a JPEG signature or cannot be decoded.
        """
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
        """Flush pose and hand tracking by observing two blank frames at increasing timestamps."""
        image = self._mp.Image(
            image_format=self._mp.ImageFormat.SRGB,
            data=np.zeros((128, 128, 3), np.uint8),
        )
        for _ in range(2):
            self._timestamp_ms += 66
            self.pose.detect_for_video(image, self._timestamp_ms)
            self.hands.detect_for_video(image, self._timestamp_ms)

    def close(self):
        """Close both native detector objects, attempting hand cleanup even if pose cleanup fails."""
        try:
            self.pose.close()
        finally:
            self.hands.close()


def frame_to_joints(pose_landmarks, hand_landmarks, width, height):
    """Project landmarks into pixels and assign up to two detected hands to left and right slots using
    pose wrist distances.

    :param pose_landmarks: Normalized coordinates for the detected pose.
    :param hand_landmarks: Hand landmark sequences, possibly empty.
    :param width: Image width in pixels.
    :param height: Image height in pixels.
    :returns: Pair of float32 [59, 2] joints and Boolean [2] hand flags.
    """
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
    """Sample a video and gather frames with detected poses, releasing resources owned by this call.

    :param path: Path to the local clip.
    :param max_side: Maximum side length when resizing sampled frames.
    :param frame_skip: Sampling factor applied to a stride based on the source FPS.
    :param detector: Optional existing detector to reset and reuse.
    :returns: Stacked joint and presence arrays, or None if the video cannot be opened or fewer than
        five frames yield landmarks.
    """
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
    """Measure how high the higher wrist is relative to the shoulder midpoint and width.

    :param joints: Landmarks shaped [frames, 59, 2] in pixel coordinates.
    :returns: Array of signed shoulder-width-normalized vertical wrist positions.
    """
    middle_y = (joints[:, LS, 1] + joints[:, RS, 1]) / 2
    shoulder_width = np.maximum(
        np.linalg.norm(joints[:, LS] - joints[:, RS], axis=1),
        1.0,
    )
    return (np.minimum(joints[:, LW, 1], joints[:, RW, 1]) - middle_y) / shoulder_width


def raised_signal(joints, present, rest_y=REST_Y):
    """Mark frames with a raised wrist and at least one detected hand.

    :param joints: Per-frame joint positions.
    :param present: Aligned left and right hand presence mask.
    :param rest_y: Relative wrist threshold for distinguishing activity from rest.
    :returns: Boolean active mask per frame.
    """
    return (wrist_rel_y(joints) < rest_y) & present.any(axis=1)


def segment_bounds(active, pad=PAD):
    """Locate the padded range of active frames, falling back to the full clip when evidence is sparse.

    :param active: One-dimensional Boolean activity mask.
    :param pad: Number of frames of padding on either side.
    :returns: Start index, exclusive stop index, and a flag indicating sufficient active frames.
    """
    indices = np.flatnonzero(active)
    if len(indices) < MIN_ACTIVE:
        return 0, len(active), False
    return (
        max(0, indices[0] - pad),
        min(len(active), indices[-1] + pad + 1),
        True,
    )


def zero_absent(joints, present):
    """Zero the landmark slots of undetected hands without mutating the input array.

    :param joints: Joint array containing pose and hand coordinates.
    :param present: Boolean left and right hand presence per frame.
    :returns: Joint array copy with missing-hand positions set to zero.
    """
    result = joints.copy()
    result[~present[:, 0], L_HAND] = 0.0
    result[~present[:, 1], R_HAND] = 0.0
    return result


def normalize(joints, present):
    """Center each frame on its shoulder midpoint, scale using the clip's median shoulder width, and
    zero absent hands.

    :param joints: Pixel-space joint sequence.
    :param present: Aligned per-frame hand presence mask.
    :returns: Normalized float32 joint array.
    """
    joints = joints.astype(np.float32).copy()
    midpoint = (joints[:, LS] + joints[:, RS]) / 2
    scale = max(
        float(np.median(np.linalg.norm(joints[:, LS] - joints[:, RS], axis=1))),
        1.0,
    )
    joints = (joints - midpoint[:, None, :]) / scale
    return zero_absent(joints, present)


def resample_idx(length, count=SEQ_LEN, rng=None, jitter=0.0):
    """Select evenly spaced frame indices, optionally jittering positions before rounding and clipping.

    :param length: Number of source frames.
    :param count: Number of indices to produce.
    :param rng: Optional NumPy random generator for jitter.
    :param jitter: Maximum random offset of a sample position in frames.
    :returns: Integer array of clipped sample indices.
    """
    positions = np.linspace(0, length - 1, count)
    if rng is not None and jitter > 0:
        positions = np.sort(positions + rng.uniform(-jitter, jitter, count))
    return np.clip(np.round(positions), 0, length - 1).astype(int)


def _hand_shape(hand, present):
    """Represent hand shape in wrist-relative coordinates scaled to the wrist-to-middle-finger span.

    :param hand: One hand's normalized landmarks shaped [frames, 21, 2].
    :param present: Boolean presence mask for this hand.
    :returns: Flattened [frames, 42] shape features, zero for absent frames.
    """
    relative = hand - hand[:, :1]
    span = np.maximum(np.linalg.norm(relative[:, 9], axis=1), 1e-3)
    result = relative / span[:, None, None]
    result[~present] = 0.0
    return result.reshape(len(hand), -1)


def build_features(normalized_joints, present):
    """Combine joint positions, frame-to-frame motion, wrist-relative hand shapes, and hand presence
    flags.

    :param normalized_joints: Normalized [frames, 59, 2] joint positions.
    :param present: Aligned Boolean [frames, 2] hand flags.
    :returns: Float32 [frames, 322] features, with missing hand transitions masked from velocity.
    """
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
    """Normalize a landmark segment, resample it to a fixed length, and build deterministic inference
    features.

    :param joints: Nonempty segment of raw joint positions.
    :param present: Aligned hand presence mask.
    :returns: Float feature array shaped [32, 322].
    """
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
    """Mirror horizontally and swap left and right pose and hand slots.

    :param normalized: Normalized joint positions in feature order.
    :param present: Per-frame left and right hand presence flags.
    :returns: Mirrored joint and presence arrays.
    """
    normalized = normalized[:, _PERM].copy()
    normalized[..., 0] *= -1
    return normalized, present[:, ::-1].copy()


def augment(normalized, present, rng):
    """Apply training-only mirroring, spatial distortion, noise, and random hand dropout.

    :param normalized: Normalized clip joints.
    :param present: Per-frame hand presence flags.
    :param rng: NumPy random generator for sampling the transformations.
    :returns: Augmented joint and presence arrays with absent hands zeroed.
    """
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
