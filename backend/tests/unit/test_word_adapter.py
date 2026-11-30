"""Native smoke coverage for the notebook's word checkpoint format."""

from io import BytesIO

import numpy as np
import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image

from app.config import Settings
from app.main import create_app


@pytest.mark.asyncio
async def test_notebook_checkpoint_format_loads_and_preserves_class_order(tmp_path):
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
