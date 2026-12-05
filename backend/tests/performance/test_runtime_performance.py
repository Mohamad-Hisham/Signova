"""Measure the local single-worker server with native alphabet inference."""

import asyncio
import base64
import json
import math
from io import BytesIO
from time import perf_counter
from uuid import uuid4

import pytest
from httpx import AsyncClient, Limits
from PIL import Image
from websockets.asyncio.client import connect

from app.config import LOCAL_ALPHABET_CHECKPOINT, LOCAL_ALPHABET_HAND_MODEL, Settings
from app.main import create_app
from app.schemas.events import ServerEnvelope

ORIGIN = "http://localhost:5173"


def p95(samples):
    """Calculate the nearest-rank 95th percentile of nonempty latency observations.

    :param samples: Latency samples, all measured in the same units.
    :returns: Value at the 95th percentile after sorting.
    """
    return sorted(samples)[math.ceil(0.95 * len(samples)) - 1]


async def receive(socket, event_type):
    """Receive and validate a timed live event in the performance test.

    :param socket: Connected WebSocket client.
    :param event_type: Expected type of the next server event.
    :returns: Validated data mapping of the event.
    """
    envelope = ServerEnvelope.model_validate_json(
        await asyncio.wait_for(socket.recv(), timeout=4)
    )
    assert envelope.type == event_type
    return envelope.data


@pytest.mark.performance
@pytest.mark.asyncio
async def test_local_http_and_native_frame_latency(serve_backend, tmp_path):
    """Measure local startup, REST, and native frame latency and verify live alphabet confirmation
    under concurrent HTTP reads.

    :param serve_backend: Loopback Uvicorn fixture used to serve the test app.
    :param tmp_path: Temporary directory for a nonexistent word checkpoint.
    """
    if not (
        LOCAL_ALPHABET_CHECKPOINT.is_file() and LOCAL_ALPHABET_HAND_MODEL.is_file()
    ):
        pytest.skip("Local alphabet checkpoint and detector are required")
    pytest.importorskip("torch")
    pytest.importorskip("torchvision")
    pytest.importorskip("mediapipe")
    app = create_app(Settings(_env_file=None, word_checkpoint=tmp_path / "absent.pt"))

    startup_started = perf_counter()
    async with (
        serve_backend(app) as address,
        AsyncClient(
            base_url=f"http://{address}",
            timeout=5,
            limits=Limits(max_connections=8),
            trust_env=False,
        ) as client,
    ):
        startup_ms = (perf_counter() - startup_started) * 1000
        ready = await client.get("/api/v1/health/ready")
        assert ready.is_success
        assert ready.json()["modes"] == {"alphabet": True, "word": False}
        catalogue = await client.get("/api/v1/sign-library")
        assert catalogue.is_success
        photo_path = next(
            entry["media"]["url"]
            for entry in catalogue.json()["entries"]
            if entry["id"] == "Alef"
        )
        photo = await client.get(photo_path)
        assert photo.is_success
        with Image.open(BytesIO(photo.content)) as image, BytesIO() as jpeg:
            image.thumbnail((480, 480))
            width, height = image.size
            image.convert("RGB").save(jpeg, format="JPEG")
            payload = base64.b64encode(jpeg.getvalue()).decode()

        created = await client.post("/api/v1/sessions", json={"mode": "alphabet"})
        assert created.status_code == 201
        session, token = created.json()["session"], created.json()["session_token"]
        sid = session["session_id"]
        path = f"/api/v1/sessions/{sid}"
        auth = {"Authorization": f"Bearer {token}"}
        routes = (
            ("/api/v1/health/live", {}),
            ("/api/v1/models", {}),
            ("/api/v1/vocabulary?mode=alphabet", {}),
            ("/api/v1/sign-library", {}),
            (photo_path, {}),
            (path, auth),
        )
        http_latencies = {url: [] for url, _ in routes}

        async def read_batch():
            """Issue repeated reads on the selected REST routes and record their successful request
            latencies in milliseconds.
            """
            for _ in range(8):
                for url, headers in routes:
                    started = perf_counter()
                    response = await client.get(url, headers=headers)
                    assert response.is_success, (url, response.status_code)
                    http_latencies[url].append((perf_counter() - started) * 1000)

        async with connect(
            f"ws://{address}/api/v1/ws/sessions/{sid}", origin=ORIGIN, proxy=None
        ) as socket:
            await socket.send(
                json.dumps(
                    {"protocol_version": 1, "type": "auth", "session_token": token}
                )
            )
            authenticated = (await receive(socket, "session.ready"))["session"]
            started = await client.post(
                f"{path}/capture",
                headers={**auth, "Idempotency-Key": str(uuid4())},
                json={
                    "action": "start",
                    "expected_revision": 0,
                    "expected_state_version": authenticated["state_version"],
                },
            )
            assert started.is_success
            stream_id = (await receive(socket, "session.state"))["session"]["stream_id"]

            frame_latencies = []
            capture_start = perf_counter()
            async with asyncio.TaskGroup() as tasks:
                for _ in range(8):
                    tasks.create_task(read_batch())

                for seq in range(1, 11):
                    frame_start = perf_counter()
                    await socket.send(
                        json.dumps(
                            {
                                "protocol_version": 1,
                                "type": "frame",
                                "stream_id": stream_id,
                                "frame_seq": seq,
                                "capture_ms": (frame_start - capture_start) * 1000,
                                "width": width,
                                "height": height,
                                "mirrored": False,
                                "image_b64": payload,
                            }
                        )
                    )
                    ack = await receive(socket, "frame.ack")
                    frame_latencies.append((perf_counter() - frame_start) * 1000)
                    assert (ack["frame_seq"], ack["outcome"]) == (seq, "processed")
                    candidate = (await receive(socket, "candidate.updated"))[
                        "candidate"
                    ]
                    await asyncio.sleep(max(0, 0.12 - (perf_counter() - frame_start)))

            assert candidate["eligible"] and candidate["label_id"] == "Alef"
            confirm = await client.post(
                f"{path}/confirm",
                headers={**auth, "Idempotency-Key": str(uuid4())},
                json={
                    "expected_revision": 0,
                    "candidate_id": candidate["candidate_id"],
                    "stream_id": stream_id,
                },
            )
            assert confirm.is_success
            assert (await receive(socket, "transcript.updated"))["session"][
                "transcript"
            ]["text"] == "ا"

        assert (await client.delete(path, headers=auth)).status_code == 204

    all_http = [sample for values in http_latencies.values() for sample in values]
    print(
        f"Warm-process startup {startup_ms:.0f} ms | "
        f"HTTP {len(all_http)} reads p95 {p95(all_http):.1f} ms (8 concurrent readers) | "
        f"native WS {len(frame_latencies)} frames p95 {p95(frame_latencies):.1f} ms"
    )
    assert len(all_http) == 384
    assert len(frame_latencies) == 10
