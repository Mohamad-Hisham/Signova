# ml/words/src

Owner: **Bavly**.

Version 1 dataset, model, training, evaluation, prediction, export, preprocessing and decision modules.

| Boundary | Responsibility |
|---|---|
| Receives | KArSL training clips or ordered JPEG capture frames and a trusted Version 1 checkpoint. |
| Produces | Trained checkpoint exports, evaluation results and class probabilities. |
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
| [segmentation.py](segmentation.py) | Per-stream collection, release detection and clipping of a completed sign. |
| [train.py](train.py) | Offline training folds and probability prediction. |
| `README.md` | This directory guide: owner, inputs/outputs, consumers, exclusions and child-file responsibilities. |

For live inference, create one `Detector` and `WordSegmenter` per uninterrupted capture stream. Pass each JPEG and its increasing capture timestamp in milliseconds to `Detector.extract_jpeg`, then pass the result and timestamp to `WordSegmenter.observe`. A completed sequence provides pixel joints with shape `(T, 59, 2)` and a hand-presence mask with shape `(T, 2)`. `WordPredictor.probabilities` resamples the sequence to `(32, 322)` and returns one probability per checkpoint class. Close the detector and discard pending segmentation state when the stream ends or loses continuity.
