from io import BytesIO

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from PIL import Image

from app.api.sign_library import SIGN_LIBRARY_PREFIX, SignLibrary
from app.config import Settings
from app.main import create_app

ORIGIN = "http://localhost:5173"


@pytest_asyncio.fixture
async def library_client():
    """Provide an in-process HTTP client for the educational catalogue with models disabled.

    :returns: Yields an AsyncClient for requests against an isolated app.
    """
    app = create_app(Settings(_env_file=None), load_models=False)
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Origin": ORIGIN},
    ) as client:
        yield client


@pytest.mark.asyncio
async def test_catalogue_serves_the_complete_dataset_when_models_are_unavailable(
    library_client,
):
    """Verify that the full educational catalogue is served when recognition readiness is unavailable.

    :param library_client: HTTP client for the Sign Library and health endpoints.
    """
    ready = await library_client.get("/api/v1/health/ready")
    assert ready.status_code == 503
    assert ready.json()["modes"] == {"word": False, "alphabet": False}

    response = await library_client.get(SIGN_LIBRARY_PREFIX)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.headers["cache-control"] == "public, max-age=300"
    assert response.headers["access-control-allow-origin"] == ORIGIN
    catalogue = SignLibrary.model_validate(response.json())
    assert catalogue.version == 1

    letters = [entry for entry in catalogue.entries if entry.kind == "letter"]
    words = [entry for entry in catalogue.entries if entry.kind == "word"]
    assert len(letters) == 31
    assert {word.id for word in words} == {f"karsl-{i}" for i in range(71, 171)}
    for word in words:
        sign_id = int(word.id.split("-")[1])
        assert word.media.external
        assert word.media.url.endswith(f"/{sign_id:04d}.mp4")
        assert word.source.sampleUrl.path.endswith(f"/{sign_id:04d}.mp4")

    assert (await library_client.get("/api/v1/vocabulary?mode=word")).status_code == 503
    paths = (await library_client.get("/openapi.json")).json()["paths"]
    assert paths[SIGN_LIBRARY_PREFIX]["get"]["responses"]["200"]["content"]


@pytest.mark.asyncio
async def test_every_local_photo_decodes_and_supports_http_cache_revalidation(
    library_client,
):
    """Verify that bundled photos decode and advertise validators usable for cache revalidation.

    :param library_client: HTTP client for the Sign Library and media endpoints.
    """
    catalogue = SignLibrary.model_validate(
        (await library_client.get(SIGN_LIBRARY_PREFIX)).json()
    )
    for letter in (entry for entry in catalogue.entries if entry.kind == "letter"):
        assert letter.source.license and letter.source.licenseUrl
        photo = await library_client.get(letter.media.url)
        assert photo.status_code == 200
        assert photo.headers["content-type"] == "image/webp"
        with Image.open(BytesIO(photo.content)) as image:
            image.load()
            assert image.format == "WEBP"
            assert 100 <= min(image.size) <= max(image.size) <= 512

    alef = next(entry for entry in catalogue.entries if entry.id == "Alef")
    head = await library_client.head(alef.media.url)
    assert head.status_code == 200
    assert head.content == b""
    cached = await library_client.get(
        alef.media.url, headers={"If-None-Match": head.headers["etag"]}
    )
    assert cached.status_code == 304
    assert cached.content == b""

    missing = await library_client.get(alef.media.url.replace("Alef", "unknown"))
    assert missing.status_code == 404
    outside = await library_client.get(
        f"{SIGN_LIBRARY_PREFIX}/media/alphabet/%2e%2e/%2e%2e/sign_library.json"
    )
    assert outside.status_code == 404


@pytest.mark.asyncio
async def test_catalogue_read_failure_returns_safe_error_and_keeps_server_live(
    library_client, monkeypatch
):
    """Verify that catalogue failures produce safe HTTP errors without breaking liveness.

    :param library_client: Client for the test application.
    :param monkeypatch: Pytest fixture for substituting a failing catalogue loader.
    """
    def broken_catalogue():
        """Simulate a filesystem failure containing a private path.

        :raises OSError: The injected catalogue read failure.
        """
        raise OSError("private catalogue path")

    monkeypatch.setattr("app.api.sign_library._catalogue_body", broken_catalogue)
    response = await library_client.get(SIGN_LIBRARY_PREFIX)
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "private catalogue path" not in response.text
    assert (await library_client.get("/api/v1/health/live")).status_code == 200
