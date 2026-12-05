# AASL31 baseline evidence bundle

The CSVs contain aggregate evaluation and training metrics and the split manifest from the local Colab export. The original notebook retains the run's recorded outputs. [Training notebook](Alphabet.ipynb)

`PROVENANCE.json` records the notebook/checkpoint SHA-256 identifiers and file inventory. See `../../RUN_SUMMARY_AASL31.md` for methods, metrics and limitations. PNG figures are locally present but remain ignored by the repository-wide media rule unless maintainers approve a path-specific exception.

## Training notebook functions

The notebook is the checksummed record of the original Colab run. Cell numbers below count all cells from the top of the notebook, starting at one.

| Cell | Function | Inputs and behavior | Output |
| --- | --- | --- | --- |
| 6 | `ManifestImageDataset.__init__` | Stores a manifest DataFrame with `image_path` and integer `target` columns and a transform that accepts a PIL RGB image. | Initializes the dataset instance. |
| 6 | `ManifestImageDataset.__len__` | Reads the manifest held by the dataset. | Number of image rows. |
| 6 | `ManifestImageDataset.__getitem__` | Uses a zero-based row position to open the image, convert it to RGB, and apply the dataset transform. | Pair of the transformed image and integer class target. |
| 7 | Class-order sort callback | Takes a `(name, index)` pair from `class_to_idx` and selects the index to restore checkpoint class order. | Integer sort key. |
| 7 | `ManifestDataset.__init__` | Stores the evaluation DataFrame and the RGB image transform. | Initializes the evaluation dataset instance. |
| 7 | `ManifestDataset.__len__` | Reads the evaluation DataFrame held by the dataset. | Number of evaluation rows. |
| 7 | `ManifestDataset.__getitem__` | Looks up the supplied zero-based row position, opens the image as RGB, and applies the evaluation transform. | Pair of the transformed image and integer class target. |
| 9 | `ValDataset.__len__` | Reads `val_df` from the surrounding validation setup. | Number of validation rows. |
| 9 | `ValDataset.__getitem__` | Uses index `i` to load an RGB image from `val_df` and applies the validation transform. | Pair of the transformed image and integer class target. |
| 9 | Class-order sort callback | Takes a `(name, index)` pair from `class_to_idx` and selects the index to align threshold evaluation with the classifier. | Integer sort key. |
| 11 | `crop_largest_hand` | Takes an RGB frame and detected hand landmarks, builds padded square pixel boxes clipped to the frame, and selects the largest valid box. | Pair of the RGB crop and `(left, top, right, bottom)` box, or `(None, None)` when no valid crop exists. |
| 11 | Hand-box area callback | Takes a candidate pixel box and multiplies its width by its height to rank crops. | Crop area in square pixels. |
