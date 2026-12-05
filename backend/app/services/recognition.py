"""Bound sample windows, inference and candidate ownership per capture stream."""

import asyncio
import logging
import math
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TypeVar, cast

from app.models.base import (
    AdapterRegistry,
    Prediction,
    RecognitionAdapter,
    SegmentModelAdapter,
    SegmentStream,
    WindowModelAdapter,
    validate_prediction,
)
from app.services.word_gate import WordGate
from app.services.label_translation import english_for_label
from app.utilities.ids import new_uuid
from app.utilities.time import Clock

Result = TypeVar("Result")
logger = logging.getLogger(__name__)


class StaleStreamError(Exception):
    pass


class CandidateUnavailableError(StaleStreamError):
    pass


class StaleFrameError(Exception):
    pass


class FrameGapError(Exception):
    pass


class RateLimitError(Exception):
    pass


class OverloadedError(Exception):
    pass


class InsufficientRateError(Exception):
    pass


class InferenceTimeoutError(Exception):
    pass


@dataclass(frozen=True)
class PendingFrame:
    capture_ms: float
    load_jpeg: Callable[[], bytes]


@dataclass
class StreamState:
    stream_id: str
    mode: str
    adapter: RecognitionAdapter
    gate: WordGate
    window_samples: int
    required_sample_fps: float | None
    segment_stream: SegmentStream | None = None
    next_frame_seq: int = 1
    last_capture_ms: float | None = None
    last_arrival: float | None = None
    arrivals: deque[float] = field(default_factory=deque)
    frames: list[bytes] = field(default_factory=list)
    times_ms: list[float] = field(default_factory=list)
    pending_frame: PendingFrame | None = None
    generation: int = 0
    inference_active: bool = False
    needs_reset: bool = True
    preview: Prediction | None = None
    candidate_id: str | None = None
    preview_deadline: float = 0.0

    def clear_preview(self) -> None:
        """Clear the current prediction, candidate ID, and preview expiry time."""
        self.preview = None
        self.candidate_id = None
        self.preview_deadline = 0.0

    def break_continuity(self) -> None:
        """Clear buffered samples, pending work, and preview evidence, then require the model to reset
        for the next generation.
        """
        self.frames.clear()
        self.times_ms.clear()
        self.pending_frame = None
        self.gate.break_continuity()
        self.clear_preview()
        self.generation += 1
        self.needs_reset = True


class RecognitionService:
    def __init__(
        self,
        clock: Clock,
        adapters: AdapterRegistry | Mapping[str, RecognitionAdapter],
        *,
        max_window_samples: int = 60,
        candidate_ttl_seconds: float = 2.0,
        continuity_gap_ms: int = 500,
        entry_score: float = 0.85,
        exit_score: float = 0.65,
        stability_seconds: float = 0.300,
        neutral_dwell_seconds: float = 0.300,
        minimum_observations: int = 3,
        inference_timeout_seconds: float = 2.0,
        max_inferences: int = 1,
    ):
        """Configure stream sampling, candidate stability, and the process-wide inference budget.

        :param clock: Monotonic clock for deadlines and rate limits.
        :param adapters: Adapter registry or mapping by recognition mode.
        :param max_window_samples: Maximum samples permitted in one model window.
        :param candidate_ttl_seconds: Seconds a preview remains valid after its last update.
        :param continuity_gap_ms: Maximum capture or arrival gap in milliseconds.
        :param entry_score: Minimum score to begin tracking a label.
        :param exit_score: Minimum score to retain an eligible label.
        :param stability_seconds: Seconds a label must be stable before confirmation.
        :param neutral_dwell_seconds: Seconds of neutral evidence required to release a lock.
        :param minimum_observations: Minimum consecutive eligible observations.
        :param inference_timeout_seconds: Maximum seconds to wait for inference.
        :param max_inferences: Maximum worker jobs in flight across streams.
        """
        self.clock = clock
        self.adapters = adapters
        self.max_window_samples = max_window_samples
        self.candidate_ttl_seconds = candidate_ttl_seconds
        self.continuity_gap_ms = continuity_gap_ms
        self.entry_score = entry_score
        self.exit_score = exit_score
        self.stability_seconds = stability_seconds
        self.neutral_dwell_seconds = neutral_dwell_seconds
        self.minimum_observations = minimum_observations
        self.inference_timeout_seconds = inference_timeout_seconds
        self.max_inferences = max_inferences
        self.streams: dict[str, StreamState] = {}
        self._inferences: set[asyncio.Task] = set()
        self._stream_closures: set[asyncio.Task] = set()

    def start_stream(self, mode: str) -> StreamState:
        """Create and register stream state using the selected adapter's sampling and segmentation
        mode.

        :param mode: Recognition mode for the new stream.
        :returns: Registered state with a unique stream ID and a new confirmation gate.
        :raises KeyError: The mode is not registered.
        :raises ValueError: The adapter's window is outside server bounds.
        """
        if isinstance(self.adapters, AdapterRegistry):
            adapter = self.adapters.get(mode)
        else:
            adapter = self.adapters[mode]
        window_samples = getattr(adapter, "window_samples", 1)
        if (
            type(window_samples) is not int
            or not 1 <= window_samples <= self.max_window_samples
        ):
            raise ValueError("The recognition window is outside server limits")

        state = StreamState(
            stream_id=new_uuid(),
            mode=mode,
            adapter=adapter,
            gate=WordGate(
                self.clock,
                entry_score=self.entry_score,
                exit_score=self.exit_score,
                stability_seconds=self.stability_seconds,
                neutral_dwell_seconds=self.neutral_dwell_seconds,
                minimum_observations=self.minimum_observations,
                candidate_freshness_seconds=self.candidate_ttl_seconds,
                continuous_alphabet=mode == "alphabet",
            ),
            window_samples=window_samples,
            required_sample_fps=getattr(adapter, "required_sample_fps", None),
            segment_stream=(
                adapter.open_stream()
                if isinstance(adapter, SegmentModelAdapter)
                else None
            ),
        )
        self.streams[state.stream_id] = state
        return state

    def invalidate_stream(self, stream_id: str) -> None:
        """Remove a stream, clear its evidence, and schedule closure of any native segment stream.

        :param stream_id: ID of the stream being invalidated. An unknown ID is ignored.
        """
        state = self.streams.pop(stream_id, None)
        if state is not None:
            state.break_continuity()
            if state.segment_stream is not None:
                task = asyncio.create_task(
                    asyncio.to_thread(state.segment_stream.close)
                )
                self._stream_closures.add(task)
                task.add_done_callback(self._stream_closed)

    def break_continuity(self, stream_id: str) -> None:
        """Discard a stream's current evidence and mark it for reset without removing the stream.

        :param stream_id: ID of the stream whose frame sequence lost continuity.
        """
        state = self.streams.get(stream_id)
        if state is not None:
            state.break_continuity()

    async def shutdown(self) -> None:
        """Invalidate every active stream and wait for pending inference and resource cleanup tasks."""
        for stream_id in list(self.streams):
            self.invalidate_stream(stream_id)
        await asyncio.gather(
            *self._inferences, *self._stream_closures, return_exceptions=True
        )

    def admit_frame(
        self,
        stream_id: str,
        frame_seq: int,
        capture_ms: float,
        load_jpeg: Callable[[], bytes],
        *,
        max_fps: int,
    ) -> None:
        """Check frame order, timing, and rate before queuing one frame for later decoding and
        inference.

        :param stream_id: ID of the active capture stream.
        :param frame_seq: Expected increasing frame sequence number.
        :param capture_ms: Nonnegative capture timestamp in milliseconds.
        :param load_jpeg: Zero-argument callable to decode or read JPEG bytes on demand.
        :param max_fps: Maximum admitted frame arrivals per second.
        :raises StaleStreamError: The stream is no longer registered.
        :raises StaleFrameError: The capture time or frame sequence is invalid.
        :raises FrameGapError: Capture or arrival continuity was lost.
        :raises OverloadedError: A frame is already pending or being processed.
        :raises RateLimitError: The stream's arrival rate exceeds its allowance.
        """
        state = self.streams.get(stream_id)
        if state is None:
            raise StaleStreamError
        if not math.isfinite(capture_ms) or capture_ms < 0:
            raise StaleFrameError
        if frame_seq != state.next_frame_seq or (
            state.last_capture_ms is not None and capture_ms <= state.last_capture_ms
        ):
            state.next_frame_seq = max(state.next_frame_seq, frame_seq + 1)
            state.break_continuity()
            raise StaleFrameError

        state.next_frame_seq = frame_seq + 1
        now = self.clock.now_monotonic()
        capture_gap = (
            state.last_capture_ms is not None
            and capture_ms - state.last_capture_ms > self.continuity_gap_ms
        )
        arrival_gap = (
            state.last_arrival is not None
            and (now - state.last_arrival) * 1000 > self.continuity_gap_ms
        )
        state.last_capture_ms = capture_ms
        state.last_arrival = now
        if state.inference_active or state.pending_frame is not None:
            state.break_continuity()
            raise OverloadedError
        if capture_gap or arrival_gap:
            state.break_continuity()
            raise FrameGapError

        while state.arrivals and now - state.arrivals[0] >= 1:
            state.arrivals.popleft()
        if len(state.arrivals) >= max_fps:
            state.break_continuity()
            raise RateLimitError
        state.arrivals.append(now)
        state.pending_frame = PendingFrame(capture_ms, load_jpeg)

    async def process_admitted_frame(
        self, stream_id: str, *, on_admitted: Callable[[], None] | None = None
    ) -> None:
        """Run an admitted frame in a worker, then apply its evidence only if the stream generation is
        still current.

        :param stream_id: ID of the stream with a pending frame.
        :param on_admitted: Optional callback run after inference and stream checks, before applying
            results.
        :raises OverloadedError: No pending frame can be processed or the worker budget is full.
        :raises InferenceTimeoutError: Inference exceeded its time limit.
        :raises StaleStreamError: The stream was removed.
        :raises FrameGapError: Continuity changed while inference was running.
        """
        state = self.streams.get(stream_id)
        if state is None:
            raise StaleStreamError
        pending = state.pending_frame
        if pending is None or state.inference_active:
            raise OverloadedError
        state.pending_frame = None
        if len(self._inferences) >= self.max_inferences:
            state.break_continuity()
            raise OverloadedError

        state.inference_active = True
        generation = state.generation
        frames = [*state.frames]
        times_ms = [*state.times_ms, pending.capture_ms][-state.window_samples :]
        task = asyncio.create_task(
            asyncio.to_thread(
                self._infer, state, pending, frames, times_ms, state.needs_reset
            )
        )
        self._inferences.add(task)
        task.add_done_callback(self._inference_finished)
        try:
            frames, prediction = await asyncio.wait_for(
                asyncio.shield(task), timeout=self.inference_timeout_seconds
            )
        except TimeoutError:
            state.break_continuity()
            raise InferenceTimeoutError from None
        except Exception:
            state.break_continuity()
            raise
        finally:
            state.inference_active = False

        if self.streams.get(stream_id) is not state:
            raise StaleStreamError
        if state.generation != generation:
            raise FrameGapError
        if on_admitted is not None:
            on_admitted()
        state.frames = frames
        state.times_ms = times_ms
        state.needs_reset = False
        self._update_preview(state, prediction)

    @staticmethod
    def _infer(
        state: StreamState,
        pending: PendingFrame,
        frames: list[bytes],
        times_ms: list[float],
        reset_adapter: bool,
    ) -> tuple[list[bytes], Prediction | None]:
        """Decode a pending sample and evaluate the segment stream or complete frame window, then
        validate prediction metadata.

        :param state: Stream state carrying the model and sample limits.
        :param pending: Admitted sample containing capture time and a lazy JPEG loader.
        :param frames: Previously retained JPEG frames in capture order.
        :param times_ms: Capture timestamps for the current bounded sample window.
        :param reset_adapter: Whether to reset model-specific history before inference.
        :returns: Updated JPEG window and any resulting prediction.
        :raises InsufficientRateError: A full window falls below the adapter's minimum sample rate.
        :raises ValueError: The prediction fails validation or has a different model version.
        """
        jpeg = pending.load_jpeg()
        if state.segment_stream is not None:
            prediction = state.segment_stream.predict(
                jpeg, pending.capture_ms, reset=reset_adapter
            )
        else:
            adapter = cast(WindowModelAdapter, state.adapter)
            frames = [*frames, jpeg][-state.window_samples :]
            if reset_adapter:
                adapter.reset_stream(state.stream_id)
            if len(frames) < state.window_samples:
                return frames, None
            if state.required_sample_fps is not None and len(times_ms) > 1:
                span_ms = times_ms[-1] - times_ms[0]
                sample_fps = 1000 * (len(times_ms) - 1) / span_ms
                if sample_fps + 1e-9 < state.required_sample_fps:
                    raise InsufficientRateError
            prediction = adapter.predict(frames, times_ms)

        if prediction is None:
            return frames, None
        prediction = validate_prediction(prediction)
        if prediction.model_version != state.adapter.model_version:
            raise ValueError("Recognition returned evidence for a different model")
        return frames, prediction

    def _inference_finished(self, task: asyncio.Task) -> None:
        """Release an inference slot and retrieve any unhandled task exception.

        :param task: Completed worker task to discard from the active set.
        """
        self._inferences.discard(task)
        if not task.cancelled():
            task.exception()

    def _stream_closed(self, task: asyncio.Task) -> None:
        """Remove a finished cleanup task and log any failure type.

        :param task: Completed stream closure task.
        """
        self._stream_closures.discard(task)
        if not task.cancelled() and (error := task.exception()) is not None:
            logger.warning(
                "Recognition stream cleanup failed (%s)", type(error).__name__
            )

    def _update_preview(
        self, state: StreamState, prediction: Prediction | None
    ) -> None:
        """Refresh the preview and its deadline from segment or stability-gated evidence.

        :param state: Current stream state to mutate.
        :param prediction: New model evidence, or None when no prediction was produced.
        """
        if state.segment_stream is not None:
            if prediction is None:
                return
            if not prediction.usable or prediction.neutral:
                state.clear_preview()
                return
            state.candidate_id = new_uuid()
            state.preview = prediction
            state.preview_deadline = self.clock.deadline(self.candidate_ttl_seconds)
            return

        previous = self._current_preview(state)
        eligible = state.gate.update(prediction)
        if (
            prediction is None
            or not prediction.usable
            or prediction.neutral
            or state.gate.blocks_label(prediction.label_id)
        ):
            state.clear_preview()
            return
        if previous is None or previous.label_id != prediction.label_id:
            state.candidate_id = new_uuid()
        state.preview = eligible or prediction
        state.preview_deadline = self.clock.deadline(self.candidate_ttl_seconds)

    def _current_preview(self, state: StreamState) -> Prediction | None:
        """Read the current preview and clear it if its deadline has passed.

        :param state: State holding the stream's preview and deadline.
        :returns: Fresh prediction or None if absent or expired.
        """
        if self.clock.expired(state.preview_deadline):
            state.clear_preview()
        return state.preview

    def candidate_view(self, stream_id: str) -> dict | None:
        """Project fresh stream evidence into the public preview fields.

        :param stream_id: Stream ID to look up.
        :returns: Candidate mapping with labels, eligibility, model version, and remaining lifetime,
            or None.
        """
        state = self.streams.get(stream_id)
        if state is None:
            return None
        preview = self._current_preview(state)
        if preview is None:
            return None
        eligible = (
            state.segment_stream is not None
            or state.gate.eligible_candidate() is not None
        )
        return {
            "candidate_id": state.candidate_id,
            "stream_id": stream_id,
            "mode": state.mode,
            "label_id": preview.label_id,
            "text": preview.text,
            "english": english_for_label(preview.label_id),
            "score": preview.score,
            "stable": eligible,
            "eligible": eligible,
            "expires_in_ms": max(
                0,
                math.ceil((state.preview_deadline - self.clock.now_monotonic()) * 1000),
            ),
            "model_version": preview.model_version,
        }

    def current_candidate(self, stream_id: str) -> tuple[str, Prediction] | None:
        """Find the current fresh candidate that can be manually confirmed.

        :param stream_id: ID of the capture stream.
        :returns: Pair of candidate ID and prediction, or None when unavailable.
        """
        state = self.streams.get(stream_id)
        if state is None:
            return None
        preview = self._current_preview(state)
        if preview is None:
            return None
        eligible = (
            preview
            if state.segment_stream is not None
            else state.gate.eligible_candidate()
        )
        if eligible is None or state.candidate_id is None:
            return None
        return state.candidate_id, eligible

    def commit_candidate(
        self,
        stream_id: str,
        candidate_id: str,
        operation: Callable[[Prediction], Result],
    ) -> Result:
        """Apply a mutation to a fresh matching candidate and consume its preview only after success.

        :param stream_id: ID of the active stream.
        :param candidate_id: ID of the eligible prediction to commit.
        :param operation: Callable that accepts the validated prediction and returns its mutation
            result.
        :returns: Result returned by the mutation callback.
        :raises StaleStreamError: The stream no longer exists.
        :raises CandidateUnavailableError: The candidate no longer matches eligible stream evidence.
        """
        state = self.streams.get(stream_id)
        if state is None:
            raise StaleStreamError
        current = self.current_candidate(stream_id)
        if current is None or current[0] != candidate_id:
            raise CandidateUnavailableError
        result = operation(current[1])
        if state.segment_stream is None:
            state.gate.lock_segment()
        state.clear_preview()
        return result

    def consume_candidate(self, stream_id: str, candidate_id: str) -> Prediction:
        """Consume a matching candidate for a caller that only needs its prediction.

        :param stream_id: ID of the active stream.
        :param candidate_id: ID of the candidate to consume.
        :returns: Prediction that was removed from the preview.
        """
        return self.commit_candidate(
            # Return the eligible Prediction unchanged after commit validates it.
            stream_id, candidate_id, lambda prediction: prediction
        )
