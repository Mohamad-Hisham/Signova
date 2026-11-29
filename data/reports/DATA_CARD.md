# Signova Dataset Card

**Status:** Active Release Specification (v1.0.0)  
**Tracks:** Track 1 (Arabic Alphabets — 31/32 Classes) & Track 2 (KArSL-100 Words — 100 Classes)  
**Detailed EDA & Cleaning Audit:** See [EDA_AND_CLEANING_REPORT.md](EDA_AND_CLEANING_REPORT.md).  
**Interactive EDA Notebooks:**
- Track 1 (Alphabet EDA): [`eda/Track1_Alphabets_EDA.ipynb`](eda/Track1_Alphabets_EDA.ipynb)
- Track 2 (Words KArSL-100 EDA): [`eda/Track2_Words_KArSL100_EDA.ipynb`](eda/Track2_Words_KArSL100_EDA.ipynb)
- EDA Directory Guide: [`eda/README.md`](eda/README.md)

---

## 1. Dataset Scope & Sources

| Track | Dataset | Classes / Size | Modalities | Source Reference |
|---|---|---|---|---|
| **Track 1 (Alphabets)** | AASL-31 (Kaggle RGB Arabic Alphabets) | 31 Classes / `7,856` RGB images (`5,456` Train / `1,173` Val / `1,227` Test) | Static RGB (`224×224`, ImageNet norm) | [sources.json](../source_register/sources.json) |
| **Track 2 (Words)** | KArSL-100 (King Abdulaziz University, IDs `71–170`) | **100 Full Word Classes Trained** (`2,400` clips · `74.2%` LOSO) + 31 Medical Slice (`95.7%` LOSO) | RGB Video (`MAX_SIDE=480`, `FRAME_SKIP=2`) + Holistic Keypoints | [KArSL Official](https://hamzah-luqman.github.io/KArSL/) |

---

## 2. Quality Filtering & Cleaning Rules

To ensure production readiness for phone/webcam deployment, raw media underwent automated filtering via [`data/scripts/clean.py`](../scripts/clean.py):
1. **Corruption & Decode Check:** Zero-byte and unreadable image/video files are automatically dropped.
2. **Blur Rejection:** Images with Laplacian Variance `< 40.0` are quarantined to prevent blurred finger geometry from degrading CNN/MediaPipe extraction.
3. **Exposure Filtering:** Extreme dark (`HSV-V < 25`) and overexposed (`HSV-V > 240`) images are excluded.
4. **Deduplication:** Exact MD5 hashes and Perceptual Hash (`pHash`, Hamming distance `<= 4`) clusters remove burst-shot near-duplicates.
5. **Video Integrity (KArSL-100):** Video clips shorter than `15` frames or with corrupted decode streams are excluded.
6. **Geometry Preservation:** Non-square mobile/camera frames are resized using **constant-gray Letterbox Padding** (`[128, 128, 128]`) rather than stretching.

---

## 3. Splitting & Anti-Leakage Policy

* **Strategy:** Signer-Independent `GroupKFold` (`70% Train / 15% Validation / 15% Test`).
* **Guarantee:** Signers and recording sessions present in `Test` are strictly absent from `Train` and `Validation`. Duplicate/near-duplicate clusters are grouped prior to splitting.

---

## 4. Label Schema & Model Contracts

* **Alphabet Labels:** Standardized 32-class mapping in [`data/labels/arabic_alphabet_32.json`](../labels/arabic_alphabet_32.json).
* **Pipeline Config:** [`data/configs/pipeline_config.json`](../configs/pipeline_config.json).
* **Governance:** Raw media, local paths, and restricted signer identities are strictly excluded from Git tracking via `.gitignore`.
