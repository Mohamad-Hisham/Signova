from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.schemas.common import Candidate, Item, Session, Transcript


@pytest.fixture
def candidate_data():
    """Supply minimal valid word candidate evidence for schema tests.

    :returns: Mapping of normalized public candidate and stream fields.
    """
    return {
        "candidate_id": "candidate-1",
        "stream_id": "stream-1",
        "mode": "word",
        "label_id": "karsl-92",
        "text": "مستشفى",
        "score": 0.94,
        "stable": True,
        "eligible": True,
        "expires_in_ms": 2000,
        "model_version": "word-1",
    }


def test_session_and_candidate_use_shared_evidence(candidate_data):
    """Verify that the public candidate and confirmed item share the evidence text and score.

    :param candidate_data: Valid serialized word candidate fixture.
    """
    now = datetime.now(UTC)
    item = Item(
        item_id="item-1",
        text="مستشفى",
        kind="word",
        source="model",
        label_id="karsl-92",
        score=0.94,
        model_version="word-1",
        confirmed_by="manual",
        created_at=now,
    )
    session = Session(
        session_id="session-1",
        mode="word",
        status="paused",
        state_version=0,
        expires_at=now,
        absolute_expires_at=now,
        idle_timeout_seconds=900,
        reconnect_grace_seconds=120,
        model_version="word-1",
        stream_id=None,
        recovery_enabled=False,
        transcript=Transcript(revision=1, items=[item], text="مستشفى", updated_at=now),
    )
    candidate = Candidate.model_validate(candidate_data)
    assert session.transcript.items[0].text == candidate.text
    assert session.transcript.items[0].score == candidate.score


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("mode", "speech"),
        ("score", True),
        ("score", float("nan")),
        ("score", -0.1),
        ("score", 1.1),
        ("expires_in_ms", True),
        ("unexpected", "rejected"),
    ],
)
def test_candidate_rejects_each_invalid_field(candidate_data, field, value):
    """Verify that a malformed candidate reports a validation error at the modified field.

    :param candidate_data: Baseline valid candidate payload.
    :param field: Name of the field to replace or add.
    :param value: Value the candidate schema should reject.
    """
    with pytest.raises(ValidationError) as raised:
        Candidate.model_validate({**candidate_data, field: value})
    assert {error["loc"] for error in raised.value.errors()} == {(field,)}


@pytest.mark.parametrize(
    ("revision", "updated_at", "field"),
    [
        (True, datetime.now(UTC), "revision"),
        (0, datetime(2024, 1, 1), "updated_at"),
        (0, datetime(2024, 1, 1, tzinfo=timezone(timedelta(hours=2))), "updated_at"),
    ],
)
def test_transcript_requires_integer_revision_and_utc_timestamp(
    revision, updated_at, field
):
    """Verify that a malformed transcript revision or timestamp is rejected with the expected field
    path.

    :param revision: Revision supplied to the transcript.
    :param updated_at: Timestamp supplied to the transcript.
    :param field: Field expected to fail validation.
    """
    with pytest.raises(ValidationError) as raised:
        Transcript(revision=revision, items=[], text="", updated_at=updated_at)
    assert {error["loc"] for error in raised.value.errors()} == {(field,)}
