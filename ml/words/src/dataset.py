"""Version 1 clip dataset built from extracted joints and presence masks."""

import numpy as np
import torch
from torch.utils.data import Dataset

from .preprocessing import (
    SEQ_LEN,
    augment,
    build_features,
    normalize,
    resample_idx,
)


class ClipDataset(Dataset):
    def __init__(self, clips, indices, labels, train=False):
        """Prepare a dataset of selected landmark clips and corresponding classifier targets.

        :param clips: Sequence of clips holding joint coordinates and hand presence masks.
        :param indices: Indices of the selected clips in that sequence.
        :param labels: Integer targets aligned with the selected indices.
        :param train: Whether to apply randomized training transforms.
        :raises ValueError: The index and label counts differ.
        """
        self.clips = clips
        self.indices = np.asarray(indices, dtype=int)
        self.labels = np.asarray(labels, dtype=int)
        self.train = train
        if len(self.indices) != len(self.labels):
            raise ValueError("indices and labels must have the same length")

    def __len__(self):
        """Count the selected clips exposed by this dataset.

        :returns: Number of selected clip indices.
        """
        return len(self.indices)

    def __getitem__(self, position):
        """Normalize a clip, optionally augment it, and resample it into the model's feature sequence.

        :param position: Zero-based position in the selected indices.
        :returns: Pair of a float feature tensor and an integer class target.
        """
        joints, presence = self.clips[int(self.indices[position])]
        joints = normalize(joints, presence)
        presence = presence.copy()
        rng = np.random.default_rng()

        if self.train and len(joints) >= 12:
            start, end = rng.integers(0, 3, 2)
            joints = joints[start:len(joints) - end]
            presence = presence[start:len(presence) - end]

        selected = resample_idx(
            len(joints),
            SEQ_LEN,
            rng if self.train else None,
            0.5 if self.train else 0.0,
        )
        joints = joints[selected]
        presence = presence[selected]
        if self.train:
            joints, presence = augment(joints, presence, rng)

        features = build_features(joints, presence)
        return torch.from_numpy(features), int(self.labels[position])
