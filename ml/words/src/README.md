# ml/words/src

Owner: **Bavly**.

Version 1 dataset, model, training, evaluation, prediction, export, preprocessing and decision modules.

| Boundary | Responsibility |
|---|---|
| Receives | Frozen dataset/mapping/recipe plus explicitly assigned future implementation. |
| Produces | Future scientific pipeline and side-effect-free inference package. |
| Consumers and dependencies | Owner tests/reports, artifact release and Ali adapter. |
| Never store here | Inference imports of training entrypoints, transcript writes, live collection or model binaries. |

## Directory contents

| Entry | Purpose |
|---|---|
| [dataset.py](dataset.py) | Clip dataset and train/evaluation sample selection. |
| [decision.py](decision.py) | Top-class and minimum-confidence rejection policy. |
| [evaluate.py](evaluate.py) | Leave-one-signer-out and confusion-matrix helpers. |
| [export.py](export.py) | PyTorch checkpoint assembly. |
| [model.py](model.py) | Independent temporal word model architecture and checkpoint loader. |
| [predict.py](predict.py) | Side-effect-free checkpoint inference wrapper. |
| [preprocessing.py](preprocessing.py) | MediaPipe extraction, normalization and 322-feature recipe. |
| [train.py](train.py) | Offline training folds and probability prediction. |
| `README.md` | This directory guide: owner, inputs/outputs, consumers, exclusions and child-file responsibilities. |
