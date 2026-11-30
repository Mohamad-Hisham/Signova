# ml/alphabet

Owner: **Osama**.

This package contains the AASL31 full-frame image classifier and its dataset preparation, training, evaluation, threshold search, and inference code. The original Colab notebook records the executed training run. [Training notebook](reports/evidence/aasl31_full_frame_baseline_v1/Untitled13.ipynb)

| Area | Current contents |
|---|---|
| `configs/` | Recorded baseline recipe and split lineage. |
| `src/` | Dataset/split handling, training, evaluation, prediction, shared camera preprocessing, and webcam experiment. |
| `reports/` | Model card, run summary and aggregate evaluation evidence. |
| `checkpoints/` | Local checkpoint and class map; ignored by Git and not for ordinary repository commits. |
| `tests/` | Model acceptance plan and links to the backend adapter checks. |

## Current baseline

The model is MobileNetV3-Small trained on 31 image labels from the Kaggle RGB Arabic Alphabets Sign Language dataset. The notebook reports test accuracy **0.9324**, balanced accuracy **0.9307**, and macro-F1 **0.9300** on 1,227 held-out images. The new source refactor has not been run to reproduce those historical scores. The split is disjoint by filename numeric suffix; that suffix has not been verified as signer identity, so signer-independent generalization is not established.

Training was run in Colab on a Tesla T4. The lock file is intentionally not presented as tested; exact local inference latency, webcam accuracy, unknown-sign rejection and temporal/word capability are not established.

## Data and asset handling

The split manifest records paths and labels for the public source dataset. Keep the checkpoint and class map as local files under `checkpoints/`, which Git ignores. The camera runtime uses the shared hand-landmarker task under `ml/common/assets/`. The dataset listing identifies the dataset license as CC BY-SA 4.0.

## Single-image inference

From the repository root, with the alphabet dependencies installed:

```python
from pathlib import Path
from PIL import Image
from ml.alphabet.src.predict import AlphabetPredictor

predictor = AlphabetPredictor(Path("ml/alphabet/checkpoints/aasl31_best.pth"))
with Image.open("path/to/sign.jpg") as image:
    result = predictor.predict(image)
print(result["label"], result["arabic"], result["score"])
```

The score is an uncalibrated model score.

Run the local experiment from the repository root with `python -m ml.alphabet.src.webcam_experiment` after installing the optional dependencies in `requirements-webcam.in`.

## Backend camera integration

The Signova backend runs the AASL31 checkpoint on camera JPEGs. It shares the
hand detector, crop geometry, score filter and classifier transform with the
local webcam experiment. The backend requires manual confirmation. Webcam
accuracy and neutral-sign recognition remain unverified. [Backend setup](../../backend/README.md)

## Source refactor commands

The code refactor has not been run to reproduce the historical scores. From the repository root, after installing the dependencies, a new run can use the saved split manifest and a local dataset root:

```powershell
python -m ml.alphabet.src.train --manifest ml/alphabet/reports/evidence/aasl31_full_frame_baseline_v1/manifest.csv --data-root "<path to RGB ArSL dataset>" --output-dir ml/alphabet/runs/aasl31_new_run
python -m ml.alphabet.src.evaluate --manifest ml/alphabet/reports/evidence/aasl31_full_frame_baseline_v1/manifest.csv --data-root "<path to RGB ArSL dataset>" --checkpoint ml/alphabet/runs/aasl31_new_run/aasl31_best.pth --output-dir ml/alphabet/runs/aasl31_new_run/evaluation
```

Replace the placeholder with the folder that directly contains the 31 class directories. Runs under `ml/alphabet/runs/` are local and ignored by Git. These commands are documented but were not executed in this migration.

The notebook's validation-only threshold analysis can be repeated with `python -m ml.alphabet.src.decision --manifest <manifest.csv> --data-root "<RGB ArSL dataset>" --checkpoint <checkpoint.pth> --output <decision_policy.json>`. Its output is exploratory because it is derived from validation data.
