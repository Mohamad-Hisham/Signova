"""
arsl_common.py  (numpy only)

Everything that touches the data lives in this file and is imported by BOTH the
Colab notebook (training) and the laptop script (live demo), so training and
live inference can never drift apart.

Per-frame representation
    joints  (59, 2)  PIXEL units = 17 pose points | 21 left-hand | 21 right-hand
    present (2,)     bool        = [left hand detected, right hand detected]
"""
import os
import re
import numpy as np

# ----------------------------------------------------------------- layout --
N_POSE, N_HAND = 17, 21                       # pose idx 0..16: face pts, shoulders, elbows, wrists
N_JOINTS = N_POSE + 2 * N_HAND                # 59
L_HAND = slice(N_POSE, N_POSE + N_HAND)
R_HAND = slice(N_POSE + N_HAND, N_JOINTS)
LS, RS, LW, RW = 11, 12, 15, 16               # shoulders / wrists (pose indices)

SEQ_LEN = 32                                  # every sign is resampled to 32 steps
FEATURE_DIM = 322                             # 118 body + 118 velocity + 84 hand shape + 2 presence

# segmentation parameters (tuned in the notebook, saved inside the checkpoint)
REST_Y = 1.2      # wrist lower than 1.2 shoulder-widths below the shoulder line = resting
PAD = 4           # frames kept before / after the active part
MIN_ACTIVE = 3    # minimum active frames to believe a sign was found


# ------------------------------------------------------------- file names --
def signer_id(path):
    """'16-2.mp4' -> 16 ; '1.mp4' -> 1 ; anything else -> -1 (VERIFY this assumption in the notebook)."""
    m = re.match(r"(\d+)", os.path.basename(path))
    return int(m.group(1)) if m else -1


# ----------------------------------------------- MediaPipe (Tasks API) --
# Newer MediaPipe versions removed the old `mp.solutions` API, so we use the Tasks API.
# Tested with:  pip install mediapipe==0.10.33
POSE_URL = ("https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
            "pose_landmarker_lite/float16/latest/pose_landmarker_lite.task")
HAND_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
            "hand_landmarker/float16/latest/hand_landmarker.task")
MODEL_DIR = os.path.dirname(os.path.abspath(__file__))     # models are stored next to this file


def ensure_model(url, folder=MODEL_DIR):
    import urllib.request
    path = os.path.join(folder, os.path.basename(url))
    if not os.path.exists(path):
        urllib.request.urlretrieve(url, path)
    return path


class Detector:
    """Pose + Hand landmarkers in VIDEO mode. Use ONE instance per video / per webcam session."""

    def __init__(self, model_dir=MODEL_DIR):
        import mediapipe as mp
        from mediapipe.tasks import python as mpp
        from mediapipe.tasks.python import vision
        self._mp = mp
        pose_opts = vision.PoseLandmarkerOptions(
            base_options=mpp.BaseOptions(model_asset_path=ensure_model(POSE_URL, model_dir)),
            running_mode=vision.RunningMode.VIDEO, num_poses=1,
            min_pose_detection_confidence=0.5, min_pose_presence_confidence=0.5,
            min_tracking_confidence=0.5)
        hand_opts = vision.HandLandmarkerOptions(
            base_options=mpp.BaseOptions(model_asset_path=ensure_model(HAND_URL, model_dir)),
            running_mode=vision.RunningMode.VIDEO, num_hands=2,
            min_hand_detection_confidence=0.5, min_hand_presence_confidence=0.5,
            min_tracking_confidence=0.5)
        self.pose = vision.PoseLandmarker.create_from_options(pose_opts)
        self.hands = vision.HandLandmarker.create_from_options(hand_opts)
        self._t = 0

    def process(self, rgb, ts_ms=None):
        """rgb uint8 (H,W,3) -> (pose_landmarks, hands_landmarks) or None when no person is found."""
        self._t = max(self._t + 1, int(ts_ms)) if ts_ms is not None else self._t + 66
        img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
        pr = self.pose.detect_for_video(img, self._t)
        if not pr.pose_landmarks:
            return None
        hr = self.hands.detect_for_video(img, self._t)
        return pr.pose_landmarks[0], hr.hand_landmarks

    def reset(self):
        """Forget the tracking state (call between two different videos when re-using one Detector)."""
        img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=np.zeros((128, 128, 3), np.uint8))
        for _ in range(2):
            self._t += 66
            self.pose.detect_for_video(img, self._t)
            self.hands.detect_for_video(img, self._t)

    def close(self):
        self.pose.close()
        self.hands.close()


def frame_to_joints(pose_lms, hands_lms, w, h):
    """
    pose_lms: list of landmarks (with .x .y, normalised) ; hands_lms: list of such lists.
    -> (joints (59,2) in pixels, present (2,)).
    Hands are assigned to left/right slots by proximity to the pose wrists, NOT by MediaPipe's
    handedness label (which flips on mirrored images and is often wrong).
    """
    j = np.zeros((N_JOINTS, 2), np.float32)
    present = np.zeros(2, bool)
    for i in range(N_POSE):
        j[i] = (pose_lms[i].x * w, pose_lms[i].y * h)

    hands = [np.array([[p.x * w, p.y * h] for p in hl], np.float32) for hl in (hands_lms or [])[:2]]
    slots = []
    if len(hands) == 1:
        d = [np.linalg.norm(hands[0][0] - j[LW]), np.linalg.norm(hands[0][0] - j[RW])]
        slots = [int(np.argmin(d))]
    elif len(hands) == 2:
        def cost(a, b):
            return np.linalg.norm(hands[0][0] - j[a]) + np.linalg.norm(hands[1][0] - j[b])
        slots = [0, 1] if cost(LW, RW) <= cost(RW, LW) else [1, 0]

    for hand, s in zip(hands, slots):
        j[N_POSE + s * N_HAND: N_POSE + (s + 1) * N_HAND] = hand
        present[s] = True
    return j, present


def extract_video(path, max_side=480, frame_skip=2, det=None):
    """Run MediaPipe Pose + Hands over a video. Returns (joints (T,59,2), present (T,2)) or None.
    Pass a shared `det` (one Detector per worker process) to avoid re-loading the models for every video."""
    import cv2
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return None
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    stride = max(1, int(round(fps / 30.0))) * frame_skip   # every 2nd frame (~15 fps) is plenty
    own = det is None
    if own:
        det = Detector()
    else:
        det.reset()
    J, P, i = [], [], -1
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        i += 1
        if i % stride:
            continue
        h, w = frame.shape[:2]
        s = max_side / max(h, w)
        if s < 1:
            frame = cv2.resize(frame, (int(w * s), int(h * s)))
            h, w = frame.shape[:2]
        out = det.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        if out is None:
            continue
        j, p = frame_to_joints(out[0], out[1], w, h)
        J.append(j)
        P.append(p)
    cap.release()
    if own:
        det.close()
    if len(J) < 5:
        return None
    return np.stack(J), np.stack(P)


# ------------------------------------------------------ sign segmentation --
def wrist_rel_y(joints):
    """Height of the HIGHER wrist relative to the shoulder line, in shoulder-widths.
    < 0 = above the shoulders, ~2 = arms hanging down.  joints: (T,59,2) pixels."""
    mid_y = (joints[:, LS, 1] + joints[:, RS, 1]) / 2
    sw = np.maximum(np.linalg.norm(joints[:, LS] - joints[:, RS], axis=1), 1.0)
    return (np.minimum(joints[:, LW, 1], joints[:, RW, 1]) - mid_y) / sw


def raised_signal(joints, present, rest_y=REST_Y):
    """(T,) bool: this frame belongs to a sign (a hand is detected AND a wrist is raised)."""
    return (wrist_rel_y(joints) < rest_y) & present.any(axis=1)


def segment_bounds(active, pad=PAD):
    """(start, end, found) of the active part of a clip (with padding). Whole clip if nothing found."""
    idx = np.flatnonzero(active)
    if len(idx) < MIN_ACTIVE:
        return 0, len(active), False
    return max(0, idx[0] - pad), min(len(active), idx[-1] + pad + 1), True


# ----------------------------------------------------------- normalisation --
def zero_absent(j, present):
    j[~present[:, 0], L_HAND] = 0.0
    j[~present[:, 1], R_HAND] = 0.0
    return j


def normalize(joints, present):
    """Pixels -> body frame: origin = shoulder midpoint (per frame), unit = median shoulder width.
    Pixel units are used so portrait phone videos and 16:9 webcams give the same numbers."""
    j = joints.astype(np.float32).copy()
    mid = (j[:, LS] + j[:, RS]) / 2
    scale = max(float(np.median(np.linalg.norm(j[:, LS] - j[:, RS], axis=1))), 1.0)
    j = (j - mid[:, None, :]) / scale
    return zero_absent(j, present)


def resample_idx(T, n=SEQ_LEN, rng=None, jitter=0.0):
    pos = np.linspace(0, T - 1, n)
    if rng is not None and jitter > 0:
        pos = np.sort(pos + rng.uniform(-jitter, jitter, n))
    return np.clip(np.round(pos), 0, T - 1).astype(int)


# ---------------------------------------------------------------- features --
def _hand_shape(h, ok):
    rel = h - h[:, :1]                                              # relative to the wrist
    span = np.maximum(np.linalg.norm(rel[:, 9], axis=1), 1e-3)      # wrist -> middle-finger base
    out = rel / span[:, None, None]
    out[~ok] = 0.0
    return out.reshape(len(h), -1)


def build_features(nj, present):
    """nj (T,59,2) normalised, present (T,2) -> (T, 322):
    where the joints are (118) + how they move (118) + finger shape (84) + hand presence (2)."""
    T = len(nj)
    vel = np.diff(nj, axis=0, prepend=nj[:1])
    prev = np.vstack([present[:1], present[:-1]])
    ok = present & prev                                             # no fake velocity when a hand appears
    vel[~ok[:, 0], L_HAND] = 0.0
    vel[~ok[:, 1], R_HAND] = 0.0
    shape = np.concatenate([_hand_shape(nj[:, L_HAND], present[:, 0]),
                            _hand_shape(nj[:, R_HAND], present[:, 1])], axis=1)
    feats = np.concatenate([nj.reshape(T, -1), vel.reshape(T, -1), shape,
                            present.astype(np.float32)], axis=1)
    return feats.astype(np.float32)


def prepare_features(joints, present):
    """RAW pixel segment (T,59,2),(T,2) -> model input (SEQ_LEN, FEATURE_DIM). Used by the live script."""
    nj = normalize(joints, present)
    idx = resample_idx(len(nj))
    return build_features(nj[idx], present[idx])


# ------------------------------------------------------------ augmentation --
_PERM = np.arange(N_JOINTS)
for _a, _b in [(1, 4), (2, 5), (3, 6), (7, 8), (9, 10), (11, 12), (13, 14), (15, 16)]:
    _PERM[_a], _PERM[_b] = _b, _a
_PERM[L_HAND] = np.arange(N_POSE + N_HAND, N_JOINTS)
_PERM[R_HAND] = np.arange(N_POSE, N_POSE + N_HAND)


def flip(nj, present):
    """Mirror left<->right (the dataset may be mirrored or not; this makes the model robust to both)."""
    nj = nj[:, _PERM].copy()
    nj[..., 0] *= -1
    return nj, present[:, ::-1].copy()


def augment(nj, present, rng):
    nj, present = nj.copy(), present.copy()
    if rng.random() < 0.5:
        nj, present = flip(nj, present)
    a = np.deg2rad(rng.uniform(-10, 10))
    c, s = np.cos(a), np.sin(a)
    nj = nj @ np.array([[c, s], [-s, c]], np.float32)
    nj = nj * rng.uniform(0.9, 1.1) + rng.uniform(-0.1, 0.1, (1, 1, 2))
    nj = nj + rng.normal(0, 0.01, nj.shape)
    for h in (0, 1):                                                 # simulate detection drop-outs
        present[:, h] &= rng.random(len(nj)) > 0.05
    return zero_absent(nj.astype(np.float32), present), present
