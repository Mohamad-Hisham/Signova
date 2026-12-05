"""Shared recognition evidence, adapter contracts and model registry."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import file_digest, sha256
from pathlib import Path
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class Prediction:
    label_id: str | None
    text: str | None
    score: float
    neutral: bool
    usable: bool
    reason: str | None = None
    model_version: str = ""


class ModelAdapter(Protocol):
    mode: str
    model_version: str
    labels: Sequence[dict[str, str]]
    confirmation_policy: str
    window_samples: int
    required_sample_fps: float | None


class WindowModelAdapter(ModelAdapter, Protocol):
    # Classify a complete window of camera samples.
    #
    # :param frames: JPEG frames in capture order.
    # :param times_ms: Capture times in milliseconds aligned one-to-one with the frames.
    # :returns: Usable or rejected recognition evidence for the window.
    def predict(self, frames: list[bytes], times_ms: list[float]) -> Prediction: ...

    # Reset adapter-specific history when a capture stream starts or loses continuity.
    #
    # :param stream_id: ID of the recognition stream to reset.
    def reset_stream(self, stream_id: str) -> None: ...


class SegmentStream(Protocol):
    # Observe a camera sample and classify any segment it completes.
    #
    # :param jpeg: JPEG image bytes for one sample.
    # :param capture_ms: Client capture time in milliseconds.
    # :param reset: Whether to reset the stream before observing the sample.
    # :returns: Recognition evidence for a completed segment, or None while collecting evidence.
    def predict(
        self, jpeg: bytes, capture_ms: float, *, reset: bool = False
    ) -> Prediction | None: ...

    # Release detector and buffering resources owned by this stream.
    def close(self) -> None: ...


@runtime_checkable
class SegmentModelAdapter(ModelAdapter, Protocol):
    # Create an independent recognition stream for a new capture.
    #
    # :returns: Stream that owns the state for one ongoing segment.
    def open_stream(self) -> SegmentStream: ...


RecognitionAdapter = WindowModelAdapter | SegmentModelAdapter


def artifact_sha256(source: Path | bytes, expected: str | None) -> str:
    """Compute a model artifact's SHA-256 and verify the expected digest when provided.

    :param source: Path to an artifact or its complete bytes.
    :param expected: Expected hex digest, or None to compute it without comparing.
    :returns: Lowercase hexadecimal digest.
    :raises ValueError: The artifact digest differs from the configured digest.
    """
    if isinstance(source, bytes):
        digest = sha256(source).hexdigest()
    else:
        with source.open("rb") as artifact:
            digest = file_digest(artifact, "sha256").hexdigest()
    if expected is not None and digest != expected.lower():
        raise ValueError("Model artifact SHA-256 does not match its configuration")
    return digest


def validate_prediction(
    prediction: Prediction,
) -> Prediction:
    """Validate model evidence for serialization and candidate processing.

    :param prediction: Prediction emitted by an adapter.
    :returns: Prediction copy with a float score and the validated label, flags, and metadata.
    :raises TypeError: The score is not numeric or is boolean.
    :raises ValueError: The score is nonfinite or out of bounds, or the evidence flags and label
        disagree.
    """
    if not isinstance(prediction.score, (int, float)):
        raise TypeError("Prediction score must be numeric")
    if isinstance(prediction.score, bool):
        raise TypeError("Prediction score cannot be boolean")
    if not math.isfinite(float(prediction.score)):
        raise ValueError("Prediction score must be finite")
    if not 0 <= float(prediction.score) <= 1:
        raise ValueError("Prediction score must be between 0 and 1")

    if prediction.usable:
        if prediction.label_id is None or prediction.text is None:
            raise ValueError("Usable predictions require label and text")
    else:
        if prediction.label_id is not None or prediction.text is not None:
            raise ValueError("Unusable predictions cannot expose label text")

    if (
        prediction.neutral
        and prediction.usable
        and (prediction.label_id is not None or prediction.text is not None)
    ):
        raise ValueError("Neutral predictions cannot expose word labels")

    return Prediction(
        label_id=prediction.label_id,
        text=prediction.text,
        score=float(prediction.score),
        neutral=prediction.neutral,
        usable=prediction.usable,
        reason=prediction.reason,
        model_version=prediction.model_version,
    )


class AdapterRegistry:
    def __init__(self) -> None:
        """Initialize an empty registry for the process's recognition adapters."""
        self._adapters: dict[str, RecognitionAdapter] = {}

    def register(self, mode: str, adapter: RecognitionAdapter) -> None:
        """Associate a loaded recognition adapter with a public mode.

        :param mode: Public mode identifier, either alphabet or word.
        :param adapter: Adapter implementing the mode's inference contract.
        :raises ValueError: The mode is unsupported or already registered.
        """
        if mode not in ("alphabet", "word"):
            raise ValueError("Adapter mode must be alphabet or word")
        if mode in self._adapters:
            raise ValueError("Adapter mode is already registered")
        self._adapters[mode] = adapter

    def get(self, mode: str) -> RecognitionAdapter:
        """Get the currently registered adapter for a mode.

        :param mode: Public mode identifier.
        :returns: Loaded adapter for the mode.
        :raises KeyError: The requested adapter is unavailable.
        """
        adapter = self._adapters.get(mode)
        if adapter is None:
            raise KeyError("Recognition adapter is unavailable")
        return adapter

    def unregister(self, mode: str) -> None:
        """Remove a mode from the registry if present.

        :param mode: Public mode identifier to remove.
        """
        self._adapters.pop(mode, None)

    def readiness(self) -> dict[str, bool]:
        """Report the current registration status for both public modes.

        :returns: Mapping of alphabet and word to readiness booleans.
        """
        return {
            "alphabet": "alphabet" in self._adapters,
            "word": "word" in self._adapters,
        }
