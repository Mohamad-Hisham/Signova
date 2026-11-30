# KArSL word classifier Version 1

The notebook's final export, `karsl_vocab.pt`, classifies 30 isolated KArSL signs. The architecture standardizes 322 features at 32 time steps, then uses a linear projection, residual one-dimensional convolution, two-layer bidirectional LSTM and attention pooling. The class indices follow the configured sign-ID order. [Training recipe](../configs/karsl_vocab_v1.json) · [Vocabulary](../../../data/labels/karsl_100_vocab.json)

| Evaluation in the original notebook | Clips | Recorded mean accuracy |
|---|---:|---:|
| 100-sign leave-one-signer-out | 2,400 | 74.2% |
| 30-sign leave-one-signer-out | 720 | 95.7% |

The notebook trained three folds with one of the three available signers held out in each fold. It trained the final 30-class export using all three signers. The 30-sign vocabulary was chosen after the 100-sign experiment, so the smaller-vocabulary result is exploratory. [Original experiment and confusion plots](karsl_vocab_v1.ipynb)

The browser integration uses unmirrored color frames reduced to a maximum side of 480 pixels. It collects a segment after three active hand observations and completes it after approximately 333 ms without a detected raised hand. Each observation contains 17 pose landmarks, 21 landmarks per hand and a two-entry presence mask. The classifier uses an uncalibrated softmax threshold of 0.60 for rejection. The application requires manual confirmation.

Browser capture operates up to 10 fps. The offline extractor sampled approximately 15 fps from 30 fps clips. Accuracy, rejection rates and repeat-sign behavior for browser captures remain unmeasured. The recorded accuracy is limited to the original isolated-clip evaluation. The checkout needs the original `karsl_vocab.pt` to verify its trained predictions and checksum.
