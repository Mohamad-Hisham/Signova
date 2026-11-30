# KArSL word recognition

Owner: **Bavly**.

The word model classifies one isolated Arabic sign at a time. The backend collects a segment from unmirrored JPEG frames, then requests a prediction after the signer lowers their hands. The user confirms the resulting candidate.

| Path | Purpose |
|---|---|
| [src/](src/README.md) | Extraction, temporal segmentation, features, model loading, inference and offline training. |
| [configs/karsl_vocab_v1.json](configs/karsl_vocab_v1.json) | Training settings and the exact output order of the 30-word export. |
| [assets/pose_landmarker_lite.task](assets/pose_landmarker_lite.task) | Version 1 MediaPipe pose extractor. |
| [Shared hand landmarker](../common/assets/hand_landmarker.task) | MediaPipe hand extractor used by both model packages. |
| [reports/](reports/README.md) | Colab experiment and recorded evaluation evidence. |
| [requirements.in](requirements.in) | Dependencies for owner training and inference. |

The notebook exported the trained classifier to `KArSL_landmarks/karsl_vocab.pt` in the author's Drive. Copy the trusted export to the local, Git-ignored `ml/words/checkpoints/karsl_vocab.pt` for the backend's default configuration. The checkout contains the model code and both MediaPipe assets. The trained word classifier has to be supplied separately.

The checkout's MediaPipe Tasks and checkpoint loader were exercised with Python 3.14, CPU PyTorch 2.15.0, NumPy 2.4.6, OpenCV 5.1.0 and MediaPipe 1.2.3. For the application, use the backend inference environment and artifact settings. For preparation and training, use the Colab experiment and the original KArSL archives or trusted landmark caches. [Backend setup](../../backend/README.md) · [Colab experiment](reports/karsl_vocab_v1.ipynb)
