# Signova — Exploratory Data Analysis (EDA) & Data Cleaning Audit Report

**Project:** Signova Arabic Sign Language Recognition (DEPI Graduation Project 2026)  
**Scope:** Track 1 (Arabic Alphabets — 32 Classes) & Track 2 (KArSL-100 Words — 100 Classes)

---

## 1. Executive Summary

Real-world sign language deployment on mobile/webcam cameras fails when models are trained on uncurated raw datasets. Before releasing datasets to the modeling teams, our Data Engineering pipeline performed a comprehensive **Exploratory Data Analysis (EDA)** and **Multi-Stage Quality Quarantine** to remove corrupted, blurry, overexposed, duplicated, and incomplete samples that would otherwise degrade generalization and inflate validation scores.

---

## 2. Quality Issues Discovered & Cleaning Pipeline (How Bad Data Was Removed)

### A. Static Image Quality Audit (Track 1: ArASL & Kaggle RGB)
| Defect Category | Detection Method | Threshold / Rule | Action Taken | Why It Protects the Model |
|---|---|---|---|---|
| **Corrupted / Unreadable Files** | OpenCV `imdecode` + byte-size check | `size == 0` or `img is None` | **Removed & Logged** | Prevents training pipeline crashes during batch loading. |
| **Motion Blur / Out-of-Focus** | Laplacian Variance ($\sigma^2(\nabla^2 I)$) | `Laplacian Var < 40.0` | **Quarantined / Removed** | Blurry hand edges destroy finger contours and cause MediaPipe landmark failure. |
| **Extreme Dark / Overexposed** | HSV Value Channel Mean (`V`) | `V < 25` or `V > 240` | **Quarantined / Removed** | Washed-out skin tones lose finger separation and palm geometry. |
| **Exact & Burst-Shot Duplicates** | MD5 Hash + Perceptual Hash (`pHash`) | `Hamming Distance <= 4` | **Deduplicated** | Prevents identical/near-identical frames from leaking across Train/Test splits. |
| **Fake RGB (Grayscale Replicated)** | Channel variance check (`R==G==B`) | `max(|R-G|, |G-B|) == 0` | **Flagged / Audited** | Verified 100% of ArASL & Kaggle RGB samples are genuine 3-channel RGB. |
| **Aspect Ratio Distortion** | Width/Height ratio scan (`9:16` vs `1:1`) | Non-square aspect ratios | **Letterbox Padding** | Naive stretching distorts finger angles by ~43%; constant-gray letterboxing preserves anatomy. |

### B. Video & Temporal Sequence Audit (Track 2: KArSL-100 — Sign IDs 71–170)
| Defect / Audit Item | Detection Method | Threshold / Rule | Action Taken | Why It Protects `ArSLNet` |
|---|---|---|---|---|
| **No-Pose / Failed Extraction** | MediaPipe Pose + Hand Landmarker (`0.10.33`) | `extract_video(...) is None` | **Dropped (`no pose`)** | Clips without detected upper-body pose teach empty zero-tensors to the model. |
| **Hand Presence Ratio** | `present.any(1).mean()` per clip | Tracked across `MAX_SIDE=480`, `FRAME_SKIP=2` | **Audited & Logged** | Ensures hands are actually visible during the active signing window. |
| **Wrist Height & Rest Segmentation** | `wrist_rel_y` relative to shoulder line (`REST_Y`) | Active signing vs resting arms | **Segmented / Audited** | Separates active sign strokes from idle arms hanging down. |
| **Repetition Imbalance** | Filename regex `signer_sign_timestamp` | `REPS = 8` evenly spaced clips (`pick()`) | **Balanced Sampling** | Prevents over-represented signs from dominating cross-entropy loss across the 3 signers (`01`, `02`, `03`). |
| **Truncated / Broken Streams** | `cv2.VideoCapture` decode & frame count | `frames < 15` or decode errors | **Quarantined** | Broken `.mp4` clips inside `0071-0170.7z` are excluded before `.pkl` landmark caching. |

---

## 3. Class Harmonization & Model Feedback Loop

* **Track 1 (Alphabets — `AASL-31` Baseline):**
  * **Active Training Release:** `7,856` genuine RGB images across **31 classes** (`muhammadalbrham/rgb-arabic-alphabets-sign-language-dataset`, CC BY-SA 4.0). *(ArASL-54K was also audited as a secondary 32-class reference).*
  * **Split Allocation:** Grouped by filename numeric suffix (`seed=42`, 0 group overlap): **`5,456` Train / `1,173` Val / `1,227` Test**.
  * **Baseline Performance & Error-Driven Data Needs:** `MobileNetV3-Small` achieved **93.24% Test Accuracy** (`0.9300` Macro-F1). Error analysis identified the lowest-F1 classes requiring targeted data acquisition/augmentation: **Dal (`0.824`), Qaf (`0.844`), Zah (`0.848`), Hah (`0.867`), Tah (`0.868`), Thal (`0.875`), and Theh (`0.899`)**.
  * **Known Split Caveat:** Numeric filename suffixes prevent exact image-burst leakage, though true signer-ID verification remains an open data-collection priority.
* **Track 2 (Words — `KArSL-100`):**
  * **Core Full-Scale Training:** Successfully trained `ArSLNet` on the **complete 100 isolated sign words** (`IDs 71–170`) across `3` professional signers (`01`, `02`, `03`) using 2,400 balanced clips evaluated via **Leave-One-Signer-Out (LOSO)**.
  * **100-Sign Benchmark Performance:** Reached **74.2% Mean LOSO Accuracy** across unseen signers (74× better than 1.0% random chance). 12 signs achieved 100% perfect accuracy, and 40 signs achieved ≥83.3%.
  * **Application Domain Specialization:** A focused healthcare slice of 31 medical and emergency signs was separately evaluated, reaching **95.7% LOSO Accuracy** for clinical reception deployment.

---

## 4. Dedicated Track-Specific EDA Notebooks

For full interactive charts, real training curves, confusion matrices, and embedded visual examples:
- 📖 **Track 1 Notebook:** [`eda/Track1_Alphabets_EDA.ipynb`](eda/Track1_Alphabets_EDA.ipynb) — 21 cells covering AASL-31 class distributions, sample signs grid, 31×31 confusion matrix, and MobileNetV3-Small training history.
- 🤲 **Track 2 Notebook:** [`eda/Track2_Words_KArSL100_EDA.ipynb`](eda/Track2_Words_KArSL100_EDA.ipynb) — 26 cells covering full 100-word benchmark training (74.2% LOSO), 100-class performance spread, full 100×100 confusion matrix, and 31-sign medical application evaluation (95.7% LOSO).
- 📁 **EDA Directory Guide:** [`eda/README.md`](eda/README.md)

---

## 5. Zero-Leakage Splitting Strategy (`GroupKFold` by Signer)

Random splitting in sign language datasets creates **data leakage**: the model memorizes the signer's skin tone, clothing, rings, and room background, scoring **~98–99% in lab tests** while dropping to **~41% on new mobile users**.

* **Our Solution:** All splits (`70% Train / 15% Val / 15% Test`) are generated using **Signer-Independent Grouping (`split.py`)**, guaranteeing **0% signer/session overlap** between training and final evaluation.

---

## 6. Reproducible Tooling

All cleaning, auditing, splitting, and validation rules are automated in [`data/scripts/`](../scripts/README.md) and configured via [`data/configs/pipeline_config.json`](../configs/pipeline_config.json).
