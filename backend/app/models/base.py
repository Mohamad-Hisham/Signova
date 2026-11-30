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
    def predict(self, frames: list[bytes], times_ms: list[float]) -> Prediction: ...

    def reset_stream(self, stream_id: str) -> None: ...


class SegmentStream(Protocol):
    def predict(
        self, jpeg: bytes, capture_ms: float, *, reset: bool = False
    ) -> Prediction | None: ...

    def close(self) -> None: ...


@runtime_checkable
class SegmentModelAdapter(ModelAdapter, Protocol):
    def open_stream(self) -> SegmentStream: ...


RecognitionAdapter = WindowModelAdapter | SegmentModelAdapter


def artifact_sha256(source: Path | bytes, expected: str | None) -> str:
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
        self._adapters: dict[str, RecognitionAdapter] = {}

    def register(self, mode: str, adapter: RecognitionAdapter) -> None:
        if mode not in ("alphabet", "word"):
            raise ValueError("Adapter mode must be alphabet or word")
        if mode in self._adapters:
            raise ValueError("Adapter mode is already registered")
        self._adapters[mode] = adapter

    def get(self, mode: str) -> RecognitionAdapter:
        adapter = self._adapters.get(mode)
        if adapter is None:
            raise KeyError("Recognition adapter is unavailable")
        return adapter

    def unregister(self, mode: str) -> None:
        self._adapters.pop(mode, None)

    def readiness(self) -> dict[str, bool]:
        return {
            "alphabet": "alphabet" in self._adapters,
            "word": "word" in self._adapters,
        }
