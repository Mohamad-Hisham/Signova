import asyncio
import threading

import pytest

from app.models.base import Prediction
from app.services.recognition import (
    CandidateUnavailableError,
    FrameGapError,
    InferenceTimeoutError,
    InsufficientRateError,
    OverloadedError,
    RateLimitError,
    RecognitionService,
    StaleFrameError,
    StaleStreamError,
)
from app.utilities.time import Clock


class TestTime:
    __test__ = False

    def __init__(self):
        """Initialize a manually advanced test clock starting at ten seconds."""
        self.now = 10.0
        # Return the fixture's current test timestamp to the Clock.
        self.clock = Clock(lambda: self.now)

    def advance(self, seconds):
        """Advance the simulated monotonic clock used by recognition calls.

        :param seconds: Number of seconds to add.
        """
        self.now += seconds


class StubAdapter:
    mode = "alphabet"
    model_version = "unit-test-v1"

    def __init__(self, *, window_samples=1, required_sample_fps=None):
        """Create a configurable fixed-output alphabet test adapter and record calls.

        :param window_samples: Number of frames required before classification.
        :param required_sample_fps: Optional minimum frame sampling rate.
        """
        self.window_samples = window_samples
        self.required_sample_fps = required_sample_fps
        self.prediction = Prediction(
            "alef", "أ", 0.95, False, True, model_version=self.model_version
        )
        self.windows = []
        self.resets = []

    def reset_stream(self, stream_id):
        """Record that a stream reset was requested by the recognition service.

        :param stream_id: ID of the stream being reset.
        """
        self.resets.append(stream_id)

    def predict(self, frames, times_ms):
        """Capture inference inputs for assertions and return the current test evidence.

        :param frames: JPEG frames in the model window.
        :param times_ms: Capture timestamps in milliseconds.
        :returns: Configured synthetic prediction.
        """
        self.windows.append((frames, times_ms))
        return self.prediction


async def process(service, stream, seq, capture_ms, payload=b"sample", max_fps=10):
    """Admit and process one synthetic frame through the recognition service.

    :param service: Service under test.
    :param stream: Stream state to use.
    :param seq: Frame sequence number.
    :param capture_ms: Sample capture timestamp in milliseconds.
    :param payload: Fixture bytes supplied when the frame is loaded.
    :param max_fps: Maximum admitted frames per second.
    """
    service.admit_frame(
        # Return the captured fixture frame bytes when the recognition service requests them.
        stream.stream_id, seq, capture_ms, lambda: payload, max_fps=max_fps
    )
    await service.process_admitted_frame(stream.stream_id)


@pytest.mark.asyncio
async def test_preview_stability_confirmation_and_release():
    """Verify that previews become eligible only after stability, failed commits preserve the
    candidate, and release rearms recognition.
    """
    time = TestTime()
    adapter = StubAdapter()
    service = RecognitionService(time.clock, {"word": adapter})
    stream_id = None
    for seq in range(1, 5):
        if seq == 1:
            stream = service.start_stream("word")
            stream_id = stream.stream_id
        await process(service, stream, seq, seq * 110)
        candidate = service.candidate_view(stream_id)
        if seq == 1:
            candidate_id = candidate["candidate_id"]
        assert candidate["candidate_id"] == candidate_id
        assert candidate["eligible"] == (seq == 4)
        assert candidate["stable"] == (seq == 4)
        time.advance(0.11)

    def fail_append(prediction):
        """Simulate a failed transcript write after validating the predicted text.

        :param prediction: Fresh prediction offered by the candidate service.
        :raises RuntimeError: The synthetic write failure.
        """
        assert prediction.text == "أ"
        raise RuntimeError("write failed")

    with pytest.raises(RuntimeError, match="write failed"):
        service.commit_candidate(stream_id, candidate_id, fail_append)
    assert service.current_candidate(stream_id)[0] == candidate_id
    assert (
        service.commit_candidate(
            # Return the candidate prediction's label ID as the successful test mutation result.
            stream_id, candidate_id, lambda prediction: prediction.label_id
        )
        == "alef"
    )
    with pytest.raises(CandidateUnavailableError):
        service.consume_candidate(stream_id, candidate_id)

    # Rejected inputs and switching directly to another label cannot release a commit.
    adapter.prediction = Prediction(
        None, None, 0.0, False, False, model_version=adapter.model_version
    )
    await process(service, stream, 5, 550)
    time.advance(0.11)
    adapter.prediction = Prediction(
        "baa", "ب", 0.97, False, True, model_version=adapter.model_version
    )
    await process(service, stream, 6, 660)
    assert service.candidate_view(stream_id) is None
    time.advance(0.11)

    # Evaluated neutral evidence is deliberately separate from unusable predictions.
    adapter.prediction = Prediction(
        None, None, 0.99, True, False, model_version=adapter.model_version
    )
    for seq in range(7, 11):
        await process(service, stream, seq, seq * 110)
        assert service.candidate_view(stream_id) is None
        time.advance(0.11)

    adapter.prediction = Prediction(
        "alef", "أ", 0.95, False, True, model_version=adapter.model_version
    )
    time.advance(0.11)
    await process(service, stream, 11, 1210)
    assert service.candidate_view(stream_id)["candidate_id"] != candidate_id


@pytest.mark.asyncio
async def test_alphabet_continues_after_confirm_and_rearms_repeats_on_release():
    """Verify that alphabet capture can confirm a different stable letter and that repeats require
    deliberate release.
    """
    time = TestTime()
    adapter = StubAdapter()
    service = RecognitionService(time.clock, {"alphabet": adapter})
    stream = service.start_stream("alphabet")
    alef = adapter.prediction
    baa = Prediction("baa", "ب", 0.97, False, True, model_version=adapter.model_version)
    no_hand = Prediction(
        None, None, 0.0, False, False, "no_hand", adapter.model_version
    )
    uncertain = Prediction(
        None, None, 0.64, False, False, "uncertain", adapter.model_version
    )
    seq = 0

    async def observe(prediction, frames=4):
        """Set the stub prediction, feed controlled samples at 110 ms intervals, and read the resulting
        preview.

        :param prediction: Evidence produced by each synthetic frame.
        :param frames: Number of observations to send.
        :returns: Latest public candidate view or None.
        """
        nonlocal seq
        adapter.prediction = prediction
        for _ in range(frames):
            seq += 1
            await process(service, stream, seq, seq * 110)
            time.advance(0.11)
        return service.candidate_view(stream.stream_id)

    first = await observe(alef)
    assert first["eligible"]
    service.consume_candidate(stream.stream_id, first["candidate_id"])
    assert await observe(alef) is None

    brief_change = await observe(baa, frames=1)
    assert brief_change is not None
    assert brief_change["label_id"] == "baa" and not brief_change["eligible"]
    assert await observe(alef) is None
    second = await observe(baa)
    assert second["eligible"] and second["candidate_id"] != first["candidate_id"]
    service.consume_candidate(stream.stream_id, second["candidate_id"])

    await observe(no_hand, frames=2)
    await observe(uncertain)
    await observe(no_hand, frames=2)
    assert await observe(baa) is None
    await observe(no_hand)
    repeated = await observe(baa)
    assert repeated["eligible"] and repeated["candidate_id"] != second["candidate_id"]
    assert service.consume_candidate(stream.stream_id, repeated["candidate_id"]) == baa


@pytest.mark.asyncio
async def test_temporal_window_counts_and_enforces_sampling_rate():
    """Verify that a temporal adapter requires a complete window and rejects samples below its
    configured rate.
    """
    time = TestTime()
    adapter = StubAdapter(window_samples=3, required_sample_fps=5)
    service = RecognitionService(time.clock, {"word": adapter})
    stream = service.start_stream("word")
    for seq in range(1, 5):
        await process(service, stream, seq, seq * 100, bytes([seq]))
        time.advance(0.10)
    assert adapter.windows == [
        ([b"\x01", b"\x02", b"\x03"], [100, 200, 300]),
        ([b"\x02", b"\x03", b"\x04"], [200, 300, 400]),
    ]
    assert adapter.resets == [stream.stream_id]

    too_slow = service.start_stream("word")
    await process(service, too_slow, 1, 100)
    time.advance(0.25)
    await process(service, too_slow, 2, 350)
    time.advance(0.25)
    with pytest.raises(InsufficientRateError):
        await process(service, too_slow, 3, 600)
    assert not too_slow.frames
    assert len(adapter.windows) == 2


@pytest.mark.asyncio
async def test_stream_sequence_rate_gap_and_candidate_timeout():
    """Verify sequence checks, frame rate limits, continuity resets, and candidate expiry on an
    advancing clock.
    """
    time = TestTime()
    adapter = StubAdapter()
    service = RecognitionService(
        time.clock, {"alphabet": adapter}, minimum_observations=1, stability_seconds=0
    )
    stream = service.start_stream("alphabet")
    await process(service, stream, 1, 100, max_fps=1)
    candidate_id = service.candidate_view(stream.stream_id)["candidate_id"]
    with pytest.raises(StaleFrameError):
        await process(service, stream, 1, 100, max_fps=1)
    assert service.current_candidate(stream.stream_id) is None
    with pytest.raises(RateLimitError):
        await process(service, stream, 2, 200, max_fps=1)
    time.advance(1.1)
    with pytest.raises(FrameGapError):
        await process(service, stream, 3, 1300, max_fps=1)
    time.advance(0.1)
    await process(service, stream, 4, 1400, max_fps=1)
    replacement = service.candidate_view(stream.stream_id)["candidate_id"]
    assert replacement != candidate_id

    time.advance(2.1)
    assert service.candidate_view(stream.stream_id) is None
    assert service.current_candidate(stream.stream_id) is None
    service.invalidate_stream(stream.stream_id)
    with pytest.raises(StaleStreamError):
        await process(service, stream, 5, 1500)
    assert stream.frames == []


@pytest.mark.asyncio
async def test_inference_timeout_keeps_native_slot_until_completion():
    """Verify that a timed-out inference retains its process-wide worker slot until the native call
    completes.
    """
    clock = Clock()
    adapter = StubAdapter()
    service = RecognitionService(
        clock, {"alphabet": adapter}, inference_timeout_seconds=0.10, max_inferences=1
    )
    started = threading.Event()
    release = threading.Event()
    old_predict = adapter.predict

    def slow_prediction(frames, times_ms):
        """Hold a synthetic inference thread to exercise service timeout and worker limits.

        :param frames: Frames the service sends to the adapter.
        :param times_ms: Capture timestamps paired with the frames.
        :returns: Original adapter prediction when the call resumes.
        """
        started.set()
        release.wait(1)
        return old_predict(frames, times_ms)

    adapter.predict = slow_prediction
    first = service.start_stream("alphabet")
    second = service.start_stream("alphabet")
    try:
        with pytest.raises(InferenceTimeoutError):
            await process(service, first, 1, 100)
        assert started.is_set()
        assert not release.is_set()
        with pytest.raises(OverloadedError):
            await process(service, second, 1, 100)
        assert service.candidate_view(first.stream_id) is None
    finally:
        release.set()
        await asyncio.wait_for(service.shutdown(), timeout=2)
    assert not service.streams
    assert len(adapter.windows) == 1


@pytest.mark.asyncio
async def test_late_result_is_discarded_when_stream_is_replaced():
    """Verify that a worker result arriving after a stream is replaced cannot affect the new stream."""
    adapter = StubAdapter()
    service = RecognitionService(Clock(), {"alphabet": adapter})
    started = threading.Event()
    release = threading.Event()

    def prediction_after_release(frames, times_ms):
        """Return the stub prediction after the test invalidates its originating stream.

        :param frames: Original frame window supplied to the worker.
        :param times_ms: Capture timestamps supplied to the worker.
        :returns: The fixed adapter prediction.
        """
        started.set()
        release.wait(1)
        return adapter.prediction

    adapter.predict = prediction_after_release
    stream = service.start_stream("alphabet")
    task = asyncio.create_task(process(service, stream, 1, 100))
    try:
        assert await asyncio.to_thread(started.wait, 1)
        service.invalidate_stream(stream.stream_id)
        replacement = service.start_stream("alphabet")
    finally:
        release.set()
    with pytest.raises(StaleStreamError):
        await task
    assert service.candidate_view(stream.stream_id) is None
    assert service.candidate_view(replacement.stream_id) is None
    assert not stream.frames
