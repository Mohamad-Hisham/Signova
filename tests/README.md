# tests

Owner: **Hisham; producer/consumer owners supply acceptance evidence**.

Shared project verification, integration tests, and safe fixture policy.

| Boundary | Responsibility |
|---|---|
| Receives | Central contracts, synthetic CI cases and reviewed end-to-end requirements. |
| Produces | Repository, backend, model, frontend, and browser test results. |
| Consumers and dependencies | All modules and final acceptance. |
| Never store here | Private user data, model binaries or fake performance evidence. |

## Directory contents

| Entry | Purpose |
|---|---|
| [ci/](ci/README.md) | Implemented repository-checker tests with no application imports. |
| [contracts/](contracts/README.md) | Future producer/consumer schema and version consistency scenarios. |
| [fixtures/](fixtures/README.md) | Shared safe fixture planning and future immutable permitted references. |
| [integration/](integration/README.md) | Cross-module checks for the trained vocabulary, library, and help API. |
| [run_project_tests.py](run_project_tests.py) | Runs shared and module test suites, type checking, and the frontend build. |
| `README.md` | This directory guide: owner, inputs/outputs, consumers, exclusions and child-file responsibilities. |

## Run the project tests

From the repository root with the backend, model, chatbot, and frontend
dependencies installed, run the shared verifier with the Python environment that
runs Signova. Install the Playwright Chromium browser before the browser stage.
The verifier uses the frontend's Playwright configuration, which starts the
development servers with Uvicorn and npm or reuses a running local pair.

```bash
python tests/run_project_tests.py
python tests/run_project_tests.py --word-clip /absolute/path/hospital_92_signer01.mp4 --external-media
```

Pass `--node /path/to/node` when Node.js is outside your shell's `PATH`. The
first command exercises the unavailable-video flow. The second also exercises
hosted playback and trained word recognition from the approved sample. The
runner reports any skipped tests, including the alignment check when a model
checkpoint is absent and browser word recognition when the sample is absent.
The browser tests replay permitted fixtures, and the latency checks use a local
worker. These tests establish integration behavior with those inputs. [Browser fixture setup](../frontend/e2e/README.md) · [Backend test guide](../backend/tests/README.md)
