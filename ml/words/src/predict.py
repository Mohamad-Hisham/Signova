"""Side-effect-free inference wrapper for a frozen Version 1 checkpoint."""

import math

import numpy as np
import torch

from .decision import MIN_CONFIDENCE, decide
from .model import load_model
from .preprocessing import N_JOINTS, PAD, REST_Y, prepare_features


class WordPredictor:
    def __init__(self, checkpoint_path, device="cpu", minimum_confidence=MIN_CONFIDENCE):
        """Load the word checkpoint and expose its vocabulary, segmentation settings, and decision
        threshold.

        :param checkpoint_path: Path or seekable file containing a Version 1 word checkpoint.
        :param device: PyTorch device used for inference.
        :param minimum_confidence: Top-score threshold for the standalone predict method.
        """
        self.model, self.checkpoint = load_model(checkpoint_path, device)
        self.device = device
        self.classes = list(self.checkpoint["classes"])
        sign_ids = self.checkpoint.get("sign_ids")
        if sign_ids is not None and (
            not isinstance(sign_ids, (list, tuple))
            or len(sign_ids) != len(self.classes)
            or any(type(sign_id) is not int or sign_id < 1 for sign_id in sign_ids)
            or len(set(sign_ids)) != len(sign_ids)
        ):
            raise ValueError("Word checkpoint sign IDs must match the ordered classes")
        self.sign_ids = list(sign_ids) if sign_ids is not None else None
        rest_y = self.checkpoint.get("rest_y", REST_Y)
        pad = self.checkpoint.get("pad", PAD)
        if type(rest_y) not in (int, float) or not math.isfinite(rest_y):
            raise ValueError("Word checkpoint rest height must be finite")
        if type(pad) is not int or not 0 <= pad <= 32:
            raise ValueError("Word checkpoint padding must be between 0 and 32 frames")
        if not 0 <= minimum_confidence <= 1:
            raise ValueError("Word confidence threshold must be between zero and one")
        self.rest_y = float(rest_y)
        self.pad = pad
        self.minimum_confidence = minimum_confidence

    def probabilities(self, joints, presence):
        """Validate and resample landmarks, then run the model and softmax without gradients.

        :param joints: Nonempty [frames, 59, 2] array-like of pixel-space joints.
        :param presence: Aligned [frames, 2] Boolean mask for left and right hands.
        :returns: One-dimensional float32 probabilities in checkpoint class order.
        :raises ValueError: Landmark positions or hand masks have the wrong shape or joint positions
            are nonfinite.
        """
        joints = np.asarray(joints, dtype=np.float32)
        presence = np.asarray(presence, dtype=bool)
        if (
            joints.ndim != 3
            or joints.shape[1:] != (N_JOINTS, 2)
            or len(joints) == 0
            or presence.shape != (len(joints), 2)
            or not np.isfinite(joints).all()
        ):
            raise ValueError("Invalid Version 1 joints or hand presence sequence")
        features = prepare_features(joints, presence)
        batch = torch.from_numpy(features)[None].to(self.device)
        with torch.inference_mode():
            return torch.softmax(self.model(batch), dim=1)[0].cpu().numpy()

    def warmup(self):
        """Exercise the feature and model path on one blank landmark sample and verify finite scores.

        :raises ValueError: The checkpoint produces nonfinite warmup probabilities.
        """
        probabilities = self.probabilities(
            np.zeros((1, N_JOINTS, 2), dtype=np.float32),
            np.zeros((1, 2), dtype=bool),
        )
        if not np.isfinite(probabilities).all():
            raise ValueError("Word checkpoint produced non-finite warmup scores")

    def predict(self, joints, presence):
        """Rank the word probabilities and apply the configured confidence threshold.

        :param joints: Nonempty [frames, 59, 2] landmark sequence.
        :param presence: Aligned Boolean left and right hand presence mask.
        :returns: Dictionary with the chosen label or "not sure", up to three scored labels, and the
            top score.
        """
        label, top3, score = decide(
            self.probabilities(joints, presence),
            self.classes,
            self.minimum_confidence,
        )
        return {
            "label": label,
            "top3": top3,
            "score": score,
        }
