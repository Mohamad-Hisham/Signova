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
        return _WordStream(self)

    def _prepare_standby(self) -> None:
        """Keep one untouched detector pair available before the next capture."""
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
        with self._standby_lock:
            if self._closed:
                raise RuntimeError("Word adapter is closed")
            detector, self._standby_detector = self._standby_detector, None
        return detector if detector is not None else self._create_detector()

    def close(self) -> None:
        with self._standby_lock:
            self._closed = True
            detector, self._standby_detector = self._standby_detector, None
        if detector is not None:
            detector.close()

    def classify(self, joints, presence) -> Prediction:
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
        with self._lock:
            used_detector = self._detector is not None
            self._closed = True
            self._segmenter.reset()
            self._close_detector()
        if used_detector:
            # The recognition service already closes streams in a worker thread.
            self._adapter._prepare_standby()

    def _close_detector(self) -> None:
        detector, self._detector = self._detector, None
        if detector is not None:
            detector.close()
