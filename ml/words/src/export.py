"""Build a Version 1 PyTorch checkpoint package."""

import torch

from .preprocessing import FEATURE_DIM, PAD, REST_Y, SEQ_LEN


def save_checkpoint(model, path, classes, sign_ids, test_accuracy,
                    rest_y=REST_Y, pad=PAD, hidden=96, dropout=0.4):
    """Save a Version 1 word checkpoint with CPU weights and the metadata required to reproduce
    inference.

    :param model: Trained PyTorch word model.
    :param path: Path at which to write the checkpoint.
    :param classes: Ordered class names.
    :param sign_ids: Ordered dataset sign IDs aligned with classes.
    :param test_accuracy: Held-out accuracy to record with the export.
    :param rest_y: Wrist-height threshold used by segmentation.
    :param pad: Frame padding used around a segment.
    :param hidden: Model hidden width used during training.
    :param dropout: Dropout rate used by the model.
    :returns: The checkpoint dictionary written to disk.
    """
    checkpoint = {
        "state_dict": {name: value.cpu() for name, value in model.state_dict().items()},
        "classes": list(classes),
        "sign_ids": list(sign_ids),
        "hid": hidden,
        "p": dropout,
        "feature_dim": FEATURE_DIM,
        "seq_len": SEQ_LEN,
        "rest_y": float(rest_y),
        "pad": int(pad),
        "test_acc": float(test_accuracy),
    }
    torch.save(checkpoint, path)
    return checkpoint
