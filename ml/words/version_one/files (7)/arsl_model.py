"""arsl_model.py - the classifier. Same file is used in Colab (training) and on the laptop (live)."""
import torch
import torch.nn as nn
from arsl_common import FEATURE_DIM


class ArSLNet(nn.Module):
    """Standardise -> Linear -> residual Conv1D -> 2-layer BiLSTM -> attention pooling -> classes."""

    def __init__(self, in_dim=FEATURE_DIM, n_cls=20, hid=128, p=0.3):
        super().__init__()
        # feature statistics from the TRAIN set; saved inside the checkpoint
        self.register_buffer("mu", torch.zeros(in_dim))
        self.register_buffer("sd", torch.ones(in_dim))
        self.inp = nn.Sequential(nn.Linear(in_dim, hid), nn.GELU(), nn.Dropout(p))
        self.conv = nn.Sequential(nn.Conv1d(hid, hid, 5, padding=2), nn.BatchNorm1d(hid),
                                  nn.GELU(), nn.Dropout(p))
        self.lstm = nn.LSTM(hid, hid, num_layers=2, batch_first=True,
                            bidirectional=True, dropout=p)
        self.attn = nn.Linear(2 * hid, 1)
        self.head = nn.Sequential(nn.Dropout(p), nn.Linear(2 * hid, n_cls))

    def forward(self, x):                                   # x: (B, T, F)
        x = self.inp((x - self.mu) / self.sd)
        x = x + self.conv(x.transpose(1, 2)).transpose(1, 2)
        h, _ = self.lstm(x)
        w = torch.softmax(self.attn(h), dim=1)
        return self.head((h * w).sum(1))


def load_model(path, device="cpu"):
    ck = torch.load(path, map_location=device)
    model = ArSLNet(n_cls=len(ck["classes"]), hid=ck.get("hid", 128), p=ck.get("p", 0.3))
    model.load_state_dict(ck["state_dict"])
    return model.to(device).eval(), ck
