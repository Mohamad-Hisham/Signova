import asyncio
import base64
import json
import threading
from contextlib import asynccontextmanager
from io import BytesIO
from uuid import uuid4

import pytest
from anyio import CancelScope
from httpx import ASGITransport, AsyncClient
from PIL import Image

from app.config import LOCAL_ALPHABET_CHECKPOINT, LOCAL_ALPHABET_HAND_MODEL, Settings
from app.main import create_app
from app.models.base import Prediction
from app.schemas.common import Candidate
from app.schemas.events import ServerEnvelope
from app.utilities.time import Clock

ORIGIN = "http://localhost:5173"


class LiveTestSocket:
    def __init__(self, app, session_id, origin=ORIGIN):
        """Configure an in-process WebSocket client with two queues for ASGI events.

        :param app: Application to call in the test.
        :param session_id: Session UUID to use in the route.
        :param origin: Optional Origin header value. Pass None to omit the header.
        """
        self.app = app
        self.path = f"/api/v1/ws/sessions/{session_id}"
        self.origin = origin
        self.to_server = asyncio.Queue()
        self.from_server = asyncio.Queue()

    async def __aenter__(self):
        """Start the application's socket task and send its initial ASGI connect event.

        :returns: This test socket, ready to exchange messages.
        """
        headers = [] if self.origin is None else [(b"origin", self.origin.encode())]
        scope = {
            "type": "websocket",
            "asgi": {"version": "3.0", "spec_version": "2.4"},
            "scheme": "ws",
            "path": self.path,
            "raw_path": self.path.encode(),
            "root_path": "",
            "query_string": b"",
            "headers": headers,
            "server": ("testserver", 80),
            "client": ("testclient", 12345),
            "subprotocols": [],
        }
        self.task = asyncio.create_task(self.run(scope))
        await self.to_server.put({"type": "websocket.connect"})
        return self

    async def run(self, scope):
        """Run the test application with queue-backed receive and send and expose a cancellable scope.

        :param scope: ASGI WebSocket scope constructed for the test connection.
        """
        with CancelScope() as cancel_scope:
            self.cancel_scope = cancel_scope
            await self.app(scope, self.to_server.get, self.from_server.put)

    async def __aexit__(self, _error_type, _error, _traceback):
        """Simulate disconnect if needed and wait for the application task to stop.

        :param _error_type: Exception type passed by the context manager, unused.
        :param _error: Exception object passed by the context manager, unused.
        :param _traceback: Exception traceback passed by the context manager, unused.
        """
        if not self.task.done():
            await self.to_server.put({"type": "websocket.disconnect", "code": 1000})
        await asyncio.wait_for(self.task, timeout=3)

    async def send(self, value):
        """Send a JSON-encoded WebSocket message with the protocol version added.

        :param value: Live message fields such as type and its payload.
        """
        await self.send_raw(text=json.dumps({"protocol_version": 1, **value}))

    async def send_raw(self, **payload):
        """Inject a raw ASGI WebSocket receive frame for protocol validation tests.

        :param payload: Keyword fields for the payload, typically text or bytes.
        """
        await self.to_server.put({"type": "websocket.receive", **payload})

    async def receive(self):
        """Read the next event sent by the test application with a three-second timeout.

        :returns: ASGI message mapping.
        """
        return await asyncio.wait_for(self.from_server.get(), timeout=3)

    async def expect_accept(self):
        """Assert that the application's next WebSocket response accepts the connection."""
        assert (await self.receive())["type"] == "websocket.accept"

    async def event(self, event_type):
        """Read and validate the next live envelope, including its event type and session ID.

        :param event_type: Expected event type string.
        :returns: Validated ServerEnvelope.
        """
        output = await self.receive()
        assert output["type"] == "websocket.send"
        event = ServerEnvelope.model_validate_json(output["text"])
        assert event.type == event_type
        assert event.session_id == self.path.rsplit("/", 1)[-1]
        return event

    async def expect_close(self, code):
        """Read the next ASGI socket event and assert that it closes with the expected status.

        :param code: Expected WebSocket close code.
        """
        message = await self.receive()
        assert message["type"] == "websocket.close"
        assert message["code"] == code


class StaticAdapter:
    window_samples = 1
    required_sample_fps = None

    def __init__(self, mode, label_id, text):
        """Create a static recognition adapter and record inputs observed by its predictor.

        :param mode: Recognition mode used for the stub and its version.
        :param label_id: Public label identifier used in the fixed prediction.
        :param text: Public text used in the fixed prediction.
        """
        self.mode = mode
        self.model_version = f"{mode}-socket-test"
        self.prediction = Prediction(
            label_id, text, 0.97, False, True, model_version=self.model_version
        )
        self.samples = []

    def reset_stream(self, stream_id):
        """Accept a test stream reset without changing the static prediction.

        :param stream_id: Stream ID being reset.
        """
        pass

    def predict(self, frames, times_ms):
        """Record the received frame window and return the configured evidence.

        :param frames: Sample frames provided to the adapter.
        :param times_ms: Capture timestamps corresponding to frames, in milliseconds.
        :returns: Fixed prediction for this static adapter.
        """
        self.samples.append((frames, times_ms))
        return self.prediction


class ScriptedWordStream:
    def __init__(self, prediction):
        """Configure a scripted word stream that completes on each third observation.

        :param prediction: Prediction to return when the scripted segment completes.
        """
        self.prediction = prediction
        self.calls = []
        self.sample_count = 0
        self.closed = threading.Event()

    def predict(self, jpeg, capture_ms, *, reset=False):
        """Record a sample and simulate a completed sign every three frames, restarting the count on
        reset.

        :param jpeg: JPEG frame bytes to validate and observe.
        :param capture_ms: Capture time in milliseconds to record.
        :param reset: Whether to discard the current sample count before observing.
        :returns: Configured prediction on segment completion, otherwise None.
        """
        assert jpeg.startswith(b"\xff\xd8")
        self.calls.append((capture_ms, reset))
        if reset:
            self.sample_count = 0
        self.sample_count += 1
        if self.sample_count % 3 == 0:
            return self.prediction
        return None

    def close(self):
        """Signal that the test stream was closed so a test can wait for cleanup."""
        self.closed.set()


class SegmentedWordAdapter:
    mode = "word"
    model_version = "word-segment-test"
    window_samples = 1
    required_sample_fps = None
    confirmation_policy = "manual"
    labels = ({"label_id": "hospital", "text": "مستشفى", "kind": "word"},)

    def __init__(self):
        """Initialize an empty list of opened scripted streams for assertions."""
        self.streams = []

    def open_stream(self):
        """Open and record a new scripted hospital-sign stream.

        :returns: Fresh scripted word stream with its own observation count and close flag.
        """
        stream = ScriptedWordStream(
            Prediction(
                "hospital",
                "مستشفى",
                0.74,
                False,
                True,
                model_version=self.model_version,
            )
        )
        self.streams.append(stream)
        return stream


@pytest.fixture
def app_and_time():
    """Provide a scriptable test clock and app with fixed alphabet and word predictions.

    :returns: Pair of the FastAPI app and a one-element list holding the current monotonic time.
    """
    now = [10.0]
    # Read the current test time from the mutable one-element list.
    app = create_app(Settings(), clock=Clock(lambda: now[0]), load_models=False)
    app.state.adapter_registry.register(
        "alphabet", StaticAdapter("alphabet", "alef", "أ")
    )
    app.state.adapter_registry.register("word", StaticAdapter("word", "water", "ماء"))
    return app, now


@pytest.fixture
def segmented_word_app(app_and_time):
    """Replace the static word adapter with a stream that emits completed segments.

    :param app_and_time: Test application and controllable clock fixture.
    :returns: Tuple of the test app, its mutable clock value, and the segmented adapter.
    """
    app, now = app_and_time
    registry = app.state.adapter_registry
    registry.unregister("word")
    adapter = SegmentedWordAdapter()
    registry.register("word", adapter)
    return app, now, adapter


@pytest.fixture
def jpeg_data():
    """Encode a synthetic camera image for the live transport tests.

    :returns: Base64 string containing an 8 by 6 pixel RGB JPEG.
    """
    with BytesIO() as buffer:
        Image.new("RGB", (8, 6), color=(30, 40, 50)).save(buffer, format="JPEG")
        return base64.b64encode(buffer.getvalue()).decode()


@asynccontextmanager
async def client_and_session(app, mode="alphabet"):
    """Create a paused authenticated test session and manage its in-process REST client.

    :param app: App serving the session routes.
    :param mode: Recognition mode for the new session.
    :returns: Yields the REST client, session UUID, and bearer capability.
    """
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post("/api/v1/sessions", json={"mode": mode})
        assert response.status_code == 201
        body = response.json()
        yield client, body["session"]["session_id"], body["session_token"]


def authorization(token):
    """Prepare the REST Authorization header for a session.

    :param token: Raw session capability from the creation response.
    :returns: Dictionary with one bearer header.
    """
    return {"Authorization": f"Bearer {token}"}


async def live_auth(socket, token):
    """Accept the connection, send protocol authentication, and validate the initial server event.

    :param socket: In-process WebSocket client.
    :param token: Session capability to send in the first live message.
    :returns: Validated session.ready event.
    """
    await socket.expect_accept()
    await socket.send({"type": "auth", "session_token": token})
    return await socket.event("session.ready")


async def post_command(client, session_id, token, operation, fields):
    """Send an idempotent REST session command and assert success.

    :param client: In-process REST client.
    :param session_id: Target session UUID.
    :param token: Session bearer capability.
    :param operation: Route suffix for the operation.
    :param fields: JSON request fields.
    :returns: Parsed HTTP 200 response mapping.
    """
    response = await client.post(
        f"/api/v1/sessions/{session_id}/{operation}",
        json=fields,
        headers={**authorization(token), "Idempotency-Key": str(uuid4())},
    )
    assert response.status_code == 200, response.text
    return response.json()


async def start_capture(
    client, session_id, token, socket, *, state_version=0, revision=0
):
    """Start capture and verify a corresponding live event reports the new stream.

    :param client: In-process REST client.
    :param session_id: Session UUID.
    :param token: Session bearer capability.
    :param socket: Authenticated test socket.
    :param state_version: Expected session state version.
    :param revision: Expected transcript revision.
    :returns: Session snapshot after capture starts.
    """
    body = await post_command(
        client,
        session_id,
        token,
        "capture",
        {
            "action": "start",
            "expected_revision": revision,
            "expected_state_version": state_version,
        },
    )
    state = await socket.event("session.state")
    assert state.data["reason"] == "start"
    assert state.data["session"]["stream_id"] == body["session"]["stream_id"]
    return body["session"]


def frame_message(stream_id, seq, jpeg_data, *, width=8, height=6):
    """Construct an unmirrored frame message for the live tests.

    :param stream_id: ID of the capture stream.
    :param seq: Frame sequence used to derive capture time at 110 ms intervals.
    :param jpeg_data: Base64 JPEG payload.
    :param width: Declared image width in pixels.
    :param height: Declared image height in pixels.
    :returns: Frame payload ready for sending through LiveTestSocket.
    """
    return {
        "type": "frame",
        "stream_id": stream_id,
        "frame_seq": seq,
        "capture_ms": seq * 110,
        "width": width,
        "height": height,
        "mirrored": False,
        "image_b64": jpeg_data,
    }


@pytest.mark.asyncio
async def test_real_alphabet_adapter_serves_the_live_api(jpeg_data, tmp_path):
    """Run native alphabet inference through the live API and verify confirmation and cleanup with
    local model assets.

    :param jpeg_data: Synthetic JPEG fixture.
    :param tmp_path: Temporary directory for unavailable or isolated model assets.
    """
    if (
        not LOCAL_ALPHABET_CHECKPOINT.is_file()
        or not LOCAL_ALPHABET_HAND_MODEL.is_file()
    ):
        pytest.skip("local alphabet assets are required")
    pytest.importorskip("torch")
    pytest.importorskip("torchvision")
    pytest.importorskip("mediapipe")
    app = create_app(
        Settings(
            _env_file=None,
            required_modes=("alphabet",),
            alphabet_checkpoint=LOCAL_ALPHABET_CHECKPOINT,
            alphabet_hand_model=LOCAL_ALPHABET_HAND_MODEL,
            word_checkpoint=tmp_path / "absent.pt",
        )
    )

    async with (
        app.router.lifespan_context(app),
        client_and_session(app) as (client, sid, token),
    ):
        ready = await client.get("/api/v1/health/ready")
        assert ready.status_code == 200
        assert ready.json()["modes"] == {"alphabet": True, "word": False}
        vocabulary = await client.get("/api/v1/vocabulary?mode=alphabet")
        assert vocabulary.status_code == 200
        labels = vocabulary.json()
        assert len(labels["labels"]) == 31

        async with LiveTestSocket(app, sid) as socket:
            authenticated = await live_auth(socket, token)
            assert (
                authenticated.data["session"]["model_version"]
                == labels["model_version"]
            )
            session = await start_capture(client, sid, token, socket)
            stream_id = session["stream_id"]
            switch = await client.post(
                f"/api/v1/sessions/{sid}/mode",
                headers={**authorization(token), "Idempotency-Key": str(uuid4())},
                json={
                    "mode": "word",
                    "expected_revision": 0,
                    "expected_state_version": session["state_version"],
                },
            )
            assert switch.status_code == 503
            assert switch.json()["error"]["code"] == "MODEL_UNAVAILABLE"
            await socket.send(frame_message(stream_id, 1, jpeg_data))
            ack = await socket.event("frame.ack")
            assert (ack.data["outcome"], ack.data["stream_id"]) == (
                "processed",
                stream_id,
            )
            preview = await socket.event("candidate.updated")
            assert preview.data["candidate"] is None

            ended = await post_command(
                client, sid, token, "end", {"expected_revision": 0}
            )
            assert ended["session"]["status"] == "ended"
            await socket.event("session.ended")
            await socket.expect_close(1000)
        deleted = await client.delete(
            f"/api/v1/sessions/{sid}", headers=authorization(token)
        )
        assert deleted.status_code == 204
    assert app.state.adapter_registry.readiness() == {"alphabet": False, "word": False}


async def make_candidate(socket, stream_id, jpeg_data, now):
    """Feed four observations to the live stream and verify preview identity, order, and eligibility.

    :param socket: Authenticated test socket.
    :param stream_id: ID of the active capture stream.
    :param jpeg_data: Base64 fixture JPEG.
    :param now: Mutable test clock list advanced after each sample.
    :returns: Eligible candidate from the fourth processed frame.
    """
    previous_id = None
    for seq in range(1, 5):
        await socket.send(frame_message(stream_id, seq, jpeg_data))
        ack = await socket.event("frame.ack")
        assert ack.data["outcome"] == "processed"
        assert ack.data["frame_seq"] == seq
        assert ack.data["stream_id"] == stream_id
        event = await socket.event("candidate.updated")
        candidate = Candidate.model_validate(event.data["candidate"])
        assert event.event_seq > ack.event_seq
        assert candidate.eligible == (seq == 4)
        if previous_id is not None:
            assert candidate.candidate_id == previous_id
        previous_id = candidate.candidate_id
        now[0] += 0.11
    return candidate


async def confirm(client, session_id, token, socket, candidate, revision):
    """Confirm a candidate and verify the REST and live transcript snapshots agree and the preview
    clears.

    :param client: In-process REST client.
    :param session_id: Target session UUID.
    :param token: Session bearer capability.
    :param socket: Authenticated test socket receiving the two events.
    :param candidate: Validated candidate to confirm.
    :param revision: Expected transcript revision before confirmation.
    :returns: Confirmation response with the new snapshot and item ID.
    """
    body = await post_command(
        client,
        session_id,
        token,
        "confirm",
        {
            "expected_revision": revision,
            "stream_id": candidate.stream_id,
            "candidate_id": candidate.candidate_id,
        },
    )
    assert body["session"]["transcript"]["revision"] == revision + 1
    event = await socket.event("transcript.updated")
    assert event.data["cause"] == "commit"
    assert event.data["committed_item_id"] == body["item_id"]
    assert event.data["session"]["transcript"] == body["session"]["transcript"]
    cleared = await socket.event("candidate.updated")
    assert cleared.data == {"candidate": None}
    return body


@pytest.mark.asyncio
async def test_completed_word_segments_can_be_confirmed_twice_and_switch_modes(
    segmented_word_app, jpeg_data
):
    """Verify that successive completed word segments can each be confirmed and survive switching
    modes.

    :param segmented_word_app: App, test clock, and segmented word adapter fixture.
    :param jpeg_data: Base64 JPEG camera sample.
    """
    app, now, adapter = segmented_word_app

    async with (
        client_and_session(app, "word") as (client, sid, token),
        LiveTestSocket(app, sid) as socket,
    ):
        await live_auth(socket, token)
        session = await start_capture(client, sid, token, socket)
        stream_id = session["stream_id"]

        async def send_frame(seq, *, stream=stream_id, reason=None):
            """Send a frame with a controlled inter-arrival time and verify its acknowledgment.

            :param seq: Sequence number of the frame.
            :param stream: Stream ID to send, defaulting to the original stream.
            :param reason: Expected discard reason, or None for successful processing.
            :returns: Candidate payload from the server, or None for a stale stream or empty
                preview.
            """
            now[0] += 0.11
            await socket.send(frame_message(stream, seq, jpeg_data))
            ack = await socket.event("frame.ack")
            assert ack.data["stream_id"] == stream
            assert ack.data["frame_seq"] == seq
            assert ack.data["reason"] == reason
            if reason == "stale_stream":
                return None
            event = await socket.event("candidate.updated")
            return event.data["candidate"]

        for seq in (1, 2):
            assert await send_frame(seq) is None
        first = Candidate.model_validate(await send_frame(3))
        assert first.eligible and first.stable
        assert (first.text, first.model_version) == ("مستشفى", adapter.model_version)
        preview = Candidate.model_validate(await send_frame(4))
        assert preview.candidate_id == first.candidate_id
        assert preview.expires_in_ms < first.expires_in_ms

        committed = await confirm(client, sid, token, socket, first, 0)
        assert committed["session"]["transcript"]["text"] == "مستشفى"
        assert await send_frame(5) is None
        second = Candidate.model_validate(await send_frame(6))
        assert second.eligible and second.stable
        assert second.candidate_id != first.candidate_id
        committed = await confirm(client, sid, token, socket, second, 1)
        transcript = committed["session"]["transcript"]
        assert transcript["text"] == "مستشفى مستشفى"
        assert [item["kind"] for item in transcript["items"]] == ["word", "word"]

        switched = await post_command(
            client,
            sid,
            token,
            "mode",
            {"mode": "alphabet", "expected_revision": 2, "expected_state_version": 1},
        )
        assert (await socket.event("session.state")).data["reason"] == "mode_changed"
        assert switched["session"]["transcript"] == transcript
        assert await asyncio.to_thread(adapter.streams[0].closed.wait, 1)

        returned = await post_command(
            client,
            sid,
            token,
            "mode",
            {"mode": "word", "expected_revision": 2, "expected_state_version": 2},
        )
        assert (await socket.event("session.state")).data["reason"] == "mode_changed"
        fresh_stream = returned["session"]["stream_id"]
        assert fresh_stream != stream_id
        assert await send_frame(7, reason="stale_stream") is None
        assert await send_frame(1, stream=fresh_stream) is None
        assert len(adapter.streams) == 2
        assert adapter.streams[1].calls == [(110, True)]


@pytest.mark.asyncio
async def test_word_capture_gap_clears_preview_and_resets_the_next_sample(
    segmented_word_app, jpeg_data
):
    """Verify that a frame gap clears word evidence and forces reset before the next sample.

    :param segmented_word_app: App, clock, and scripted segment stream fixture.
    :param jpeg_data: Base64 JPEG camera sample.
    """
    app, now, adapter = segmented_word_app

    async with (
        client_and_session(app, "word") as (client, sid, token),
        LiveTestSocket(app, sid) as socket,
    ):
        await live_auth(socket, token)
        session = await start_capture(client, sid, token, socket)
        stream_id = session["stream_id"]
        for seq in (1, 2, 3):
            now[0] += 0.11
            await socket.send(frame_message(stream_id, seq, jpeg_data))
            assert (await socket.event("frame.ack")).data["outcome"] == "processed"
            candidate = (await socket.event("candidate.updated")).data["candidate"]
        assert candidate is not None

        now[0] += 0.6
        await socket.send({**frame_message(stream_id, 4, jpeg_data), "capture_ms": 930})
        assert (await socket.event("frame.ack")).data["reason"] == "gap_reset"
        assert (await socket.event("candidate.updated")).data["candidate"] is None

        for seq, capture_ms in ((5, 1040), (6, 1150), (7, 1260)):
            now[0] += 0.11
            await socket.send(
                {**frame_message(stream_id, seq, jpeg_data), "capture_ms": capture_ms}
            )
            assert (await socket.event("frame.ack")).data["outcome"] == "processed"
            preview = (await socket.event("candidate.updated")).data["candidate"]
            assert (preview is not None) == (seq == 7)
        assert adapter.streams[0].calls == [
            (110, True),
            (220, False),
            (330, False),
            (1040, True),
            (1150, False),
            (1260, False),
        ]
        assert preview["candidate_id"] != candidate["candidate_id"]


@pytest.mark.asyncio
async def test_live_session_switches_both_ways_and_keeps_transcript(
    app_and_time, jpeg_data
):
    """Verify that switching between live recognition modes replaces streams and retains the confirmed
    transcript.

    :param app_and_time: App and mutable test-time fixture with both adapters.
    :param jpeg_data: Base64 JPEG camera sample.
    """
    app, now = app_and_time
    async with (
        client_and_session(app) as (client, session_id, token),
        LiveTestSocket(app, session_id) as socket,
    ):
        ready = await live_auth(socket, token)
        assert ready.data["confirmation_policy"] == "manual"
        assert ready.data["session"]["status"] == "paused"
        assert ready.event_seq == 0

        capture = await start_capture(client, session_id, token, socket)
        first_stream = capture["stream_id"]
        letter = await make_candidate(socket, first_stream, jpeg_data, now)
        first = await confirm(client, session_id, token, socket, letter, 0)
        assert first["session"]["transcript"]["text"] == "أ"

        await socket.send(frame_message(first_stream, 5, jpeg_data))
        assert (await socket.event("frame.ack")).data["outcome"] == "processed"
        assert (await socket.event("candidate.updated")).data == {"candidate": None}

        switched = await post_command(
            client,
            session_id,
            token,
            "mode",
            {"mode": "word", "expected_revision": 1, "expected_state_version": 1},
        )
        state = await socket.event("session.state")
        word_session = switched["session"]
        assert state.data["reason"] == "mode_changed"
        assert (
            state.data["session"]["stream_id"]
            == word_session["stream_id"]
            != first_stream
        )
        assert word_session["session_id"] == session_id
        assert word_session["status"] == "capturing"
        assert word_session["transcript"] == first["session"]["transcript"]

        await socket.send(frame_message(first_stream, 6, jpeg_data))
        stale = await socket.event("frame.ack")
        assert stale.data["reason"] == "stale_stream"
        word = await make_candidate(socket, word_session["stream_id"], jpeg_data, now)
        second = await confirm(client, session_id, token, socket, word, 1)
        assert second["session"]["transcript"]["text"] == "أ ماء"

        returned = await post_command(
            client,
            session_id,
            token,
            "mode",
            {
                "mode": "alphabet",
                "expected_revision": 2,
                "expected_state_version": 2,
            },
        )
        assert (await socket.event("session.state")).data["reason"] == "mode_changed"
        assert returned["session"]["mode"] == "alphabet"
        assert returned["session"]["transcript"] == second["session"]["transcript"]

        ended = await post_command(
            client, session_id, token, "end", {"expected_revision": 2}
        )
        terminal = await socket.event("session.ended")
        assert terminal.data["session"]["status"] == "ended"
        assert terminal.data["session"]["transcript"] == ended["session"]["transcript"]
        await socket.expect_close(1000)


@pytest.mark.asyncio
async def test_mode_switch_discards_inflight_predictions(app_and_time, jpeg_data):
    """Verify that a result completing after a mode change is discarded as stale.

    :param app_and_time: App with stub adapters and controllable time.
    :param jpeg_data: Base64 JPEG camera sample.
    """
    app, _ = app_and_time
    alphabet = app.state.adapter_registry.get("alphabet")
    predict = alphabet.predict
    started = threading.Event()
    release = threading.Event()

    def predict_late(frames, times_ms):
        """Hold a test inference open until the mode switch can complete.

        :param frames: Frames passed to the adapter.
        :param times_ms: Capture times aligned with the frames.
        :returns: The original adapter's prediction after the test releases the worker.
        """
        started.set()
        release.wait(1)
        return predict(frames, times_ms)

    alphabet.predict = predict_late
    async with (
        client_and_session(app) as (client, session_id, token),
        LiveTestSocket(app, session_id) as socket,
    ):
        await live_auth(socket, token)
        capture = await start_capture(client, session_id, token, socket)
        await socket.send(frame_message(capture["stream_id"], 1, jpeg_data))
        try:
            assert await asyncio.to_thread(started.wait, 1)
            # Pings are handled while native model inference is blocked.
            await socket.send({"type": "ping", "nonce": "during-inference"})
            assert (await socket.event("pong")).data["nonce"] == "during-inference"
            switched = await post_command(
                client,
                session_id,
                token,
                "mode",
                {
                    "mode": "word",
                    "expected_revision": 0,
                    "expected_state_version": 1,
                },
            )
            assert (await socket.event("session.state")).data[
                "reason"
            ] == "mode_changed"
        finally:
            release.set()
        stale = await socket.event("frame.ack")
        assert stale.data["reason"] == "stale_stream"
        await socket.send(frame_message(switched["session"]["stream_id"], 1, jpeg_data))
        assert (await socket.event("frame.ack")).data["outcome"] == "processed"
        assert (await socket.event("candidate.updated")).data["candidate"][
            "mode"
        ] == "word"
        assert not switched["session"]["transcript"]["items"]


@pytest.mark.asyncio
async def test_capture_pause_and_reconnect_have_fresh_stream(app_and_time, jpeg_data):
    """Verify that pause and reconnect invalidate old capture and allow a fresh stream to start.

    :param app_and_time: App and controllable test time fixture.
    :param jpeg_data: Base64 JPEG camera sample.
    """
    app, _ = app_and_time
    async with client_and_session(app) as (client, session_id, token):
        async with LiveTestSocket(app, session_id) as socket:
            await live_auth(socket, token)
            capture = await start_capture(client, session_id, token, socket)
            paused = await post_command(
                client,
                session_id,
                token,
                "capture",
                {
                    "action": "pause",
                    "expected_revision": 0,
                    "expected_state_version": 1,
                },
            )
            assert (await socket.event("session.state")).data["reason"] == "pause"
            assert paused["session"]["stream_id"] is None
            await socket.send(frame_message(capture["stream_id"], 1, jpeg_data))
            assert (await socket.event("frame.ack")).data["reason"] == "paused"
            active = await start_capture(
                client, session_id, token, socket, state_version=2
            )
            assert active["stream_id"] != capture["stream_id"]
            await socket.send({"type": "ping", "nonce": "before-disconnect"})
            last_event = await socket.event("pong")
        read = await client.get(
            f"/api/v1/sessions/{session_id}", headers=authorization(token)
        )
        assert read.json()["session"]["status"] == "disconnected"
        assert read.json()["session"]["stream_id"] is None

        async with LiveTestSocket(app, session_id) as reconnected:
            ready = await live_auth(reconnected, token)
            assert ready.event_seq > last_event.event_seq
            assert ready.data["session"]["status"] == "paused"
            assert ready.data["session"]["stream_id"] is None
            assert ready.data["session"]["state_version"] == 5
            await reconnected.send(frame_message(active["stream_id"], 1, jpeg_data))
            assert (await reconnected.event("frame.ack")).data["reason"] == "paused"


@pytest.mark.asyncio
async def test_disconnect_cleanup_survives_parent_cancellation(app_and_time):
    """Verify that socket detach still clears capture ownership when the parent task is cancelled.

    :param app_and_time: App and controllable test time fixture.
    """
    app, _ = app_and_time
    async with client_and_session(app) as (client, session_id, token):
        async with LiveTestSocket(app, session_id) as socket:
            await live_auth(socket, token)
            socket.cancel_scope.cancel()
        response = await client.get(
            f"/api/v1/sessions/{session_id}", headers=authorization(token)
        )
        assert response.json()["session"]["status"] == "disconnected"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "origin", [None, "http://localhost:5173.invalid", "http://127.0.0.1:8080"]
)
async def test_origin_requires_exact_allowlist_match(app_and_time, origin):
    """Verify that opening the live socket requires an exact allowed origin.

    :param app_and_time: App with the configured origin allowlist.
    :param origin: Origin header value to test, or None to omit it.
    """
    app, _ = app_and_time
    async with (
        client_and_session(app) as (_, session_id, _),
        LiveTestSocket(app, session_id, origin=origin) as socket,
    ):
        await socket.expect_close(1008)


@pytest.mark.asyncio
async def test_authentication_timeout_credentials_and_second_socket(app_and_time):
    """Verify authentication timeout and missing or invalid credentials, plus rejection of a second
    live socket.

    :param app_and_time: App and controllable test time fixture.
    """
    app, _ = app_and_time
    app.state.live.auth_timeout_seconds = 0.05
    async with client_and_session(app) as (_, session_id, token):
        async with LiveTestSocket(app, session_id) as timed_out:
            await timed_out.expect_accept()
            assert (await timed_out.event("error")).data["error"][
                "code"
            ] == "CREDENTIAL_REQUIRED"
            await timed_out.expect_close(1008)
        async with LiveTestSocket(app, session_id) as wrong:
            await wrong.expect_accept()
            await wrong.send({"type": "auth", "session_token": "wrong-token"})
            assert (await wrong.event("error")).data["error"][
                "code"
            ] == "SESSION_NOT_FOUND"
            await wrong.expect_close(1008)
        async with LiveTestSocket(app, session_id) as owner:
            await live_auth(owner, token)
            async with LiveTestSocket(app, session_id) as duplicate:
                await duplicate.expect_accept()
                await duplicate.send({"type": "auth", "session_token": token})
                error = await duplicate.event("error")
                assert error.data["error"]["code"] == "SOCKET_ALREADY_CONNECTED"
                await duplicate.expect_close(1008)
            await owner.send({"type": "ping", "nonce": "still-connected"})
            assert (await owner.event("pong")).data == {"nonce": "still-connected"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("message", "close_code", "error_code"),
    [
        ({"bytes": b"\x00\xff"}, 1007, "VALIDATION_ERROR"),
        (
            {"text": '{"type":"ping","type":"ping","protocol_version":1}'},
            1007,
            "VALIDATION_ERROR",
        ),
        (
            {"text": '{"type":"ping","protocol_version":true,"nonce":"x"}'},
            1007,
            "VALIDATION_ERROR",
        ),
        ({"text": "x" * 262_145}, 1009, "PAYLOAD_TOO_LARGE"),
    ],
)
async def test_malformed_or_oversize_live_input(
    app_and_time, message, close_code, error_code
):
    """Verify rejection of malformed or oversized WebSocket messages with the expected terminal error.

    :param app_and_time: App and controllable test time fixture.
    :param message: Raw receive-frame fields containing the invalid message.
    :param close_code: Expected WebSocket close code.
    :param error_code: Expected public error code.
    """
    app, _ = app_and_time
    async with (
        client_and_session(app) as (_, session_id, token),
        LiveTestSocket(app, session_id) as socket,
    ):
        await live_auth(socket, token)
        await socket.send_raw(**message)
        assert (await socket.event("error")).data["error"]["code"] == error_code
        await socket.expect_close(close_code)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "invalid", ["base64", "jpeg", "dimensions", "declared_limit", "non_finite"]
)
async def test_invalid_camera_frame_is_rejected_before_model(
    app_and_time, jpeg_data, invalid
):
    """Verify that invalid frame payloads are rejected before any model call is made.

    :param app_and_time: App and controllable test time fixture.
    :param jpeg_data: Valid base64 JPEG used to construct the mutated payload.
    :param invalid: Name of the invalid payload case to exercise.
    """
    app, _ = app_and_time
    async with (
        client_and_session(app) as (client, session_id, token),
        LiveTestSocket(app, session_id) as socket,
    ):
        await live_auth(socket, token)
        capture = await start_capture(client, session_id, token, socket)
        frame = frame_message(capture["stream_id"], 1, jpeg_data)
        violations = {
            "base64": {"image_b64": "data:image/jpeg;base64," + jpeg_data},
            "jpeg": {"image_b64": base64.b64encode(b"not a JPEG").decode()},
            "dimensions": {"width": 9},
            "declared_limit": {"width": 641},
            "non_finite": {"capture_ms": float("inf")},
        }
        await socket.send({**frame, **violations[invalid]})
        error = await socket.event("error")
        assert error.data["error"]["code"] == (
            "PAYLOAD_TOO_LARGE" if invalid == "declared_limit" else "VALIDATION_ERROR"
        )
        await socket.expect_close(1009 if invalid == "declared_limit" else 1007)
    assert app.state.adapter_registry.get("alphabet").samples == []


@pytest.mark.asyncio
@pytest.mark.parametrize("termination", ["delete", "expiry"])
async def test_delete_and_idle_expiry_send_content_free_terminal_events(
    app_and_time, termination
):
    """Verify that deletion and idle expiry close the socket with a terminal event free of transcript
    content.

    :param app_and_time: App and controllable test time fixture.
    :param termination: Whether to delete the session or advance its clock past expiry.
    """
    app, now = app_and_time
    async with (
        client_and_session(app) as (client, session_id, token),
        LiveTestSocket(app, session_id) as socket,
    ):
        await live_auth(socket, token)
        await socket.send({"type": "ping", "nonce": "ping-before-terminal"})
        assert (await socket.event("pong")).data["nonce"] == "ping-before-terminal"
        if termination == "delete":
            response = await client.delete(
                f"/api/v1/sessions/{session_id}", headers=authorization(token)
            )
            assert response.status_code == 204
            terminal = await socket.event("session.deleted")
            assert terminal.data == {"reason": "user"}
        else:
            now[0] += app.state.settings.idle_timeout_seconds
            await socket.send({"type": "ping", "nonce": "after-idle-expiry"})
            terminal = await socket.event("session.expired")
            assert terminal.data == {"reason": "idle"}
        await socket.expect_close(1000)


@pytest.mark.asyncio
async def test_live_connection_caps_pending_auth_and_idle_link(app_and_time):
    """Verify both the cap on pending WebSocket authentications and closure on link inactivity.

    :param app_and_time: App and controllable test time fixture.
    """
    app, _ = app_and_time
    app.state.live.max_pending_auth = 1
    app.state.live.link_timeout_seconds = 0.05
    async with (
        client_and_session(app) as (_, session_id, token),
        LiveTestSocket(app, session_id) as first,
    ):
        await first.expect_accept()
        async with LiveTestSocket(app, session_id) as refused:
            await refused.expect_close(1013)
        await first.send({"type": "auth", "session_token": token})
        ready = await first.event("session.ready")
        assert ready.data["session"]["status"] == "paused"
        await first.expect_close(1013)


@pytest.mark.asyncio
async def test_temporal_warmup_warns_when_frame_rate_is_too_low(
    app_and_time, jpeg_data
):
    """Verify that a temporal model window below its sample-rate requirement yields a warning and no
    candidate.

    :param app_and_time: App and controllable test time fixture.
    :param jpeg_data: Base64 JPEG camera sample.
    """
    app, now = app_and_time
    adapter = app.state.adapter_registry.get("word")
    adapter.window_samples = 3
    adapter.required_sample_fps = 5

    async with (
        client_and_session(app, "word") as (client, session_id, token),
        LiveTestSocket(app, session_id) as socket,
    ):
        await live_auth(socket, token)
        capture = await start_capture(client, session_id, token, socket)
        for seq in range(1, 4):
            frame = frame_message(capture["stream_id"], seq, jpeg_data)
            await socket.send({**frame, "capture_ms": seq * 250})
            ack = await socket.event("frame.ack")
            if seq < 3:
                assert ack.data["outcome"] == "processed"
            else:
                assert ack.data["reason"] == "gap_reset"
                warning = await socket.event("warning")
                assert warning.data["code"] == "insufficient_rate"
                assert warning.data["frame_seq"] == 3
            assert (await socket.event("candidate.updated")).data == {"candidate": None}
            now[0] += 0.25

    assert adapter.samples == []


@pytest.mark.asyncio
async def test_adapter_failure_sends_safe_terminal_error(app_and_time, jpeg_data):
    """Verify that adapter errors close the live socket with safe diagnostics and the frame sequence.

    :param app_and_time: App and controllable test time fixture.
    :param jpeg_data: Base64 JPEG camera sample.
    """
    app, _ = app_and_time
    adapter = app.state.adapter_registry.get("alphabet")

    def fail(*_args):
        """Simulate a native adapter failure containing details that must stay out of the response.

        :param _args: Unused inference arguments passed by the server.
        :raises RuntimeError: Simulated adapter failure.
        """
        raise RuntimeError("private model path")

    adapter.predict = fail
    async with (
        client_and_session(app) as (client, session_id, token),
        LiveTestSocket(app, session_id) as socket,
    ):
        await live_auth(socket, token)
        capture = await start_capture(client, session_id, token, socket)
        await socket.send(frame_message(capture["stream_id"], 1, jpeg_data))
        error = await socket.event("error")
        assert error.data["error"]["code"] == "INTERNAL_ERROR"
        assert error.data["related_frame_seq"] == 1
        assert "private model path" not in error.model_dump_json()
        await socket.expect_close(1011)


@pytest.mark.asyncio
async def test_inference_timeout_sends_retryable_ack_and_next_frame_recovers(
    app_and_time, jpeg_data, monkeypatch
):
    """Verify that a worker timeout produces retryable feedback and that later frames recover after the
    worker finishes.

    :param app_and_time: App and controllable test time fixture.
    :param jpeg_data: Base64 JPEG camera sample.
    :param monkeypatch: Pytest fixture used to replace and restore the adapter's predictor.
    """
    app, now = app_and_time
    recognition = app.state.recognition_service
    recognition.inference_timeout_seconds = 0.05
    adapter = app.state.adapter_registry.get("alphabet")
    original_predict = adapter.predict
    release = threading.Event()

    def slow_prediction(*args):
        """Delay the stubbed inference until the test releases it.

        :param args: Arguments forwarded to the original predictor.
        :returns: Original predictor's result after release.
        """
        assert release.wait(3)
        return original_predict(*args)

    monkeypatch.setattr(adapter, "predict", slow_prediction)
    try:
        async with (
            client_and_session(app) as (client, session_id, token),
            LiveTestSocket(app, session_id) as socket,
        ):
            await live_auth(socket, token)
            session = await start_capture(client, session_id, token, socket)
            stream = session["stream_id"]
            await socket.send(frame_message(stream, 1, jpeg_data))
            assert (await socket.event("frame.ack")).data["reason"] == "overload"
            error = (await socket.event("error")).data["error"]
            assert error["code"] == "INFERENCE_TIMEOUT"
            assert error["retryable"] is True
            assert (await socket.event("candidate.updated")).data == {"candidate": None}

            release.set()
            await asyncio.gather(*recognition._inferences)
            monkeypatch.setattr(adapter, "predict", original_predict)
            now[0] += 0.11
            await socket.send(frame_message(stream, 2, jpeg_data))
            assert (await socket.event("frame.ack")).data["outcome"] == "processed"
            assert (await socket.event("candidate.updated")).data["candidate"]
    finally:
        release.set()
