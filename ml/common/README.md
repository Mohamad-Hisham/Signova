# ml/common

Owner: **Osama and Bavly jointly; Hisham coordinates**.

Shared hand landmark asset and model interface documentation.

| Boundary | Responsibility |
|---|---|
| Receives | Demonstrated identical semantics agreed by both model owners. |
| Produces | A shared detector asset and common interface references. |
| Consumers and dependencies | Independent model packages and compatibility checks. |
| Never store here | Premature shared dimensions, unified label maps, common normalization assumptions or cross-session state. |

## Directory contents

| Entry | Purpose |
|---|---|
| [assets/hand_landmarker.task](assets/hand_landmarker.task) | MediaPipe Hand Landmarker from the original word bundle, also used by alphabet recognition. |
| [contracts/](contracts/README.md) | Shared evidence/manifest meaning documentation. |
| [evaluation/](evaluation/README.md) | Reserved common metric/report convention documentation. |
| [preprocessing/](preprocessing/README.md) | Reserved common deterministic-operation documentation. |
| `README.md` | This directory guide: owner, inputs/outputs, consumers, exclusions and child-file responsibilities. |
