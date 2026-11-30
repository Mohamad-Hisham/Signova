# ml

Owner: **Osama and Bavly; Hisham coordinates boundaries**.

Alphabet and word model source, training evidence and shared detector assets.

| Boundary | Responsibility |
|---|---|
| Receives | Basil approved data releases and exact owner task requirements. |
| Produces | Independent inference releases and evaluation evidence. |
| Consumers and dependencies | backend/ dedicated adapters and artifacts/ release descriptions. |
| Never store here | API route handlers, transcript persistence, frontend imports or a combined classifier. |

## Directory contents

| Entry | Purpose |
|---|---|
| [alphabet/](alphabet/README.md) | AASL31 image classifier and training evidence. |
| [common/](common/README.md) | Shared hand detector and common contract documentation. |
| [words/](words/README.md) | KArSL temporal classifier, landmark extraction and training notebook. |
| `README.md` | This directory guide: owner, inputs/outputs, consumers, exclusions and child-file responsibilities. |

## Independent scientific packages

The backend loads each classifier through its own predictor and preprocessing code. Both pipelines use the same MediaPipe hand detector asset with task-specific settings. Run commands from the repository root and place trusted trained checkpoints in the documented local directories. The adapter boundary is defined in [backend/app/models/base.py](../backend/app/models/base.py).
