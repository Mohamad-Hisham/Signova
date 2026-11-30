"""Verify the installed Signova help route with local knowledge retrieval."""

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.main import create_app
from app.utilities.time import Clock


@pytest_asyncio.fixture
async def project_client(monkeypatch):
    for name in ("SIGNOVA_CHAT_MODEL", "SIGNOVA_CHAT_API_KEY", "SIGNOVA_CHAT_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    app = create_app(
        Settings(_env_file=None), clock=Clock(lambda: 0.0), load_models=False
    )
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        yield client


@pytest.mark.asyncio
async def test_chatbot_answers_with_sources_and_sign_library_stays_available(
    project_client,
):
    response = await project_client.post(
        "/api/v1/chatbot/ask",
        json={"question": "How many signs does the Signova word translator recognize?"},
    )
    assert response.status_code == 200, response.text
    reply = response.json()
    assert reply["answered"] is True
    assert "30" in reply["answer"]
    assert reply["sources"]
    assert all(
        source["title"].strip() and source["href"].strip()
        for source in reply["sources"]
    )
    assert any(source["href"] == "/translator/words" for source in reply["sources"])

    library = await project_client.get("/api/v1/sign-library")
    assert library.status_code == 200
    assert len(library.json()["entries"]) == 131


@pytest.mark.asyncio
async def test_chatbot_declines_questions_outside_signova(project_client):
    response = await project_client.post(
        "/api/v1/chatbot/ask", json={"question": "What is the capital of Japan?"}
    )
    assert response.status_code == 200, response.text
    reply = response.json()
    assert reply["answered"] is False
    assert reply["answer"].strip()
    assert reply["sources"] == []


@pytest.mark.asyncio
async def test_chatbot_uses_previous_signova_question_for_a_follow_up(project_client):
    response = await project_client.post(
        "/api/v1/chatbot/ask",
        json={
            "question": "What about them?",
            "history": ["How many signs does the Signova word translator recognize?"],
        },
    )
    assert response.status_code == 200, response.text
    reply = response.json()
    assert reply["answered"] is True
    assert "30" in reply["answer"]
    assert any(source["href"] == "/translator/words" for source in reply["sources"])


@pytest.mark.asyncio
async def test_chatbot_matches_arabic_transcript_question(project_client):
    response = await project_client.post(
        "/api/v1/chatbot/ask", json={"question": "كيف أنزل النص؟"}
    )
    assert response.status_code == 200, response.text
    reply = response.json()
    assert reply["answered"] is True
    assert "تنزيل ملف TXT" in reply["answer"]
    assert reply["sources"] == [
        {"title": "Transcript controls", "href": "/#how-it-works"}
    ]


@pytest.mark.asyncio
async def test_chatbot_bounds_requests_per_client(project_client):
    payload = {"question": "What is the capital of Japan?"}
    for _ in range(24):
        answer = await project_client.post("/api/v1/chatbot/ask", json=payload)
        assert answer.status_code == 200

    limited = await project_client.post("/api/v1/chatbot/ask", json=payload)
    assert limited.status_code == 429, limited.text
    assert int(limited.headers["retry-after"]) > 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"question": "   "},
        {"question": 123},
        {"question": "a" * 501},
        {
            "question": "Where can I find the Sign Library?",
            "history": "How do I sign a letter?",
        },
        {
            "question": "Where can I find the Sign Library?",
            "history": ["How do I sign a letter?"] * 4,
        },
    ],
)
async def test_chatbot_validates_questions_and_history(project_client, payload):
    response = await project_client.post("/api/v1/chatbot/ask", json=payload)
    assert response.status_code == 422, response.text
