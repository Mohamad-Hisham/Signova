# 📊 EDA Notebooks — Signova DEPI 2026

This directory contains two professional Exploratory Data Analysis notebooks, one per track.

## Notebooks

| Notebook | Track | Dataset | Key Metrics |
|----------|-------|---------|-------------|
| [`Track1_Alphabets_EDA.ipynb`](Track1_Alphabets_EDA.ipynb) | Arabic Alphabet Signs | AASL-31 (7,856 imgs · 31 classes) | 93.2% Test Acc · 12 epochs |
| [`Track2_Words_KArSL100_EDA.ipynb`](Track2_Words_KArSL100_EDA.ipynb) | KArSL-100 Word Signs | KArSL-100 (12,682 clips · 3 signers) | 95.7% LOSO (31 medical signs) |

## Track 1 — Arabic Alphabet Signs

**Notebook:** `Track1_Alphabets_EDA.ipynb` (21 cells · ~2 MB with embedded images)

Covers:
- Dataset overview: AASL-31 vs ArASL-54K reference
- Class balance analysis (all 31 classes)
- Sample sign images extracted from dataset ZIP
- Official reference sheet (Signs_32_New.png)
- Train/Val/Test split analysis (GroupKFold, seed=42)
- Image quality audit: blur, exposure, deduplication
- Model feedback: per-class F1 sorted ascending (weakest: Dal, Qaf, Zah)
- Training history curves (12 epochs, real data)
- Confusion matrix (31×31)

**Builder script:** `../scripts/build_eda_letters.py`

## Track 2 — KArSL-100 Word Signs (100 Classes Benchmark)

**Notebook:** `Track2_Words_KArSL100_EDA.ipynb` (26 cells · ~1.6 MB with embedded images)

Covers:
- **Core 100-Word Benchmark Training:** Full ArSLNet model trained on all 100 word classes (Sign IDs 71–170) using 2,400 balanced clips across 3 signers
- **Full 100-Sign LOSO Evaluation:** 74.2% mean accuracy across unseen signers (74× better than 1.0% random chance)
- **100-Sign Performance Spread:** Analysis of the Best 40 signs (12 signs at 100.0%!) and Hardest 15 signs
- **Full 100×100 Confusion Matrix:** Direct evaluation on held-out signers across all 100 classes
- **Specialized Healthcare Application:** Focused evaluation on 31 medical and emergency signs achieving 95.7% LOSO
- Dataset overview: KArSL-100, Microsoft Kinect v2, 12,682 archive clips, 3 signers
- Sample frames from real 1920×1080 Kinect RGB recordings
- Clip length distribution (raw vs after FRAME_SKIP=2)
- Wrist height / REST_Y threshold analysis (-0.48 threshold, 99.5% detection)
- Top confusion pairs (hear → virus / sick)
- LOSO anti-leakage guarantee explanation

**Builder script:** `../scripts/build_eda_words.py`

## Regenerating Notebooks

```bash
# From repo root:
python data/scripts/build_eda_letters.py
python data/scripts/build_eda_words.py
```

> **Note:** Builder scripts embed images as base64 directly in notebook outputs,
> so notebooks render on GitHub without re-running. No external data files needed in the repo.
> All `.jpg`, `.png`, `.mp4` files are gitignored — only the `.ipynb` files are tracked.
