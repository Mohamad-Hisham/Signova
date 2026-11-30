# tests/integration

Owner: **Hisham with Ali/Adham and model owners**.

Shared integration checks exercise the application with its installed dependencies.

| Boundary | Responsibility |
|---|---|
| Receives | Controlled synthetic flows and later authorized real-model golden cases. |
| Produces | Vocabulary alignment and chatbot API evidence. |
| Consumers and dependencies | Release acceptance and cross-owner defect triage. |
| Never store here | User recordings, model binaries or claims that UI success proves accuracy. |

## Directory contents

| Entry | Purpose |
|---|---|
| [test_model_catalogue_alignment.py](test_model_catalogue_alignment.py) | Loads the trained checkpoints through FastAPI and compares the published vocabulary with the Sign Library. |
| [test_chatbot_api.py](test_chatbot_api.py) | Exercises the help API with local retrieval and tests sources, unsupported questions, and input validation. |
| `README.md` | This directory guide: owner, inputs/outputs, consumers, exclusions and child-file responsibilities. |

## Run the integration checks

```bash
python -m pytest -c backend/pytest.ini -ra tests/integration
```

The browser suite covers the camera-to-preview path, confirmation, and session
handling. The root verifier runs both suites. [Browser tests](../../frontend/e2e/README.md) · [Root verifier](../README.md)
