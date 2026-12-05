"""Live alphabet inference using the AASL31 checkpoint and a local hand detector."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING

from PIL import Image

from app.models.base import Prediction, artifact_sha256
from ml.alphabet.src.camera import (
    MIN_MARGIN,
    MIN_SCORE,
    HandBox,
    build_hand_landmarker,
    largest_hand_box,
)

if TYPE_CHECKING:
    from ml.alphabet.src.predict import AlphabetPredictor


class AlphabetAdapter:
    mode = "alphabet"
    confirmation_policy = "manual"
    window_samples = 1
    required_sample_fps = None

    def __init__(
        self,
        predictor: AlphabetPredictor,
        *,
        arabic_labels: Mapping[str, str],
        find_hand_box: Callable[[Image.Image], HandBox | None],
        close_detector: Callable[[], None],
        model_version: str,
    ):
        """Create a synchronized alphabet adapter and verify that the model classes match the Arabic
        label map.

        :param predictor: Loaded classifier with a probability interface and ordered classes.
        :param arabic_labels: Mapping from model class IDs to Arabic text.
        :param find_hand_box: Callable mapping an RGB image to a hand box or None.
        :param close_detector: Callable that releases the detector.
        :param model_version: Public identifier for this model and detector combination.
        :raises ValueError: Fewer than two classes are available or the label map disagrees with the
            checkpoint.
        """
        if len(predictor.classes) < 2 or set(predictor.classes) != arabic_labels.keys():
            raise ValueError(
                "Alphabet checkpoint classes do not match the Arabic class map"
            )
        self.model_version = model_version
        self.labels = tuple(
            {"label_id": label, "text": arabic_labels[label], "kind": "letter"}
            for label in sorted(predictor.classes)
        )
        self._arabic_labels = dict(arabic_labels)
        self._predictor = predictor
        self._find_hand_box = find_hand_box
        self._close_detector = close_detector
        self._inference_lock = Lock()
        self._closed = False

    @classmethod
    def load(
        cls,
        checkpoint_path: Path,
        hand_model_path: Path,
        *,
        checkpoint_sha256: str | None = None,
        hand_model_sha256: str | None = None,
    ) -> AlphabetAdapter:
        """Verify both artifacts, initialize CPU inference, and warm up the model and detector.

        :param checkpoint_path: File path to the alphabet checkpoint.
        :param hand_model_path: File path to the hand landmarker model.
        :param checkpoint_sha256: Optional expected SHA-256 of the classifier checkpoint.
        :param hand_model_sha256: Optional expected SHA-256 of the detector file.
        :returns: Ready adapter with a version derived from both artifact digests.
        """
        checkpoint_digest = artifact_sha256(checkpoint_path, checkpoint_sha256)
        detector_digest = artifact_sha256(hand_model_path, hand_model_sha256)

        import mediapipe as mp
        import numpy as np
        import torch

        from ml.alphabet.src.predict import ARABIC_LABELS, AlphabetPredictor

        torch.set_num_threads(min(4, torch.get_num_threads()))
        predictor = AlphabetPredictor(checkpoint_path, device="cpu")
        warmup = Image.new("RGB", (224, 224))
        predictor.probabilities(warmup)

        # Stateless image mode keeps one session's hand tracking out of others.
        detector = build_hand_landmarker(hand_model_path)

        def find_hand_box(image: Image.Image) -> HandBox | None:
            """Run the captured stateless landmarker and select its largest hand box.

            :param image: RGB PIL image in its original camera orientation.
            :returns: Pixel crop bounds for the largest valid hand, or None if no valid box is
                found.
            """
            media_image = mp.Image(
                image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(image)
            )
            result = detector.detect(media_image)
            return largest_hand_box(result.hand_landmarks, *image.size)

        version_digest = sha256(f"{checkpoint_digest}:{detector_digest}".encode())
        try:
            find_hand_box(warmup)
            return cls(
                predictor,
                arabic_labels=ARABIC_LABELS,
                find_hand_box=find_hand_box,
                close_detector=detector.close,
                model_version=f"aasl31-camera-v1-{version_digest.hexdigest()[:16]}",
            )
        except BaseException:
            detector.close()
            raise

    def predict(self, frames: list[bytes], times_ms: list[float]) -> Prediction:
        """Decode one JPEG, crop to the detected hand, and require both a top score and a lead over the
        runner-up.

        :param frames: List containing exactly one JPEG frame.
        :param times_ms: List containing the corresponding single capture timestamp in milliseconds.
        :returns: Accepted letter evidence or an unusable no_hand or uncertain prediction.
        :raises ValueError: The input does not contain exactly one sample or the frame format is not
            JPEG.
        :raises RuntimeError: The adapter has been closed.
        """
        if len(frames) != 1 or len(times_ms) != 1:
            raise ValueError("Alphabet recognition requires one frame and timestamp")
        with self._inference_lock:
            if self._closed:
                raise RuntimeError("Alphabet adapter is closed")
            with Image.open(BytesIO(frames[0])) as encoded:
                if encoded.format != "JPEG":
                    raise ValueError("Alphabet recognition requires a JPEG frame")
                image = encoded.convert("RGB")
            box = self._find_hand_box(image)
            if box is None:
                return self._reject("no_hand", 0.0)

            scores, indices = self._predictor.probabilities(image.crop(box)).topk(2)
            score = float(scores[0])
            if score < MIN_SCORE or float(scores[0] - scores[1]) < MIN_MARGIN:
                return self._reject("uncertain", score)

            label = self._predictor.classes[int(indices[0])]
            return Prediction(
                label_id=label,
                text=self._arabic_labels[label],
                score=score,
                neutral=False,
                usable=True,
                model_version=self.model_version,
            )

    def _reject(self, reason: str, score: float) -> Prediction:
        """Construct an unusable prediction without exposing letter text.

        :param reason: Public reason code for rejection.
        :param score: Measured confidence, or zero without a classification.
        :returns: Rejected evidence stamped with the adapter's version.
        """
        return Prediction(
            label_id=None,
            text=None,
            score=score,
            neutral=False,
            usable=False,
            reason=reason,
            model_version=self.model_version,
        )

    def reset_stream(self, stream_id: str) -> None:
        """Acknowledge stream reset for the stateless alphabet adapter.

        :param stream_id: ID of the stream being reset.
        :returns: None. Inference state is local to each image.
        """

    def close(self) -> None:
        """Close the hand detector once while holding the inference lock."""
        with self._inference_lock:
            if not self._closed:
                self._closed = True
                self._close_detector()
