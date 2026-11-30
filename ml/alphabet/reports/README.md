# ml/alphabet/reports

Owner: **Osama**.

This directory holds the model card, original notebook and evidence for the AASL31 full-frame baseline.

| Entry | Purpose |
|---|---|
| [MODEL_CARD.md](MODEL_CARD.md) | Scope, training/evaluation results, limitations and outstanding acceptance evidence. |
| [RUN_SUMMARY_AASL31.md](RUN_SUMMARY_AASL31.md) | Run provenance and measured results. |
| [Baseline evidence](evidence/aasl31_full_frame_baseline_v1/README.md) | Original notebook, aggregate metrics, training history and split lineage. |

The test scores describe the frozen full-frame image classifier on the recorded test partition. They do not establish independent signer, webcam-crop, continuous signing, or deployment performance. The validation threshold experiment is not calibrated and must not be represented as test accuracy.
