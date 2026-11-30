# Signova: start here

Signova targets Arabic Sign Language letters and isolated words from a webcam. The React frontend connects to the FastAPI backend over REST and a live WebSocket. Alphabet recognition runs with the local AASL31 checkpoint. Word recognition requires the exported KArSL checkpoint. [Run and test the backend](backend/README.md)

Start FastAPI on port 8000 and Vite on port 5173 to try both translators, the Sign Library, and Ask Signova. The local frontend forwards API and WebSocket requests to FastAPI. [Run the frontend](frontend/README.md) · [Chatbot setup](Chatbot/README.md)

The existing root README, license, five handbooks, and Excalidraw board are preserved byte for byte. This entry point provides the detailed onboarding that would normally live in the root README. The current workspace is already the repository root; no second nested `signova/` repository is created.

## Start with the contracts

Read [the system overview](docs/architecture/system-overview.md), [runtime flows](docs/architecture/runtime-data-flow.md), and [ownership](docs/team/ownership.md). Then read your module README and the relevant contracts under [docs/contracts](docs/contracts/README.md). Coordinate unresolved interface or scope decisions with Hisham and the affected owners.

The backend selects independent adapters for alphabet and word recognition. Model releases reach the backend team through external artifact storage.

The live path is browser camera → bounded unmirrored JPEG samples → authenticated WebSocket → validation and server preprocessing → selected adapter → candidate preview → explicit confirmation → authoritative RAM transcript → browser snapshot. Automatic word completion requires evaluated release evidence and joint acceptance. Pause discards pending evidence; it never classifies a final buffered clip.

## Ownership

| Member | Primary responsibility | Start directory |
|---|---|---|
| Hisham | Backend with Ali, including live frames, recognition and model adapter implementation. Also owns architecture, integration, QA and final acceptance. | `backend/`, `docs/`, `tests/` |
| Basil | Rights, intake, cleaning, labels, groups/splits, dataset releases and lineage | `data/`, `docs/datasets/` |
| Osama | Alphabet model, its preprocessing, evaluation and release | `ml/alphabet/`, `artifacts/alphabet/` |
| Bavly | Word model, temporal requirements, boundary evidence and release | `ml/words/`, `artifacts/words/` |
| Ali | Backend with Hisham, including REST and WebSocket contracts, sessions and transcript behavior. | `backend/`, `docs/contracts/` |
| Adham | Frontend, camera lifecycle, preview, transcript editor, copy/download and recovery UX | `frontend/` |

The package directory is `ml/words/`, but the public API mode is exactly `word`. Both models retain separate label maps, shapes, preprocessing and scientific acceptance.

## Product and retention boundaries

The planned surfaces are Homepage, Live Translator with Alphabet and Word modes, Recognition Preview, Confirmed Transcript with editing/copy/download/clear, Sign Library, and About/Help. Only confirmed backend items alter transcript text. English uses an approved mapping; the v1 wire schema currently lacks its delivery mechanism, which remains an explicit release decision.

Active sessions and confirmed transcripts exist temporarily in backend RAM. The browser renders snapshots and keeps drafts in tab memory. Opted-in tab recovery may use bounded `sessionStorage`; it is disabled by default. There is no database, Redis, account system, cloud transcript history, default recording, automatic training collection, unrestricted sentence translation, grammar generation, or ASL model. One backend process, one worker and one replica are required by the RAM design. Restart can destroy every active session.

## Where to go next

| Location | Contents |
|---|---|
| `docs/` | Architecture, exact REST/WebSocket contracts, model/data/vocabulary boundaries, decisions, team handoffs and runbooks |
| `frontend/` | React translator, camera capture, model catalogue and transcript workspace |
| `backend/` | FastAPI routes, session services, live transport, alphabet and word adapters, and tests |
| `ml/` | Independent alphabet and word model pipelines, training evidence and shared detector assets |
| `data/` | Offline engineering metadata and script placeholders; ignored local payload areas |
| `artifacts/` | Model-release requirements, cards and external release references; no weights or fake releases |
| `Chatbot/` | Project help knowledge, LangChain retrieval, model integration, and widget |
| `tests/` | Project-wide test runner, integration tests, and repository checks |
| `scripts/`, `.github/` | Repository checker, GitHub Actions workflow and pull-request template |

See the [complete repository tree](docs/architecture/repository-tree.md), [every-file catalogue](docs/architecture/file-catalog.md), and [integration checklist](docs/runbooks/integration-checklist.md).

Final project deadline: **December 1, 2026**. Weekly meeting: Tuesday, **10:00 PM or 11:00 PM Cairo time**, exact start TBD. Historical handbook schedules are planning references, not evidence of completed work. Hisham must reconcile conflicting intermediate dates.

Repository CI checks branch pushes, PR merge revisions targeting main, and pushes to main after merging. See the [local checks and GitHub smoke tests](docs/runbooks/continuous-integration.md).
