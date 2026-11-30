# KArSL training configuration

`karsl_vocab_v1.json` preserves the notebook's selected KArSL archive, signers, clip sampling, training parameters and ordered 30-class sign IDs. The notebook reads this file for both evaluation and checkpoint export. The bilingual source vocabulary is shared with data engineering. [Training configuration](karsl_vocab_v1.json) · [KArSL vocabulary](../../../data/labels/karsl_100_vocab.json)

The inference code reads the class order, normalization state and segmentation metadata from the loaded checkpoint. The backend maps each trusted sign ID to its Arabic display text.
