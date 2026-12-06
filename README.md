<div align="center">

<img src="docs/assets/signova-banner.svg" alt="Signova: live Arabic Sign Language recognition from your webcam" width="100%">

<br>

[![Signova CI](https://github.com/Mohamad-Hisham/Signova/actions/workflows/ci.yml/badge.svg)](https://github.com/Mohamad-Hisham/Signova/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-22c55e.svg)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-CPU-EE4C2C?logo=pytorch&logoColor=white)
![MediaPipe](https://img.shields.io/badge/MediaPipe-Tasks-0097A7?logo=google&logoColor=white)
![Azure](https://img.shields.io/badge/Azure-Container%20Apps-0078D4?logo=microsoftazure&logoColor=white)

**Sign in front of your webcam and get Arabic text back in real time.**

[**Open the live demo**](https://signova.bravepond-1c45aeea.germanywestcentral.azurecontainerapps.io/) ·
[How it works](#architecture) ·
[Run locally](#getting-started) ·
[Project structure](#project-structure)

</div>

---

## Table of contents

- [Overview](#overview)
- [Features](#features)
- [Architecture](#architecture)
- [Recognition models](#recognition-models)
- [Tech stack](#tech-stack)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [API reference](#api-reference)
- [Project structure](#project-structure)
- [Testing and CI](#testing-and-ci)
- [Deployment](#deployment)
- [Team](#team)
- [Contributing](#contributing)
- [License and acknowledgements](#license-and-acknowledgements)

## Overview

Signova is a web application that recognizes **Arabic Sign Language (ArSL)**
from a live webcam feed. It runs two independent recognition models:

- **Alphabet mode** recognizes 31 static hand signs for the Arabic alphabet.
- **Words mode** recognizes isolated KArSL word signs from hand and body
  movement. The Sign Library covers 100 KArSL words, and the **Supported signs**
  panel shows which words the active model recognizes.

Each recognized sign is shown as a preview, and you confirm it to add it to a
transcript. You can edit, copy or download the transcript as a text file. A
**Sign Library** has reference photos and videos for each sign, and **Ask
Signova** answers questions about the app in Arabic or English.

> [!NOTE]
> The first visit after an idle period can take a moment while Azure starts the
> container and warms up both models.

## Features

| | Feature | Details |
| --- | --- | --- |
| **ا ب ت** | **Alphabet translator** | Hold one sign steady. A MediaPipe hand crop goes to a MobileNetV3 classifier, then score and stability filters decide when to show a candidate. |
| **كلمة** | **Word translator** | Sign one word, then lower your hands. Signova segments the movement and classifies the landmark sequence with a BiLSTM. |
| **✓** | **Confirmed transcript** | Nothing is added until you confirm it. You can add spaces, edit, clear, copy or download the text. |
| **▶** | **Sign Library** | Photos of all 31 alphabet signs and videos of 100 KArSL words, with search and category filters. |
| **?** | **Ask Signova** | A bilingual help assistant that uses retrieval over the app's help content. You can optionally connect an LLM. |
| **⇄** | **Mode switching** | Switch between Alphabet and Words without losing the session or the transcript. |

**Privacy.** The camera starts only when you press **Start camera**. Frames
are encoded in the browser, sent for recognition and then discarded. Nothing
is recorded. Sessions and transcripts live only in server memory and are gone
after the session ends or the server restarts.

## Architecture

The React client streams sampled webcam frames over an authenticated
WebSocket. FastAPI routes each frame to the model adapter for the selected
mode, and REST endpoints handle confirmation and transcript edits. In
production, one container serves the website, the API and the WebSocket from
one HTTPS origin.

```mermaid
flowchart TB
    subgraph Browser["Browser: React + TypeScript + Vite"]
        translator["Translator<br/>camera, preview, transcript"]
        library["Sign Library"]
        widget["Ask Signova widget"]
    end

    subgraph Server["FastAPI: one Uvicorn worker"]
        ws["Live WebSocket<br/>/api/v1/ws/sessions/{id}"]
        rest["REST API<br/>/api/v1"]
        bot["Chatbot<br/>LangChain retrieval"]
        rec["Recognition service"]
        store[("Sessions and transcripts<br/>in memory")]
    end

    subgraph Models["Model adapters: CPU inference"]
        alpha["Alphabet adapter<br/>MediaPipe Hands + MobileNetV3-Small"]
        word["Word adapter<br/>MediaPipe Pose and Hands + BiLSTM"]
    end

    translator <-- "JPEG frames / acks and candidates" --> ws
    translator -- "confirm, edit, export" --> rest
    library -- "catalogue and media" --> rest
    widget -- "questions" --> bot
    ws --> rec
    rec --> alpha
    rec --> word
    rec --> store
    rest --> store
```

### A live recognition session

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant B as Browser
    participant R as REST API
    participant W as WebSocket
    participant M as Model adapter

    U->>B: Choose a mode and start the camera
    B->>R: POST /api/v1/sessions
    R-->>B: session_id, session_token, paused snapshot
    B->>W: Connect and authenticate (protocol v1)
    U->>B: Start recognition
    B->>R: POST /sessions/{id}/capture (action start)
    R-->>B: Fresh stream_id, status capturing
    loop Up to 10 fps, one frame in flight
        B->>W: JPEG frame with stream_id and frame_seq
        W->>M: Detect landmarks, preprocess, predict
        M-->>W: Label and score
        W-->>B: Frame ack and candidate preview
    end
    U->>B: Confirm the sign
    B->>R: POST /sessions/{id}/confirm
    R-->>B: Updated transcript snapshot
    U->>B: Download the transcript
    B->>R: GET /sessions/{id}/export
```

### Session lifecycle

```mermaid
stateDiagram-v2
    direction LR
    [*] --> paused: Create session
    paused --> capturing: Capture start
    capturing --> paused: Capture pause
    capturing --> disconnected: Socket lost
    disconnected --> paused: Reconnect within grace period
    paused --> ended: End or timeout
    capturing --> ended: End or timeout
    disconnected --> ended: Grace period expires
    ended --> [*]: Review window closes or delete
```

Every capture start issues a new `stream_id`, so frames from an old stream are
rejected. State-changing requests carry `expected_revision` and
`expected_state_version` to prevent conflicting writes. Capture, mode, confirm
and end requests also need an `Idempotency-Key` header, so a retried request is
not applied twice. More detail is in
[runtime data flow](docs/architecture/runtime-data-flow.md) and
[system overview](docs/architecture/system-overview.md).

## Recognition models

The alphabet and word packages are independent. Each has its own
preprocessing, predictor, model card and evaluation evidence, and the backend
loads each one through its own adapter.

```mermaid
flowchart LR
    subgraph A["Alphabet mode: AASL31"]
        direction LR
        a1["JPEG frame"] --> a2["MediaPipe<br/>hand landmarker"]
        a2 --> a3["Largest<br/>hand crop"]
        a3 --> a4["Resize 224x224<br/>ImageNet norm"]
        a4 --> a5["MobileNetV3-Small"]
        a5 --> a6["31-class<br/>softmax"]
        a6 --> a7["Score, margin and<br/>frame-vote filters"]
    end

    subgraph W["Words mode: KArSL"]
        direction LR
        w1["JPEG frames"] --> w2["MediaPipe pose and hands<br/>17 + 2x21 landmarks"]
        w2 --> w3["Segmenter<br/>raise hands, sign, lower"]
        w3 --> w4["32 steps x<br/>322 features"]
        w4 --> w5["Conv1D, BiLSTM<br/>and attention"]
        w5 --> w6["Class softmax<br/>threshold 0.60"]
    end

    a7 --> C(["Candidate preview, then user confirmation"])
    w6 --> C
```

| | Alphabet | Words |
| --- | --- | --- |
| **Dataset** | [RGB Arabic Alphabets Sign Language](https://www.kaggle.com/datasets/muhammadalbrham/rgb-arabic-alphabets-sign-language-dataset), 7,856 images | KArSL isolated signs, 3 signers × 8 repetitions |
| **Classes** | 31 letter signs | 100 words in the offline benchmark. The live vocabulary comes from the active checkpoint. |
| **Input** | One RGB hand crop, 224 × 224 | 32 time steps × 322 landmark features |
| **Architecture** | MobileNetV3-Small, ImageNet-pretrained | Linear projection, residual Conv1D, 2-layer BiLSTM, attention pooling |
| **Training** | 12 epochs, AdamW `1e-4`, class-weighted cross entropy, Colab T4 | 40 epochs, hidden size 96, dropout 0.4 |
| **Recorded result** | **93.24%** test accuracy, **93.00%** macro-F1, 1,227 test images | **74.2%** mean accuracy on 100 signs (leave-one-signer-out) |
| **Model card** | [ml/alphabet/reports/MODEL_CARD.md](ml/alphabet/reports/MODEL_CARD.md) | [ml/words/reports/MODEL_CARD.md](ml/words/reports/MODEL_CARD.md) |

> [!IMPORTANT]
> These numbers come from offline evaluation and do not measure live-webcam
> accuracy. The alphabet split groups images by filename suffix, which has not
> been verified as signer identity. Model scores are not calibrated, which is
> why every prediction needs your confirmation.

## Tech stack

| Layer | Technologies |
| --- | --- |
| **Frontend** | React 19, TypeScript, Vite, Zod runtime contracts, Motion, Lucide icons |
| **Backend** | FastAPI, Pydantic v2, Uvicorn, WebSockets, pydantic-settings |
| **Machine learning** | PyTorch and torchvision (CPU), MediaPipe Tasks, NumPy, OpenCV, Pillow |
| **Assistant** | LangChain retrieval over a bilingual knowledge base, optional OpenAI-compatible model |
| **Testing** | Pytest, HTTPX, Vitest, Testing Library, Playwright |
| **Delivery** | Docker multi-stage build, GitHub Actions, Azure Container Registry and Container Apps |

## Getting started

### Prerequisites

- **Docker**, for the quickest setup, or
- **Python 3.14** and **Node.js 22 LTS**, for development
- The two trained checkpoints, which are not stored in Git:

| Mode | Checkpoint path |
| --- | --- |
| Alphabet | `ml/alphabet/checkpoints/aasl31_best.pth` |
| Words | `ml/words/checkpoints/karsl_vocab.pt` |

The MediaPipe detector assets are already in the repository. To get the
checkpoints, see the [alphabet handoff](ml/alphabet/README.md) and the
[word handoff](ml/words/README.md).

### Option 1: Docker

The image builds the React frontend and runs FastAPI with both models.

```bash
docker build --platform linux/amd64 -t signova:local .
docker run --rm -p 127.0.0.1:8000:8000 \
  -e 'SIGNOVA_CORS_ORIGINS=["http://localhost:8000"]' signova:local
```

Then open <http://localhost:8000>.

### Option 2: Development servers

**Backend** (from the repository root, in a virtual environment):

```bash
python -m pip install -r backend/requirements.lock.txt -r Chatbot/requirements.txt
python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.15.0 torchvision==0.29.2
python -m pip install -r backend/requirements-alphabet.in

python -m uvicorn --app-dir backend app.main:app --host 127.0.0.1 --port 8000 \
  --workers 1 --ws-max-size 262144 --ws-max-queue 1 --ws-per-message-deflate false
```

**Frontend** (in a second terminal):

```bash
cd frontend
npm ci
npm run dev
```

Then open <http://localhost:5173>. Vite forwards `/api/v1` HTTP and WebSocket
traffic to the backend on port 8000. Swagger UI is at
<http://127.0.0.1:8000/docs>.

| Route | Page |
| --- | --- |
| `/` | Landing page with model readiness and mode selection |
| `/translator/alphabet` | Live alphabet translator |
| `/translator/words` | Live word translator |
| `/sign-library` | Searchable sign reference library |

## Configuration

The backend reads `SIGNOVA_*` environment variables or a `.env` file at the
repository root. All settings are listed in
[backend/.env.example](backend/.env.example).

| Variable | Default | Purpose |
| --- | --- | --- |
| `SIGNOVA_CORS_ORIGINS` | Vite dev origins | Browser origins allowed to call the API and open the WebSocket |
| `SIGNOVA_REQUIRED_MODES` | `["alphabet"]` | Modes that must be ready before `/health/ready` passes |
| `SIGNOVA_ALPHABET_CHECKPOINT` | `ml/alphabet/checkpoints/aasl31_best.pth` | Alphabet model weights (add `_SHA256` to pin a digest) |
| `SIGNOVA_WORD_CHECKPOINT` | `ml/words/checkpoints/karsl_vocab.pt` | Word model weights |
| `SIGNOVA_MAX_SESSIONS` | `20` | Maximum number of concurrent sessions |
| `SIGNOVA_MAX_FPS` | `10` | Maximum frame rate per stream |
| `SIGNOVA_IDLE_TIMEOUT_SECONDS` | `900` | Idle time before a session ends |
| `SIGNOVA_CHAT_MODEL` / `_BASE_URL` / `_API_KEY` | unset | Optional OpenAI-compatible model for Ask Signova |

For a frontend on a different origin from the backend, set
`VITE_API_BASE_URL` and `VITE_WS_BASE_URL` at build time. See
[frontend/.env.example](frontend/.env.example).

## API reference

All routes are under `/api/v1`. Routes for an existing session need the
`session_token` as a bearer token.

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health/live` | Liveness probe |
| `GET` | `/health/ready` | Readiness of each recognition mode |
| `GET` | `/models` | Model catalogue and per-mode limits |
| `GET` | `/vocabulary?mode=` | Signs supported by the active checkpoint |
| `GET` | `/sign-library` | Sign Library catalogue (photos and videos) |
| `POST` | `/sessions` | Create a session and receive its token |
| `GET` | `/sessions/{id}` | Current session snapshot |
| `POST` | `/sessions/{id}/capture` | Start or pause frame capture |
| `POST` | `/sessions/{id}/mode` | Switch between `alphabet` and `word` |
| `POST` | `/sessions/{id}/confirm` | Confirm a candidate into the transcript |
| `POST` | `/sessions/{id}/space` | Add a space |
| `PATCH` | `/sessions/{id}/transcript` | Replace the transcript text |
| `POST` | `/sessions/{id}/transcript/clear` | Clear the transcript |
| `GET` | `/sessions/{id}/export` | Download the transcript as text |
| `POST` | `/sessions/{id}/end` | End the session |
| `DELETE` | `/sessions/{id}` | Delete the session |
| `WS` | `/ws/sessions/{id}` | Live frames, acknowledgements and candidates |
| `POST` | `/chatbot/ask` | Ask Signova a question |

## Project structure

```text
Signova/
├── frontend/                   React + TypeScript + Vite client
│   ├── src/
│   │   ├── api/                REST and WebSocket clients, Zod contracts, endpoints
│   │   ├── app/                App router, session controller and reducer
│   │   ├── camera/             Camera hook and single-flight frame sampler
│   │   ├── components/         Shared dialog and status components
│   │   ├── features/
│   │   │   ├── home/           Landing page and mode picker
│   │   │   ├── recognition/    Alphabet and Word translator pages and panels
│   │   │   ├── sign-library/   Searchable sign catalogue UI
│   │   │   ├── transcript/     Transcript editor and actions
│   │   │   └── shared/         Site navigation bar
│   │   ├── styles/             Design tokens and global styles
│   │   └── tests/              Vitest unit tests
│   └── e2e/                    Playwright tests with a simulated camera
│
├── backend/
│   ├── app/
│   │   ├── main.py             App factory: middleware, routers, model warmup
│   │   ├── config.py           SIGNOVA_* settings
│   │   ├── api/                REST routes: health, catalogue, sessions, transcript, library
│   │   ├── ws/live.py          Authenticated live-recognition WebSocket
│   │   ├── services/           Sessions, transcript, recognition, word gate, rate limits
│   │   ├── models/             Alphabet and word model adapters
│   │   ├── schemas/            Pydantic REST and WebSocket schemas
│   │   ├── utilities/          Errors, IDs and clocks
│   │   └── resources/          Sign Library catalogue and alphabet photos
│   └── tests/                  Unit, integration and performance tests
│
├── ml/
│   ├── alphabet/               AASL31 image classifier
│   │   ├── src/                Dataset, training, evaluation, prediction, webcam demo
│   │   ├── configs/            Recorded baseline recipe
│   │   └── reports/            Model card, run summary, notebook and evidence
│   ├── words/                  KArSL temporal classifier
│   │   ├── src/                Landmarks, segmentation, model, training, export
│   │   ├── configs/            Training recipe and ordered sign IDs
│   │   ├── reports/            Model card and Colab experiment
│   │   └── assets/             MediaPipe pose landmarker
│   └── common/assets/          Shared MediaPipe hand landmarker
│
├── Chatbot/                    Ask Signova: retrieval service, API, knowledge base, widget
├── data/                       Labels, source register, EDA reports and dashboard, scripts
├── deploy/                     Production ASGI entry point and Azure deployment script
├── docs/                       Architecture, runbooks and team guides
├── tests/                      Project-wide test runner and cross-module tests
├── scripts/                    Repository checker used by CI
├── .github/                    CI workflow, CI guide and pull-request template
├── Dockerfile                  Two-stage build: web bundle + Python runtime
└── Signova.excalidraw          System design whiteboard
```

Every directory has its own `README.md` describing its contents and owner.
For a file-by-file view, see the
[complete repository tree](docs/architecture/repository-tree.md) and the
[file catalogue](docs/architecture/file-catalog.md).

| Module | Guide | What you'll find |
| --- | --- | --- |
| Frontend | [frontend/README.md](frontend/README.md) | Setup, routes, scripts and integration rules |
| Backend | [backend/README.md](backend/README.md) | Server setup, checkpoints, live protocol and tests |
| Models | [ml/README.md](ml/README.md) | Alphabet and word packages and how they are used |
| Chatbot | [Chatbot/README.md](Chatbot/README.md) | Ask Signova retrieval and optional LLM setup |
| Data | [data/README.md](data/README.md) | Labels, sources, EDA and the offline data lifecycle |
| Docs | [docs/README.md](docs/README.md) | Architecture, runbooks and team agreements |

## Testing and CI

Run the whole project suite from the repository root. It runs the repository
checker, the backend, word-model and cross-module Pytest suites, Vitest,
TypeScript type checking, the production build and Playwright browser tests.

```bash
(cd frontend && npx playwright install chromium)    # first run only
python tests/run_project_tests.py
```

You can also run one suite at a time:

```bash
python -m pytest backend              # backend unit, integration and performance tests
cd frontend && npm test               # frontend unit tests
cd frontend && npm run test:e2e       # browser tests
```

**Continuous integration.** [GitHub Actions](.github/workflows/ci.yml) runs on
every push and on pull requests to `main`. It tests the repository checker and
then runs [`scripts/check_repository.py`](scripts/check_repository.py), which
checks Python syntax, strict JSON, local Markdown links, module guides and the
`.gitignore` policy. Run the same checks locally:

```bash
python3 -B -m unittest discover -s tests/ci -p 'test_*.py' -v
python3 -B scripts/check_repository.py
```

See the [CI guide](.github/CI-GUIDE.md) and the
[CI runbook](docs/runbooks/continuous-integration.md) for details.

## Deployment

The live demo runs on **Azure Container Apps** with one Uvicorn worker and at
most one replica, since sessions are held in memory. The deployment script
checks for both checkpoints, builds the image, pushes it to a private Azure
Container Registry, deploys it and waits until both models report ready.

```bash
bash deploy/azure.sh <azure-region> <registry-name> [docker|acr]
```

The full walkthrough is in the
[Azure deployment guide](docs/runbooks/azure-deployment.md).

## Team

| Member | Responsibility |
| --- | --- |
| **Hisham** | Project lead, integration and QA. Co-owns the backend: live recognition, WebSocket and model adapters |
| **Ali** | Co-owns the backend: REST API, schemas, sessions and transcript |
| **Adham** | Frontend: translator UI, camera, transcript and accessibility |
| **Osama** | Alphabet model: preprocessing, training, evaluation and model card |
| **Bavly** | Word model: temporal segmentation, training, evaluation and model card |
| **Basil** | Data: sources, labels, cleaning, splits and EDA |

Ownership details: [docs/team/ownership.md](docs/team/ownership.md).

## Contributing

1. Create a short-lived branch from `main`, such as `feature/word-segmenter` or
   `docs/model-card`.
2. Keep each change focused on one module. Talk to the owning teammate before
   changing a shared contract, label set or preprocessing step.
3. Run the CI checks above, plus the suites for any module you changed.
4. Open a pull request using the
   [pull-request template](.github/PULL_REQUEST_TEMPLATE.md) and ask the
   module's owner for review.

Never commit datasets, recordings, secrets or model weights. The
`.gitignore` blocks them and CI fails if any are tracked. For the full process,
see the [Git workflow](docs/team/git-workflow.md) and
[handoffs](docs/team/handoffs.md).

## License and acknowledgements

Signova's source code is released under the [MIT License](LICENSE).

Dataset examples and third-party assets keep their own terms:

- The [**RGB Arabic Alphabets Sign Language**](https://www.kaggle.com/datasets/muhammadalbrham/rgb-arabic-alphabets-sign-language-dataset)
  dataset trains the alphabet model. The Sign Library's alphabet photos follow
  the [authors' paper](https://arxiv.org/pdf/2301.11932) terms, CC BY-NC-SA 4.0.
- The [**KArSL**](https://hamzah-luqman.github.io/KArSL/) dataset trains the
  word model. Sign Library word videos are public KArSL samples hosted by
  Digital Fingers.
- Google **MediaPipe** provides the hand and pose landmarker models.

Per-item attribution for the Sign Library is in
[frontend/src/features/sign-library/README.md](frontend/src/features/sign-library/README.md).

<div align="center">
<br>
<sub>Built as a graduation project, for a more accessible conversation.</sub>
</div>
