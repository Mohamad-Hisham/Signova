# Signova backend

Signova runs one FastAPI app in one Uvicorn worker. The app keeps active sessions and transcripts in memory. It exposes REST for session and transcript actions and an authenticated WebSocket for live recognition. The REST routes and schemas are implemented under [app/api](app/api/README.md) and [app/schemas](app/schemas/README.md); the live WebSocket handler is [app/ws/live.py](app/ws/live.py).

## Start the server

Run these commands from the repository root with the backend virtual environment active. The model runtime was exercised on Linux with Python 3.14 and CPU PyTorch.

```bash
python -m pip install -r backend/requirements.lock.txt -r Chatbot/requirements.txt
python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.15.0 torchvision==0.29.2
python -m pip install -r backend/requirements-alphabet.in

python -m uvicorn --app-dir backend app.main:app --host 127.0.0.1 --port 8000 \
  --workers 1 --ws-max-size 262144 --ws-max-queue 1 --ws-per-message-deflate false
```

Startup validates and warms each model independently. Both adapters use the shared hand detector at `ml/common/assets/hand_landmarker.task`. Word mode also uses the pose detector at `ml/words/assets/pose_landmarker_lite.task`.

| Mode | Default trained checkpoint | Override |
| --- | --- | --- |
| Alphabet | `ml/alphabet/checkpoints/aasl31_best.pth` | `SIGNOVA_ALPHABET_CHECKPOINT` |
| Word | `ml/words/checkpoints/karsl_vocab.pt` | `SIGNOVA_WORD_CHECKPOINT` |

The current word checkpoint recognizes 30 KArSL signs. Each checkout needs the trusted `karsl_vocab.pt` export with the ordered sign IDs. [Word model handoff](../ml/words/README.md)

The default alphabet checkpoint and bundled detectors have known SHA-256 digests. Set the corresponding `*_SHA256` variable for a supplied artifact when its trusted digest is available. The server reads environment variables or a repo-root `.env`. [Example settings](.env.example)

Open Swagger UI for REST. For existing-session routes, use **Authorize** and paste the `session_token` returned by Create Session. [Swagger UI](http://127.0.0.1:8000/docs)

`POST /api/v1/chatbot/ask` retrieves Signova help in Arabic or English. The default answers use local help content. [Chatbot setup](../Chatbot/README.md)

The public `GET /api/v1/sign-library` endpoint serves the versioned catalogue, including all 31 AASL photos and 100 KArSL video references. The frontend fetches it using its configured API base URL. The backend serves packaged WebP photos and the browser loads externally hosted word videos as their cards enter the viewport. [Catalogue](app/resources/sign_library.json)

Liveness confirms the server is running. The model catalogue and readiness endpoint report each mode after its warmup. Creating a session or switching to an unavailable mode returns `503 MODEL_UNAVAILABLE`. `SIGNOVA_REQUIRED_MODES` defaults to `["alphabet"]`. Set it to `["alphabet","word"]` when deployment readiness must require both modes. [Liveness](http://127.0.0.1:8000/api/v1/health/live) · [Readiness](http://127.0.0.1:8000/api/v1/health/ready) · [Model catalogue](http://127.0.0.1:8000/api/v1/models)

## Live recognition and mode switching

1. Create an alphabet session with `POST /api/v1/sessions` and keep the returned token. Open `/api/v1/ws/sessions/{sid}` from an allowed browser origin and send the v1 authentication message.
2. Send the REST capture Start command and use the returned stream ID for unmirrored JPEG frames. Wait for each matching frame acknowledgement. Confirm a stable, eligible alphabet candidate through REST using its candidate ID and stream ID. Keep capture running to sign the next letter. To repeat the same letter, move your hand out of view briefly before signing it again.
3. In word mode, keep your shoulders and hands visible. Sign one word and lower your hands to complete the segment. An accepted result can be confirmed immediately, and the next completed sign gets a new candidate. The segmenter uses capture timestamps with the existing 10 FPS transport cap. A frame discontinuity clears the in-progress segment and preview.
4. To switch, send `POST /api/v1/sessions/{sid}/mode` with the desired `mode`, the current `expected_revision` and `expected_state_version`, the bearer token, and a fresh `Idempotency-Key`. The session ID, token, and transcript carry through. If capture is active, restart frame numbering at 1 using the returned fresh stream ID. An unavailable target leaves the current session and stream intact.

Opening a second terminal to run backend tests avoids interrupting any server session. Run the suite from the repository root.

```bash
python -m pytest backend
```

The suite includes unit and ASGI tests, a loopback Uvicorn HTTP and WebSocket integration test, and a native alphabet latency check. Backend tests exercise the word checkpoint format with temporary weights. The browser integration test exercises the trained model with a KArSL sample clip when configured. [Backend test guide](tests/README.md) · [Browser integration tests](../frontend/e2e/README.md)
