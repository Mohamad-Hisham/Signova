"""Side-effect-free single-image inference for a local AASL31 checkpoint.

The returned softmax score is a model score, not calibrated confidence. This
module intentionally does not apply a rejection threshold or claim webcam
performance; those require separately validated policies.
"""

from pathlib import Path

import torch
from PIL import Image

from .model import build_model
from .preprocessing import as_rgb, build_eval_transform

ARABIC_LABELS = {
    "Ain": "ع", "Al": "ال", "Alef": "ا", "Beh": "ب",
    "Dad": "ض", "Dal": "د", "Feh": "ف", "Ghain": "غ",
    "Hah": "ح", "Heh": "ه", "Jeem": "ج", "Kaf": "ك",
    "Khah": "خ", "Laa": "لا", "Lam": "ل", "Meem": "م",
    "Noon": "ن", "Qaf": "ق", "Reh": "ر", "Sad": "ص",
    "Seen": "س", "Sheen": "ش", "Tah": "ط", "Teh": "ت",
    "Teh_Marbuta": "ة", "Thal": "ذ", "Theh": "ث",
    "Waw": "و", "Yeh": "ي", "Zah": "ظ", "Zain": "ز",
}


class AlphabetPredictor:
    """Load the trained full-frame checkpoint and predict one RGB image."""

    def __init__(self, checkpoint_path, device=None):
        """Load and validate alphabet checkpoint weights and class indices, then prepare deterministic
        evaluation preprocessing.

        :param checkpoint_path: Path to a trained alphabet checkpoint.
        :param device: Optional PyTorch device. Defaults to CUDA when available and CPU otherwise.
        :raises FileNotFoundError: The checkpoint does not exist.
        :raises ValueError: The checkpoint's class mapping or weights are missing or invalid.
        """
        self.checkpoint_path = Path(checkpoint_path)
        if not self.checkpoint_path.is_file():
            raise FileNotFoundError(f"Checkpoint not found: {self.checkpoint_path}")

        self.device = torch.device(
            device if device is not None else ("cuda" if torch.cuda.is_available() else "cpu")
        )
        checkpoint = torch.load(
            self.checkpoint_path, map_location=self.device, weights_only=True
        )
        class_to_idx = checkpoint.get("class_to_idx")
        state_dict = checkpoint.get("model_state_dict")
        if not isinstance(class_to_idx, dict) or not state_dict:
            raise ValueError("Checkpoint is missing class_to_idx or model_state_dict")
        if not class_to_idx or any(
            not isinstance(label, str) or not label or type(index) is not int
            for label, index in class_to_idx.items()
        ):
            raise ValueError("Checkpoint requires nonempty labels and integer class indices")

        # Use the stored index from each (class name, index) pair to recover classifier class order.
        ordered = sorted(class_to_idx.items(), key=lambda item: item[1])
        indices = [index for _, index in ordered]
        if indices != list(range(len(ordered))):
            raise ValueError("Checkpoint class indices must be contiguous and zero-based")
        self.classes = [name for name, _ in ordered]
        self.transform = build_eval_transform()
        self.model = build_model(len(self.classes))
        self.model.load_state_dict(state_dict, strict=True)
        self.model.to(self.device).eval()

    @torch.inference_mode()
    def probabilities(self, image: Image.Image) -> torch.Tensor:
        """Transform a PIL image and compute its softmax scores without gradients.

        :param image: Image to convert to RGB, resize, and normalize.
        :returns: One-dimensional tensor of finite probabilities in checkpoint class order.
        :raises ValueError: The classifier output shape or logit values are invalid.
        """
        tensor = self.transform(as_rgb(image)).unsqueeze(0).to(self.device)
        logits = self.model(tensor)
        if logits.shape != (1, len(self.classes)) or not torch.isfinite(logits).all():
            raise ValueError("Alphabet model must return one finite logit per class")
        return torch.softmax(logits[0], dim=0)

    def predict(self, image: Image.Image) -> dict:
        """Select the top class from the classifier's uncalibrated softmax scores.

        :param image: PIL image to classify.
        :returns: Mapping with class index, model label, optional Arabic text, and the winning
            score.
        """
        probabilities = self.probabilities(image)
        index = int(probabilities.argmax().item())
        label = self.classes[index]
        return {
            "class_index": index,
            "label": label,
            "arabic": ARABIC_LABELS.get(label),
            "score": float(probabilities[index].item()),
        }
