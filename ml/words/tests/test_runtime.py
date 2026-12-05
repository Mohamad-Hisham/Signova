import numpy as np
import pytest
import torch

from ml.words.src.model import ArSLNet
from ml.words.src.predict import WordPredictor
from ml.words.src.preprocessing import LS, LW, N_JOINTS, RS, RW, prepare_features
from ml.words.src.segmentation import WordSegmenter


def landmarks(active):
    """Create one synthetic pose and hand sample with a controlled wrist position.

    :param active: Whether both wrist positions should represent an active sign.
    :returns: Pair of an array of joint coordinates and a mask marking the left hand present.
    """
    joints = np.zeros((N_JOINTS, 2), dtype=np.float32)
    joints[LS] = (10, 10)
    joints[RS] = (20, 10)
    joints[[LW, RW], 1] = 12 if active else 35
    return joints, np.array([True, False])


def test_predictor_matches_notebook_checkpoint_weights(tmp_path):
    """Verify loading legacy checkpoint field names, preserving metadata, and matching classifier
    probabilities.

    :param tmp_path: Temporary directory in which to write the synthetic checkpoint.
    """
    model = ArSLNet(n_cls=2, hid=8).eval()
    legacy_state = {
        name.replace("input.", "inp.").replace("attention.", "attn."): value
        for name, value in model.state_dict().items()
    }
    checkpoint = tmp_path / "karsl_vocab.pt"
    torch.save(
        {
            "classes": ["sick", "hospital"],
            "sign_ids": [134, 92],
            "state_dict": legacy_state,
            "hid": 8,
            "pad": 1,
        },
        checkpoint,
    )

    predictor = WordPredictor(checkpoint)
    predictor.warmup()
    joints, present = landmarks(True)
    joints, present = joints[None], present[None]
    features = torch.from_numpy(prepare_features(joints, present))[None]
    with torch.inference_mode():
        expected = torch.softmax(model(features), dim=1)[0].numpy()

    assert predictor.sign_ids == [134, 92]
    assert predictor.pad == 1
    np.testing.assert_allclose(predictor.probabilities(joints, present), expected)


def test_segment_completes_once_with_checkpoint_padding_at_browser_rate():
    """Verify that a browser-rate sign completes once with the configured padding and that reset allows
    fresh timestamps.
    """
    raised, lowered = landmarks(True), landmarks(False)
    segmenter = WordSegmenter(pad=1)
    samples = [lowered, raised, raised, raised, lowered, lowered, lowered, lowered]
    results = [segmenter.observe(sample, index * 100) for index, sample in enumerate(samples)]

    assert all(result is None for result in results[:-1])
    joints, presence = results[-1]
    np.testing.assert_array_equal(joints, np.stack([sample[0] for sample in samples[:5]]))
    np.testing.assert_array_equal(presence, np.stack([sample[1] for sample in samples[:5]]))
    assert segmenter.observe(lowered, 800) is None
    with pytest.raises(ValueError, match="strictly increasing"):
        segmenter.observe(raised, 800)
    segmenter.reset()
    assert segmenter.observe(raised, 0) is None


def test_held_sign_has_one_completion_until_release():
    """Verify that a continuously held sign completes once and a new sign can complete only after
    release.
    """
    raised, lowered = landmarks(True), landmarks(False)
    segmenter = WordSegmenter(pad=1)
    held_results = [segmenter.observe(raised, capture_ms) for capture_ms in range(0, 12_000, 100)]
    assert sum(result is not None for result in held_results) == 1

    samples = [lowered] * 4 + [raised] * 3 + [lowered] * 4
    released_results = [
        segmenter.observe(sample, 12_000 + index * 100)
        for index, sample in enumerate(samples)
    ]
    assert sum(result is not None for result in released_results) == 1
