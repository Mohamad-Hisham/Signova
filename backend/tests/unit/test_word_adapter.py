"""Native smoke coverage for the notebook's word checkpoint format."""

from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image

from app.config import Settings
from app.main import create_app
from app.models.word import WordAdapter


def test_standby_detector_is_fresh_and_stream_owned():
    """Verify that standby detectors start untouched, belong to one stream, and are closed or
    replenished on reset.
    """
    detectors = []

    def create_detector():
        """Create and track a mock detector that emits no landmarks.

        :returns: Mock with a predictable extract_jpeg result.
        """
        detector = Mock()
        detector.extract_jpeg.return_value = None
        detectors.append(detector)
        return detector

    adapter = WordAdapter(
        SimpleNamespace(rest_y=1.2, pad=1), create_detector, (), "word-test"
    )
    adapter._prepare_standby()
    adapter._prepare_standby()
    assert len(detectors) == 1
    detectors[0].extract_jpeg.assert_not_called()

    first, second = adapter.open_stream(), adapter.open_stream()
    try:
        assert first.predict(b"first", 100, reset=True) is None
        assert second.predict(b"second", 100, reset=True) is None
        detectors[0].extract_jpeg.assert_called_once_with(b"first", 100)
        detectors[1].extract_jpeg.assert_called_once_with(b"second", 100)

        first.close()
        detectors[0].close.assert_called_once_with()
        assert len(detectors) == 3
        detectors[2].extract_jpeg.assert_not_called()

        assert second.predict(b"reset", 200, reset=True) is None
        detectors[1].close.assert_called_once_with()
        detectors[2].extract_jpeg.assert_called_once_with(b"reset", 200)
    finally:
        first.close()
        second.close()
        adapter.close()

    assert len(detectors) == 4
    for detector in detectors:
        detector.close.assert_called_once_with()


@pytest.mark.asyncio
async def test_notebook_checkpoint_format_loads_and_preserves_class_order(tmp_path):
    """Verify that the exported notebook checkpoint loads as a word adapter in its original class
    order.

    :param tmp_path: Temporary directory for the checkpoint test fixture.
    """
    torch = pytest.importorskip("torch")
    pytest.importorskip("mediapipe")
    pytest.importorskip("cv2")
    from ml.words.src.model import ArSLNet

    model = ArSLNet(n_cls=2, hid=8, p=0.4)
    # Set a predictable winning output index without requiring released weights.
    with torch.no_grad():
        model.head[1].weight.zero_()
        model.head[1].bias.copy_(torch.tensor([0.0, 3.0]))
    state_dict = {
        key.replace("input.", "inp.").replace("attention.", "attn."): tensor
        for key, tensor in model.state_dict().items()
    }
    checkpoint = tmp_path / "karsl_vocab.pt"
    torch.save(
        {
            "state_dict": state_dict,
            "sign_ids": [134, 92],
            "classes": ["sick", "hospital"],
            "feature_dim": 322,
            "seq_len": 32,
            "hid": 8,
            "p": 0.4,
            "pad": 1,
            "rest_y": 1.2,
        },
        checkpoint,
    )
    settings = Settings(
        _env_file=None,
        alphabet_checkpoint=tmp_path / "absent.pth",
        word_checkpoint=checkpoint,
        required_modes=("word",),
    )
    app = create_app(settings)

    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        ready = await client.get("/api/v1/health/ready")
        assert ready.status_code == 200
        assert ready.json()["modes"] == {"alphabet": False, "word": True}
        vocabulary = (await client.get("/api/v1/vocabulary?mode=word")).json()
        assert vocabulary["labels"] == [
            {"label_id": "karsl-134", "text": "مريض", "kind": "word"},
            {"label_id": "karsl-92", "text": "مستشفى", "kind": "word"},
        ]
        adapter = app.state.adapter_registry.get("word")
        result = adapter.classify(
            np.zeros((8, 59, 2), dtype=np.float32),
            np.zeros((8, 2), dtype=bool),
        )
        assert result.usable
        assert result.label_id == "karsl-92"
        assert result.text == "مستشفى"
        assert result.model_version == vocabulary["model_version"]

        with BytesIO() as image:
            Image.new("RGB", (160, 120)).save(image, format="JPEG")
            stream = adapter.open_stream()
            try:
                assert stream.predict(image.getvalue(), 0, reset=True) is None
            finally:
                stream.close()

    assert not app.state.adapter_registry.readiness()["word"]
