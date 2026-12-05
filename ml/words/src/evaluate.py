"""Leave-One-Signer-Out and confusion-matrix evaluation for Version 1."""

import numpy as np

from .dataset import ClipDataset
from .train import predict, train_fold


def run_leave_one_signer_out(
    clips, signs, signers, sign_ids, epochs=40, device=None, *, hidden=96, dropout=0.4
):
    """Hold out each signer in turn, train on the remaining clips, and record predictions for the
    selected vocabulary.

    :param clips: Sequence of extracted landmark clips.
    :param signs: Sign ID per clip.
    :param signers: Signer ID per clip.
    :param sign_ids: Ordered sign IDs defining the evaluation classes.
    :param epochs: Epochs per fold.
    :param device: Optional training device.
    :param hidden: Hidden width of the model.
    :param dropout: Training dropout probability.
    :returns: Aligned arrays of original clip indices, class targets, held-out signer IDs, and
        predicted class indices.
    """
    sign_to_index = {sign: index for index, sign in enumerate(sign_ids)}
    keep = np.array([index for index, sign in enumerate(signs) if sign in sign_to_index])
    labels = np.array([sign_to_index[signs[index]] for index in keep])
    held_signers = np.array([signers[index] for index in keep])
    predictions = np.zeros(len(keep), dtype=int)

    for held_signer in sorted(set(held_signers.tolist())):
        test_indices = held_signers == held_signer
        train_indices = ~test_indices
        model = train_fold(
            clips,
            keep[train_indices],
            labels[train_indices],
            len(sign_ids),
            epochs=epochs,
            device=device,
            hidden=hidden,
            dropout=dropout,
        )
        test_dataset = ClipDataset(
            clips,
            keep[test_indices],
            labels[test_indices],
            train=False,
        )
        predictions[test_indices] = predict(model, test_dataset).argmax(axis=1)

    return keep, labels, held_signers, predictions


def confusion_matrix(true_labels, predicted_labels, class_count):
    """Count valid true and predicted class pairs into a confusion matrix.

    :param true_labels: Sequence of expected zero-based class indices.
    :param predicted_labels: Sequence of predicted indices paired with true_labels.
    :param class_count: Number of classes defining both matrix dimensions.
    :returns: Integer [class_count, class_count] array with true classes as rows and predictions as
        columns.
    """
    matrix = np.zeros((class_count, class_count), dtype=np.int64)
    for true, predicted in zip(true_labels, predicted_labels):
        if 0 <= true < class_count and 0 <= predicted < class_count:
            matrix[true, predicted] += 1
    return matrix
