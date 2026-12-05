"""Offline training helpers for the Version 1 KArSL prototype."""

import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader

from .dataset import ClipDataset
from .model import ArSLNet


@torch.no_grad()
def predict(model, dataset, device=None, batch_size=128):
    """Run evaluation batches without gradients and collect softmax output in dataset order.

    :param model: Trained word classifier.
    :param dataset: Dataset yielding feature sequences and labels.
    :param device: Optional device. Defaults to the model's device.
    :param batch_size: Maximum examples per inference batch.
    :returns: NumPy array with one probability row per dataset item.
    """
    model.eval()
    device = device or next(model.parameters()).device
    probabilities = []
    loader = DataLoader(dataset, batch_size=batch_size)
    for features, _ in loader:
        probabilities.append(
            torch.softmax(model(features.to(device)), dim=1).cpu().numpy()
        )
    return np.concatenate(probabilities)


def train_fold(
    clips,
    train_indices,
    train_labels,
    class_count,
    epochs=40,
    device=None,
    hidden=96,
    dropout=0.4,
    evaluation=None,
):
    """Compute training feature statistics and fit a word model with augmentation, optionally reporting
    held-out accuracy.

    :param clips: Sequence of cached landmark clips.
    :param train_indices: Indices of clips to train on.
    :param train_labels: Class targets aligned with train_indices.
    :param class_count: Number of output classes.
    :param epochs: Training epochs.
    :param device: Optional PyTorch device.
    :param hidden: Hidden width of the word classifier.
    :param dropout: Dropout probability.
    :param evaluation: Optional pair of held-out indices and targets for reporting every ten epochs.
    :returns: Trained PyTorch word model with feature normalization statistics.
    """
    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    torch.manual_seed(0)
    np.random.seed(0)

    feature_batches = []
    reference_dataset = ClipDataset(
        clips,
        train_indices,
        train_labels,
        train=False,
    )
    for position in range(0, len(reference_dataset), 2):
        features, _ = reference_dataset[position]
        feature_batches.append(features.numpy())

    model = ArSLNet(
        n_cls=class_count,
        hid=hidden,
        p=dropout,
    ).to(device)
    feature_mean = np.concatenate(feature_batches).mean(axis=0)
    feature_std = np.maximum(
        np.concatenate(feature_batches).std(axis=0),
        1e-2,
    )
    model.mu.copy_(torch.from_numpy(feature_mean))
    model.sd.copy_(torch.from_numpy(feature_std))

    train_dataset = ClipDataset(
        clips,
        train_indices,
        train_labels,
        train=True,
    )
    loader = DataLoader(
        train_dataset,
        batch_size=64,
        shuffle=True,
        num_workers=2,
        drop_last=True,
    )
    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=2e-3,
        weight_decay=5e-2,
    )
    scheduler = torch.optim.lr_scheduler.OneCycleLR(
        optimizer,
        max_lr=2e-3,
        total_steps=epochs * len(loader),
    )
    criterion = nn.CrossEntropyLoss(label_smoothing=0.1)

    for epoch in range(1, epochs + 1):
        model.train()
        for features, labels in loader:
            features = features.to(device)
            labels = labels.to(device)
            optimizer.zero_grad()
            loss = criterion(model(features), labels)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            scheduler.step()

        if evaluation is not None and epoch % 10 == 0:
            eval_indices, eval_labels = evaluation
            eval_dataset = ClipDataset(
                clips,
                eval_indices,
                eval_labels,
                train=False,
            )
            predictions = predict(model, eval_dataset, device).argmax(axis=1)
            accuracy = (predictions == eval_labels).mean()
            print(f"epoch {epoch}: held-out accuracy {accuracy * 100:.1f}%")

    return model
