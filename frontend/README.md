# Signova frontend

React, TypeScript, and Vite browser client for the Signova v1 FastAPI service.
The Word and Alphabet translator routes share one camera/session controller,
one REST/WebSocket contract layer, and a common responsive workspace.

## Run locally

Start FastAPI on port 8000 from the repository root. [Backend setup](../backend/README.md)

In a second terminal, use a maintained Node.js LTS version supported by Vite.

```bash
cd frontend
npm ci
npm run dev
```

Open [the local app](http://localhost:5173). The Vite development and preview
servers forward `/api/v1` HTTP and WebSocket traffic to FastAPI on
`127.0.0.1:8000`. A production reverse proxy can serve the web build and forward
the same API path on one origin. Set `SIGNOVA_CORS_ORIGINS` to include the
deployed frontend's exact origin so FastAPI accepts its live WebSocket. For a
separate backend origin, also configure `VITE_API_BASE_URL` and optionally
`VITE_WS_BASE_URL` at build time. [Example overrides](.env.example)

The home page displays model readiness from `/models`. Each translator displays
the active checkpoint's supported signs on request. The Sign Library has its own
catalogue and is available independently of model readiness.

## Routes

- `/` — Signova landing page and mode entry.
- `/translator/alphabet` — live Alphabet Translator.
- `/translator/words` — Word Translator with live readiness from the backend.
- `/sign-library` — searchable alphabet and KArSL example media from the backend catalogue.

The landing page preview is explicitly illustrative; it is not a model result.
Camera access begins only after the user presses **Start camera**. Recognition
requires a ready model, an authenticated socket, and an explicit **Start
recognition** action.

## Scripts

```powershell
npm run dev
npm run build
npm run preview
npm test
npm run test:e2e
```

Playwright browser tests need browser binaries installed with
`npx playwright install chromium`.

## Integration boundaries

- REST, WebSocket, snapshot ordering, and frame limits follow
  [REST API v1](../docs/contracts/rest-api.md) and
  [WebSocket protocol v1](../docs/contracts/websocket-protocol.md).
- The browser validates catalogues, session snapshots, candidates, and live
  events at runtime.
- The session capability is held in memory and never placed in a URL or log.
- Candidate events update only the preview. Transcript text comes from
  confirmed backend snapshots.
- Camera access is video-only, user-initiated, and released when capture stops
  or the translator unmounts. Frame sampling is unmirrored and single-flight,
  bounded by the backend model catalogue and matching frame acknowledgements.
- Camera samples are transiently encoded for recognition; there is no
  MediaRecorder or frame persistence.
- Switching recognition modes keeps the session and confirmed transcript and
  uses the backend's new stream when capture is active.
- Copy uses the confirmed text. TXT download uses the backend export while the
  session is available. Editing, Clear, End, Delete, and Alphabet Space use
  authorized REST commands.

The controller reports a model as unavailable if the catalogue is unavailable
or has no ready entry. A local camera preview does not indicate recognition is
active.
