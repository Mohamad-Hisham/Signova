"""Build a Version 1 PyTorch checkpoint package."""

import torch

from .preprocessing import FEATURE_DIM, PAD, REST_Y, SEQ_LEN


def save_checkpoint(model, path, classes, sign_ids, test_accuracy,
                    rest_y=REST_Y, pad=PAD, hidden=96, dropout=0.4):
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
