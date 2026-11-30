# backend/app/models

Owner: **Hisham; Osama/Bavly review their adapters**.

Common adapter boundary for alphabet and word recognition.

| Boundary | Responsibility |
|---|---|
| Receives | Trusted owner releases, exact recipes, validated samples and per-stream context. |
| Produces | Normalized prediction evidence and per-mode startup/readiness outcomes. |
| Consumers and dependencies | recognition service, startup and model golden/parity acceptance. |
| Never store here | Fake release fallback, browser-selected model paths, mixed maps or training imports in predictors. |

## Directory contents

| Entry | Purpose |
|---|---|
| [alphabet.py](alphabet.py) | Load the AASL31 checkpoint and evaluate cropped hand images. |
| [base.py](base.py) | Define adapter interfaces, validate predictions and track available modes. |
| [fake.py](fake.py) | Reserve an explicitly labeled deterministic development adapter for later software integration. |
| [word.py](word.py) | Load the KArSL checkpoint and classify completed signs using per-stream pose and hand detection. |
| `README.md` | This directory guide: owner, inputs/outputs, consumers, exclusions and child-file responsibilities. |
