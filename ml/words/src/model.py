"""Version 1 Arabic word temporal classifier."""

import torch
import torch.nn as nn

from .preprocessing import FEATURE_DIM


class ArSLNet(nn.Module):
    def __init__(self, in_dim=FEATURE_DIM, n_cls=20, hid=128, p=0.3):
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
        hidden = self.input((features - self.mu) / self.sd)
        hidden = hidden + self.conv(hidden.transpose(1, 2)).transpose(1, 2)
        sequence, _ = self.lstm(hidden)
        weights = torch.softmax(self.attention(sequence), dim=1)
        return self.head((sequence * weights).sum(dim=1))


def load_model(path, device="cpu"):
    checkpoint = torch.load(path, map_location=device)
    model = ArSLNet(
        n_cls=len(checkpoint["classes"]),
        hid=checkpoint.get("hid", 128),
        p=checkpoint.get("p", 0.3),
    )
    model.load_state_dict(checkpoint["state_dict"])
    return model.to(device).eval(), checkpoint
