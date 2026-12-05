"""Exercise the public contract over real HTTP and WebSocket connections."""

import asyncio
import base64
import json
from dataclasses import dataclass
from io import BytesIO
from uuid import uuid4

import pytest
from httpx import AsyncClient
from PIL import Image
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosedOK

from app.config import Settings
from app.main import create_app
from app.models.base import Prediction
from app.schemas.events import ServerEnvelope
from app.utilities.time import Clock

ORIGIN = "http://localhost:5173"


@dataclass
class TestAdapter:
    __test__ = False
    mode: str
    label_id: str
    text: str
    confirmation_policy = "manual"
    window_samples = 1
    required_sample_fps = None

    @property
    def model_version(self):
        """Derive deterministic model-version metadata for a test adapter.

        :returns: Version string based on the adapter mode.
        """
        return f"{self.mode}-network-test"

    @property
    def labels(self):
        """Expose the configured test label through the adapter catalogue.

        :returns: Single label record with a kind determined by the mode.
        """
        kind = "word" if self.mode == "word" else "letter"
        return [{"label_id": self.label_id, "text": self.text, "kind": kind}]

    def reset_stream(self, _stream_id):
        """Accept a stream reset for this stateless test adapter.

        :param _stream_id: Unused stream identifier.
        """
        pass

    def predict(self, frames, times_ms):
        """Verify that inference sees a JPEG and valid capture time, then return fixed label evidence.

        :param frames: Window of encoded frames.
        :param times_ms: Capture timestamps for the frames.
        :returns: Usable versioned prediction containing the configured label.
        """
        assert frames[0].startswith(b"\xff\xd8")
        assert times_ms[0] >= 0
        return Prediction(
            self.label_id,
            self.text,
            0.99,
            False,
            True,
            model_version=self.model_version,
        )


async def send(socket, message_type, **data):
    """Send a versioned JSON client message over the test's real WebSocket.

    :param socket: Connected WebSocket client.
    :param message_type: Live message type.
    :param data: Additional message payload fields.
    """
    await socket.send(json.dumps({"protocol_version": 1, "type": message_type, **data}))


async def event(socket, expected_type):
    """Read and validate one live event within the network test timeout.

    :param socket: Connected WebSocket client.
    :param expected_type: Type expected for the next server event.
    :returns: Validated envelope's event data.
    """
    envelope = ServerEnvelope.model_validate_json(
        await asyncio.wait_for(socket.recv(), 4)
    )
    assert envelope.type == expected_type
    return envelope.data


def jpeg():
    """Generate a synthetic JPEG image for the network transport test.

    :returns: Base64-encoded 16 by 12 pixel JPEG.
    """
    with BytesIO() as image:
        Image.new("RGB", (16, 12), (32, 48, 64)).save(image, format="JPEG")
        return base64.b64encode(image.getvalue()).decode()


@pytest.mark.asyncio
async def test_uvicorn_serves_all_public_routes_and_session_lifecycle(serve_backend):
    """Exercise REST route discovery, session mutation, and the live socket over a running Uvicorn
    process.

    :param serve_backend: Async fixture that serves a FastAPI app at a loopback address.
    """
    now = [100.0]
    app = create_app(
        Settings(_env_file=None, required_modes=("alphabet", "word")),
        # Read monotonic seconds from the network test's simulated time.
        clock=Clock(lambda: now[0]),
        load_models=False,
    )
    registry = app.state.adapter_registry
    registry.register("alphabet", TestAdapter("alphabet", "Alef", "ا"))
    registry.register("word", TestAdapter("word", "karsl-92", "مستشفى"))

    async with (
        serve_backend(app) as address,
        AsyncClient(
            base_url=f"http://{address}",
            headers={"Origin": ORIGIN},
            timeout=5,
            trust_env=False,
        ) as client,
    ):
        assert (await client.get("/api/v1/health/live")).json() == {"status": "alive"}
        ready = await client.get("/api/v1/health/ready")
        assert ready.status_code == 200
        assert ready.json()["modes"] == {"alphabet": True, "word": True}
        models = (await client.get("/api/v1/models")).json()["models"]
        assert {model["mode"] for model in models if model["ready"]} == {
            "alphabet",
            "word",
        }
        for mode in ("alphabet", "word"):
            labels = await client.get("/api/v1/vocabulary", params={"mode": mode})
            assert labels.status_code == 200
            assert labels.json()["labels"] == registry.get(mode).labels

        catalogue = await client.get("/api/v1/sign-library")
        assert catalogue.status_code == 200
        assert catalogue.headers["access-control-allow-origin"] == ORIGIN
        signs = catalogue.json()["entries"]
        assert len(signs) == 131
        photo_url = next(sign["media"]["url"] for sign in signs if sign["id"] == "Alef")
        assert (await client.get(photo_url)).headers["content-type"] == "image/webp"
        assert (await client.get("/openapi.json")).status_code == 200

        created = await client.post("/api/v1/sessions", json={"mode": "alphabet"})
        assert created.status_code == 201
        body = created.json()
        sid, token = body["session"]["session_id"], body["session_token"]
        path = f"/api/v1/sessions/{sid}"
        auth = {"Authorization": f"Bearer {token}"}

        async def command(suffix, data, *, method="POST"):
            """Send a session request through the test's real HTTP client with authorization and a new
            command key.

            :param suffix: Route suffix for the session operation.
            :param data: JSON payload for the request.
            :param method: HTTP method to use, defaulting to POST.
            :returns: HTTP response from the loopback server.
            """
            return await client.request(
                method,
                f"{path}/{suffix}",
                json=data,
                headers={**auth, "Idempotency-Key": str(uuid4())},
            )

        assert (await client.get(path)).status_code == 401
        read = await client.get(path, headers=auth)
        assert read.status_code == 200
        assert read.headers["cache-control"] == "no-store"

        async with connect(
            f"ws://{address}/api/v1/ws/sessions/{sid}",
            origin=ORIGIN,
            open_timeout=4,
            close_timeout=2,
            proxy=None,
        ) as ws:
            await send(ws, "auth", session_token=token)
            session = (await event(ws, "session.ready"))["session"]
            await send(ws, "ping", nonce="network-heartbeat")
            assert await event(ws, "pong") == {"nonce": "network-heartbeat"}

            started = await command(
                "capture",
                {
                    "action": "start",
                    "expected_revision": 0,
                    "expected_state_version": session["state_version"],
                },
            )
            assert started.status_code == 200
            session = (await event(ws, "session.state"))["session"]
            stream_id = session["stream_id"]

            payload_jpeg = jpeg()
            for seq in range(1, 5):
                now[0] += 0.11
                await send(
                    ws,
                    "frame",
                    stream_id=stream_id,
                    frame_seq=seq,
                    capture_ms=seq * 110,
                    width=16,
                    height=12,
                    mirrored=False,
                    image_b64=payload_jpeg,
                )
                ack = await event(ws, "frame.ack")
                assert (ack["frame_seq"], ack["outcome"]) == (seq, "processed")
                candidate = (await event(ws, "candidate.updated"))["candidate"]
            assert candidate["eligible"] and candidate["text"] == "ا"

            # Two distinct concurrent command IDs cannot consume the same candidate.
            payload = {
                "expected_revision": 0,
                "candidate_id": candidate["candidate_id"],
                "stream_id": stream_id,
            }
            responses = await asyncio.gather(
                command("confirm", payload), command("confirm", payload)
            )
            assert sorted(response.status_code for response in responses) == [200, 409]
            update = await event(ws, "transcript.updated")
            assert update["session"]["transcript"]["text"] == "ا"
            assert await event(ws, "candidate.updated") == {"candidate": None}

            paused = await command(
                "capture",
                {
                    "action": "pause",
                    "expected_revision": 1,
                    "expected_state_version": session["state_version"],
                },
            )
            assert paused.status_code == 200
            session = (await event(ws, "session.state"))["session"]
            assert session["status"] == "paused"

            spaced = await command("space", {"expected_revision": 1})
            assert spaced.status_code == 200
            assert (await event(ws, "transcript.updated"))["cause"] == "space"

            edited = await command(
                "transcript",
                {"expected_revision": 2, "items": [{"text": "إشارة"}]},
                method="PATCH",
            )
            assert edited.status_code == 200
            assert (await event(ws, "transcript.updated"))["cause"] == "replace"

            changed = await command(
                "mode",
                {
                    "mode": "word",
                    "expected_revision": 3,
                    "expected_state_version": session["state_version"],
                },
            )
            assert changed.status_code == 200
            assert (await event(ws, "session.state"))["session"]["mode"] == "word"

            exported = await client.get(
                f"{path}/export", params={"format": "txt", "revision": 3}, headers=auth
            )
            assert exported.status_code == 200
            assert exported.text == "إشارة"
            assert exported.headers["x-transcript-revision"] == "3"

            cleared = await command("transcript/clear", {"expected_revision": 3})
            assert cleared.status_code == 200
            assert (await event(ws, "transcript.updated"))["cause"] == "clear"
            assert (await event(ws, "session.state"))["session"]["transcript"][
                "text"
            ] == ""

            ended = await command("end", {"expected_revision": 4})
            assert ended.status_code == 200
            assert (await event(ws, "session.ended"))["session"]["status"] == "ended"
            with pytest.raises(ConnectionClosedOK):
                await asyncio.wait_for(ws.recv(), 4)

        assert (await client.delete(path, headers=auth)).status_code == 204
        assert (await client.delete(path, headers=auth)).status_code == 204
        deleted = await client.get(path, headers=auth)
        assert deleted.status_code == 410
        assert deleted.json()["error"]["code"] == "SESSION_DELETED"
