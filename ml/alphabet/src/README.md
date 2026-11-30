# ml/alphabet/src

Owner: **Osama**.

- `dataset.py`: KaggleHub download helper, folder audit, numeric-suffix grouped manifest creation and RGB image loading.
- `model.py`: construct the MobileNetV3-Small model used by the experiment.
- `preprocessing.py`: exact deterministic evaluation/inference transform and train-only augmentation.
- `camera.py`: MediaPipe detector options, hand crop geometry and score filters shared by the backend and webcam experiment.
- `train.py`: refactored training loop with class-weighted cross entropy and best-validation-Macro-F1 checkpoint selection.
- `evaluate.py`: frozen-checkpoint test metrics, per-class report and confusion evidence.
- `decision.py`: validation probability collection and the notebook's exploratory threshold search; not a calibrated policy.
- `audit_hand_detection.py`: notebook-style per-class MediaPipe hand-detection sample audit; not letter recognition accuracy.
- `predict.py`: side-effect-free single-image predictor.
- `webcam_experiment.py`: MediaPipe hand detection/cropping webcam script, explicitly unvalidated.

The [alphabet release template](../../../artifacts/alphabet/RELEASE-TEMPLATE.md) describes the export and release requirements.

The scripts mirror the recorded training recipe. The original notebook is evidence of the historical results, and the scripts have yet to be rerun to reproduce them. [Training notebook](../reports/evidence/aasl31_full_frame_baseline_v1/Untitled13.ipynb)
