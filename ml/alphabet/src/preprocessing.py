"""Deterministic and train-only transforms for the AASL31 baseline."""

from PIL import Image
from torchvision import transforms

IMAGE_SIZE = (224, 224)
IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


def build_eval_transform():
    """Compose the deterministic preprocessing used by validation, test, and inference.

    :returns: Transform mapping a PIL RGB image to a 224 by 224 tensor with ImageNet normalization.
    """
    return transforms.Compose([
        transforms.Resize(IMAGE_SIZE),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
    ])


def build_train_transform(rotation_degrees=8, brightness=0.15, contrast=0.15):
    """Compose image preprocessing and stochastic rotation and color adjustment for training.

    :param rotation_degrees: Maximum random rotation in degrees.
    :param brightness: Strength of random brightness variation.
    :param contrast: Strength of random contrast variation.
    :returns: Transform mapping a training image to a normalized tensor after augmentation.
    """
    return transforms.Compose([
        transforms.Resize(IMAGE_SIZE),
        transforms.RandomRotation(rotation_degrees),
        transforms.ColorJitter(brightness=brightness, contrast=contrast),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
    ])


def as_rgb(image: Image.Image) -> Image.Image:
    """Convert a PIL image to RGB for consistent three-channel preprocessing.

    :param image: Input image to convert.
    :returns: PIL image in RGB mode.
    :raises TypeError: The input is not a PIL image.
    """
    if not isinstance(image, Image.Image):
        raise TypeError("image must be a PIL.Image.Image")
    return image.convert("RGB")
