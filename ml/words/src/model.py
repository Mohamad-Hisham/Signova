"""Version 1 Arabic word temporal classifier."""

import math

import torch
from torch import nn

from .preprocessing import FEATURE_DIM, SEQ_LEN


class ArSLNet(nn.Module):
    def __init__(self, in_dim=FEATURE_DIM, n_cls=20, hid=128, p=0.3):
        """Build the word classifier with input normalization, temporal convolution, recurrent
        processing, and attention pooling.

        :param in_dim: Number of input features per timestep.
        :param n_cls: Number of output classes.
        :param hid: Hidden layer width.
        :param p: Dropout probability for training.
        """
        super().__init__()
        self.register_buffer("mu", torch.zeros(in_dim))
        self.register_buffer("sd", torch.ones(in_dim))
        self.input = nn.Sequential(
            nn.Linear(in_dim, hid),
            nn.GELU(),
            nn.Dropout(p),
        )
        self.conv = nn.Sequential(
            nn.Conv1d(hid, hid, 5, padding=2),
            nn.BatchNorm1d(hid),
            nn.GELU(),
            nn.Dropout(p),
        )
        self.lstm = nn.LSTM(
            hid,
            hid,
            num_layers=2,
            batch_first=True,
            bidirectional=True,
            dropout=p,
        )
        self.attention = nn.Linear(2 * hid, 1)
        self.head = nn.Sequential(
            nn.Dropout(p),
            nn.Linear(2 * hid, n_cls),
        )

    def forward(self, features):
        """Normalize a batch and pool the temporal sequence with attention before classifying it.

        :param features: Float tensor shaped [batch, timesteps, input features].
        :returns: Raw class logits shaped [batch, classes].
        """
        hidden = self.input((features - self.mu) / self.sd)
        hidden = hidden + self.conv(hidden.transpose(1, 2)).transpose(1, 2)
        sequence, _ = self.lstm(hidden)
        weights = torch.softmax(self.attention(sequence), dim=1)
        return self.head((sequence * weights).sum(dim=1))


def load_model(path, device="cpu"):
    """Load a weights-only Version 1 checkpoint, validate metadata and weights, and rebuild the
    evaluation model.

    :param path: Path or seekable open file containing a word checkpoint.
    :param device: PyTorch destination device.
    :returns: Pair of the loaded model in evaluation mode and the checkpoint metadata.
    """
    checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    if not isinstance(checkpoint, dict):
        raise TypeError("Expected a Version 1 word checkpoint dictionary")

    classes = checkpoint.get("classes")
    if (
        not isinstance(classes, (list, tuple))
        or not classes
        or any(not isinstance(label, str) or not label.strip() for label in classes)
        or len(set(classes)) != len(classes)
    ):
        raise ValueError("Word checkpoint must contain unique, non-empty classes")
    if (
        checkpoint.get("feature_dim", FEATURE_DIM) != FEATURE_DIM
        or checkpoint.get("seq_len", SEQ_LEN) != SEQ_LEN
    ):
        raise ValueError("Word checkpoint does not match the Version 1 feature recipe")
    hidden = checkpoint.get("hid", 128)
    dropout = checkpoint.get("p", 0.3)
    if (
        type(hidden) is not int
        or hidden < 1
        or type(dropout) not in (int, float)
        or not math.isfinite(dropout)
        or not 0 <= dropout <= 1
    ):
        raise ValueError("Word checkpoint has invalid architecture metadata")

    state_dict = checkpoint.get("state_dict")
    if not isinstance(state_dict, dict):
        raise TypeError("Word checkpoint is missing its trained state dictionary")
    compatible_state = dict(state_dict)
    # The Colab export predates the canonical source module's attribute names.
    for old, new in (
        ("inp.0.weight", "input.0.weight"),
        ("inp.0.bias", "input.0.bias"),
        ("attn.weight", "attention.weight"),
        ("attn.bias", "attention.bias"),
    ):
        if old in compatible_state:
            if new in compatible_state:
                raise ValueError("Word checkpoint contains conflicting model parameters")
            compatible_state[new] = compatible_state.pop(old)

    if any(
        not isinstance(tensor, torch.Tensor) or not torch.isfinite(tensor).all()
        for tensor in compatible_state.values()
    ):
        raise ValueError("Word checkpoint contains invalid model tensors")

    model = ArSLNet(
        n_cls=len(classes),
        hid=hidden,
        p=dropout,
    )
    model.load_state_dict(compatible_state)
    if not (model.sd > 0).all():
        raise ValueError("Word checkpoint normalization scales must be positive")
    return model.to(device).eval(), checkpoint
