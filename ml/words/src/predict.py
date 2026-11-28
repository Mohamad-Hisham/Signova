"""Side-effect-free inference wrapper for a frozen Version 1 checkpoint."""

import numpy as np
import torch

from .decision import decide
from .model import load_model
from .preprocessing import prepare_features


class WordPredictor:
    def __init__(self, checkpoint_path, device="cpu", minimum_confidence=0.60):
        self.model, self.checkpoint = load_model(checkpoint_path, device)
        self.device = device
        self.classes = list(self.checkpoint["classes"])
        self.minimum_confidence = minimum_confidence

    def predict(self, joints, presence):
        features = prepare_features(
            np.asarray(joints, dtype=np.float32),
            np.asarray(presence, dtype=bool),
        )
        batch = torch.from_numpy(features)[None].to(self.device)
        with torch.no_grad():
            probabilities = torch.softmax(self.model(batch), dim=1)[0].cpu().numpy()
        label, top3, score = decide(
            probabilities,
            self.classes,
            self.minimum_confidence,
        )
        return {
            "label": label,
            "top3": top3,
            "score": score,
        }
