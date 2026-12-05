"""Classify a completed sign with the KArSL word checkpoint."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Sequence
from contextlib import closing
from functools import partial
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING

from PIL import Image

from app.models.base import Prediction, artifact_sha256
from ml.words.src.decision import MIN_CONFIDENCE, decide
from ml.words.src.segmentation import WordSegmenter

if TYPE_CHECKING:
    from ml.words.src.predict import WordPredictor
    from ml.words.src.preprocessing import Detector

VOCABULARY_PATH = (
    Path(__file__).resolve().parents[3] / "data" / "labels" / "karsl_100_vocab.json"
)
logger = logging.getLogger(__name__)


def _ordered_labels(sign_ids: Sequence[int] | None) -> tuple[dict[str, str], ...]:
    """Resolve the checkpoint's ordered sign IDs against the bundled focused KArSL vocabulary.

    :param sign_ids: Sign IDs in classifier index order, or None if the checkpoint has no mapping.
    :returns: Tuple of public label records in classifier index order.
    :raises ValueError: No sign mapping exists or an ID is outside the focused vocabulary.
    """
    if sign_ids is None:
        raise ValueError("The word checkpoint must include its ordered KArSL sign IDs")
    vocabulary = json.loads(VOCABULARY_PATH.read_text(encoding="utf-8"))
    known = {
        entry["sign_id"]: entry["ar"]
        for entry in vocabulary["focused_medical_daily_subset"]
    }
    if not set(sign_ids) <= known.keys():
        raise ValueError("The word checkpoint contains unmapped KArSL sign IDs")
    return tuple(
        {"label_id": f"karsl-{sign_id}", "text": known[sign_id], "kind": "word"}
        for sign_id in sign_ids
    )


class WordAdapter:
    mode = "word"
    confirmation_policy = "manual"
    # The transport passes one sample at a time to the stream's segmenter.
    window_samples = 1
    required_sample_fps = None

    def __init__(
        self,
        predictor: WordPredictor,
        create_detector: Callable[[], Detector],
        labels: tuple[dict[str, str], ...],
        model_version: str,
    ):
        """Create a word adapter sharing one predictor and managing a standby detector pair.

        :param predictor: Loaded word predictor.
        :param create_detector: Factory creating an independent landmark detector pair.
        :param labels: Public label records in classifier index order.
        :param model_version: Public version identifier for the model, detectors, and label mapping.
        """
        self._predictor = predictor
        self._create_detector = create_detector
        self._standby_detector: Detector | None = None
        self._standby_lock = Lock()
        self._closed = False
        self.labels = labels
        self.model_version = model_version

    @classmethod
    def load(
        cls,
        checkpoint_path: Path,
        pose_model_path: Path,
        hand_model_path: Path,
        *,
        checkpoint_sha256: str | None = None,
        pose_model_sha256: str | None = None,
        hand_model_sha256: str | None = None,
    ) -> WordAdapter:
        """Verify and warm up the word model, landmark detectors, and JPEG path before opening live
        streams.

        :param checkpoint_path: File path to the word checkpoint.
        :param pose_model_path: File path to the pose landmarker model.
        :param hand_model_path: File path to the hand landmarker model.
        :param checkpoint_sha256: Optional expected SHA-256 of the checkpoint.
        :param pose_model_sha256: Optional expected SHA-256 of the pose model.
        :param hand_model_sha256: Optional expected SHA-256 of the hand model.
        :returns: Ready word adapter with versioned labels and a detector factory.
        """
        checkpoint = checkpoint_path.read_bytes()
        checkpoint_digest = artifact_sha256(checkpoint, checkpoint_sha256)
        pose_model = pose_model_path.read_bytes()
        hand_model = hand_model_path.read_bytes()
        pose_digest = artifact_sha256(pose_model, pose_model_sha256)
        hand_digest = artifact_sha256(hand_model, hand_model_sha256)

        import torch

        from ml.words.src.predict import WordPredictor
        from ml.words.src.preprocessing import Detector

        torch.set_num_threads(min(4, torch.get_num_threads()))
        with BytesIO(checkpoint) as weights:
            predictor = WordPredictor(weights)
        labels = _ordered_labels(predictor.sign_ids)
        predictor.warmup()

        create_detector = partial(
            Detector, pose_model_path=pose_model, hand_model_path=hand_model
        )
        with closing(create_detector()) as detector, BytesIO() as jpeg:
            # Exercise both native landmarkers and the JPEG decode path at startup.
            detector.reset()
            Image.new("RGB", (128, 128)).save(jpeg, format="JPEG")
            detector.extract_jpeg(jpeg.getvalue(), 133)

        mapping = json.dumps(labels, ensure_ascii=False)
        version = sha256(
            f"{checkpoint_digest}:{pose_digest}:{hand_digest}:{mapping}".encode()
        ).hexdigest()[:16]
        adapter = cls(
            predictor, create_detector, labels, f"karsl-vocab-live-v1-{version}"
        )
        adapter._prepare_standby()
        return adapter

    def open_stream(self) -> _WordStream:
        """Start an isolated segment stream sharing this adapter's classifier.

        :returns: Word stream with its own segmenter and a lazily acquired detector.
        """
        return _WordStream(self)

    def _prepare_standby(self) -> None:
        """Keep one untouched detector pair available before the next capture. A creation failure
        leaves it to be loaded on demand.
        """
        with self._standby_lock:
            if self._closed or self._standby_detector is not None:
                return
            try:
                self._standby_detector = self._create_detector()
            except Exception as exc:  # noqa: BLE001 - fall back to on-demand creation
                logger.debug(
                    "Word detector standby unavailable (%s)", type(exc).__name__
                )

    def _take_detector(self) -> Detector:
        """Transfer the standby detector to a stream or allocate one on demand.

        :returns: Detector reserved for the caller's stream.
        :raises RuntimeError: The adapter is closed.
        """
        with self._standby_lock:
            if self._closed:
                raise RuntimeError("Word adapter is closed")
            detector, self._standby_detector = self._standby_detector, None
        return detector if detector is not None else self._create_detector()

    def close(self) -> None:
        """Mark the adapter closed and release the standby detector if one is available."""
        with self._standby_lock:
            self._closed = True
            detector, self._standby_detector = self._standby_detector, None
        if detector is not None:
            detector.close()

    def classify(self, joints, presence) -> Prediction:
        """Classify a completed sign segment against the ordered word labels.

        :param joints: Sequence of pose and hand landmarks for the segment.
        :param presence: Per-frame joint presence mask aligned with the landmarks.
        :returns: Word prediction when confidence meets the threshold, otherwise unusable uncertain
            evidence.
        """
        probabilities = self._predictor.probabilities(joints, presence)
        label, _, score = decide(probabilities, self.labels)
        if score is None or score < MIN_CONFIDENCE:
            return Prediction(
                None, None, score or 0.0, False, False, "uncertain", self.model_version
            )
        return Prediction(
            label["label_id"],
            label["text"],
            score,
            neutral=False,
            usable=True,
            model_version=self.model_version,
        )


class _WordStream:
    def __init__(self, adapter: WordAdapter):
        """Initialize an isolated stream with the predictor's segmentation settings.

        :param adapter: Word adapter supplying the shared predictor and detector factory.
        """
        self._adapter = adapter
        self._segmenter = WordSegmenter(
            rest_y=adapter._predictor.rest_y,
            pad=adapter._predictor.pad,
        )
        self._detector: Detector | None = None
        self._closed = False
        self._lock = Lock()

    def predict(
        self, jpeg: bytes, capture_ms: float, *, reset: bool = False
    ) -> Prediction | None:
        """Extract landmarks from one sample and feed them to the segmenter, optionally resetting it
        first.

        :param jpeg: Encoded camera JPEG bytes.
        :param capture_ms: Capture timestamp in milliseconds.
        :param reset: Whether to discard earlier segmentation and detector state first.
        :returns: A prediction when the segmenter completes a clip, or None while waiting for a
            complete clip.
        :raises RuntimeError: The stream is closed.
        """
        with self._lock:
            if self._closed:
                raise RuntimeError("Word recognition stream is closed")
            if reset:
                self._segmenter.reset()
                self._close_detector()
            if self._detector is None:
                self._detector = self._adapter._take_detector()
            landmarks = self._detector.extract_jpeg(jpeg, capture_ms)
            segment = self._segmenter.observe(landmarks, capture_ms)
            return self._adapter.classify(*segment) if segment is not None else None

    def close(self) -> None:
        """Close the stream, reset its segmenter, and release its detector. Replenish the standby
        detector after a used stream.
        """
        with self._lock:
            used_detector = self._detector is not None
            self._closed = True
            self._segmenter.reset()
            self._close_detector()
        if used_detector:
            # The recognition service already closes streams in a worker thread.
            self._adapter._prepare_standby()

    def _close_detector(self) -> None:
        """Detach the detector reference and release its resources if present."""
        detector, self._detector = self._detector, None
        if detector is not None:
            detector.close()
