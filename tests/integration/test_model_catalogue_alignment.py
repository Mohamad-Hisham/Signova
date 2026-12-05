"""Cross-check the installed model labels, live API, and teaching catalogue."""

import json
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.main import create_app

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.asyncio
async def test_native_model_vocabularies_match_sign_library():
    """Verify that native alphabet and word releases match the advertised API labels and the
    educational catalogue. Skip when either trained checkpoint is absent.
    """
    settings = Settings(_env_file=None, required_modes=("alphabet", "word"))
    if (
        not settings.alphabet_checkpoint.is_file()
        or not settings.word_checkpoint.is_file()
    ):
        pytest.skip(
            "Install both trained checkpoints to verify model-to-catalogue alignment"
        )

    recipe = json.loads(
        (ROOT / "ml/words/configs/karsl_vocab_v1.json").read_text(encoding="utf-8")
    )
    release_word_ids = {f"karsl-{sign_id}" for sign_id in recipe["sign_ids"]}
    app = create_app(settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        readiness = await client.get("/api/v1/health/ready")
        assert readiness.status_code == 200, readiness.text

        models = await client.get("/api/v1/models")
        assert models.status_code == 200, models.text
        versions = {
            model["mode"]: model["model_version"] for model in models.json()["models"]
        }

        catalogue = await client.get("/api/v1/sign-library")
        assert catalogue.status_code == 200, catalogue.text
        entries = {entry["id"]: entry for entry in catalogue.json()["entries"]}

        for mode, kind in (("alphabet", "letter"), ("word", "word")):
            vocabulary = await client.get("/api/v1/vocabulary", params={"mode": mode})
            assert vocabulary.status_code == 200, vocabulary.text
            result = vocabulary.json()
            assert result["model_version"] == versions[mode]
            assert result["mode"] == mode

            labels = result["labels"]
            actual_ids = {label["label_id"] for label in labels}
            library_ids = {
                sign_id for sign_id, entry in entries.items() if entry["kind"] == kind
            }
            assert len(actual_ids) == len(labels)
            assert actual_ids <= library_ids
            if mode == "alphabet":
                assert actual_ids == library_ids
            else:
                assert actual_ids == release_word_ids

            for label in labels:
                entry = entries[label["label_id"]]
                assert label["kind"] == entry["kind"]
                assert label["text"] in entry["arabic"]
