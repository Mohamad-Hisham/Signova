import pytest
from pydantic import ValidationError

from app.schemas.rest import (
    CaptureRequest,
    ConfirmRequest,
    EndRequest,
    ExportQuery,
    SessionCreateRequest,
    SpaceRequest,
    TranscriptClearRequest,
    TranscriptReplacementItem,
    TranscriptReplaceRequest,
    VocabularyQuery,
)


def test_valid_session_creation():
    """Verify that a word-session creation body preserves the selected mode and recovery flag."""
    result = SessionCreateRequest(
        mode="word",
        recovery_enabled=False,
    )

    assert result.mode == "word"
    assert result.recovery_enabled is False


def test_invalid_session_mode():
    # "speech" is not a public recognition mode. Only alphabet and word are allowed.
    """Verify that session creation rejects recognition modes outside alphabet and word."""
    with pytest.raises(ValidationError):
        SessionCreateRequest(mode="speech")


def test_unknown_session_field():
    # Model scores are server-owned; an unknown score field must be rejected.
    """Verify that session creation rejects extra server-owned fields such as score."""
    with pytest.raises(ValidationError):
        SessionCreateRequest(mode="word", score=0.99)


def test_valid_capture_requests():
    """Verify that start and pause payloads preserve their actions and expected revision and state
    version.
    """
    start = CaptureRequest(
        expected_revision=0,
        expected_state_version=1,
        action="start",
    )
    pause = CaptureRequest(
        expected_revision=0,
        expected_state_version=2,
        action="pause",
    )

    assert start.action == "start"
    assert pause.action == "pause"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("expected_revision", True),
        ("expected_revision", "1"),
        ("expected_revision", -1),
        ("expected_state_version", True),
        ("expected_state_version", "1"),
        ("action", "resume"),
    ],
)
def test_invalid_capture_values(field, value):
    # True and string values are not strict integers.
    # Negative revisions are invalid, and resume is not a public capture action.
    """Assert that replacing one field in a valid capture request with an invalid value raises a
    validation error.

    :param field: Field name to replace.
    :param value: Malformed value for that field.
    """
    data = {
        "expected_revision": 0,
        "expected_state_version": 1,
        "action": "start",
    }
    data[field] = value

    with pytest.raises(ValidationError):
        CaptureRequest(**data)


def test_unknown_capture_field():
    # Candidate state and text cannot be supplied in a capture request.
    """Verify that capture bodies reject client-provided fields outside the capture contract."""
    with pytest.raises(ValidationError):
        CaptureRequest(
            expected_revision=0,
            expected_state_version=1,
            action="start",
            candidate_id="candidate-1",
        )


def test_valid_confirm_request():
    """Verify that confirmation accepts a candidate ID, stream ID, and nonnegative revision."""
    result = ConfirmRequest(
        expected_revision=2,
        candidate_id="candidate-1",
        stream_id="stream-1",
    )

    assert result.candidate_id == "candidate-1"
    assert result.stream_id == "stream-1"


@pytest.mark.parametrize(
    "data",
    [
        {
            "expected_revision": 2,
            "candidate_id": "",
            "stream_id": "stream-1",
        },
        {
            "expected_revision": True,
            "candidate_id": "candidate-1",
            "stream_id": "stream-1",
        },
        {
            "expected_revision": "2",
            "candidate_id": "candidate-1",
            "stream_id": "stream-1",
        },
        {
            "expected_revision": 2,
            "candidate_id": "candidate-1",
            "stream_id": "",
        },
    ],
)
def test_invalid_confirm_request(data):
    # Empty candidate/stream IDs are invalid.
    # A boolean or string revision is not a strict integer.
    """Verify that the confirmation schema rejects invalid identifiers and revision values.

    :param data: Invalid confirmation request fields.
    """
    with pytest.raises(ValidationError):
        ConfirmRequest(**data)


def test_confirm_rejects_browser_owned_evidence():
    # The browser identifies evidence. It cannot supply text, label or score.
    """Verify that the confirmation schema rejects client-supplied transcript evidence."""
    with pytest.raises(ValidationError):
        ConfirmRequest(
            expected_revision=2,
            candidate_id="candidate-1",
            stream_id="stream-1",
            text="ماء",
            score=0.94,
        )


def test_valid_transcript_replacement():
    """Verify replacement accepts existing item identities alongside new text entries and preserves the
    requested revision.
    """
    result = TranscriptReplaceRequest(
        expected_revision=3,
        items=[
            TranscriptReplacementItem(item_id="item-1", text="ماء"),
            TranscriptReplacementItem(text="مرحبا"),
        ],
    )

    assert result.items[0].text == "ماء"
    assert result.items[1].item_id is None


def test_empty_transcript_replacement_is_valid():
    # An empty list is a valid full replacement that clears all transcript items.
    """Verify that replacing a transcript with an empty list is allowed."""
    result = TranscriptReplaceRequest(expected_revision=3, items=[])
    assert result.items == []


@pytest.mark.parametrize(
    "text",
    [
        "",
        "أ" * 2001,
    ],
)
def test_invalid_transcript_item_text(text):
    # Item text must contain 1 to 2000 Unicode code points.
    """Check replacement text validation for empty and overlong values.

    :param text: Invalid text value supplied by the parametrized test.
    """
    with pytest.raises(ValidationError):
        TranscriptReplacementItem(text=text)


def test_transcript_item_rejects_provenance_fields():
    # Provenance fields are server-owned and must not come from the browser.
    """Verify that replacement items reject client-supplied model provenance."""
    with pytest.raises(ValidationError):
        TranscriptReplacementItem(
            text="ماء",
            source="model",
            score=0.94,
            label_id="WORD_WATER",
        )


@pytest.mark.parametrize("revision", [True, "3", -1])
def test_invalid_transcript_replacement_revision(revision):
    # Revision must be a real, nonnegative integer.
    """Verify that replacement requires a strict nonnegative revision.

    :param revision: Invalid revision value supplied by the parametrized test.
    """
    with pytest.raises(ValidationError):
        TranscriptReplaceRequest(expected_revision=revision, items=[])


def test_transcript_replacement_rejects_too_many_items():
    # The initial contract allows at most 2000 items.
    """Verify that replacement rejects more than 2,000 transcript items."""
    items = [TranscriptReplacementItem(text="ماء")] * 2001

    with pytest.raises(ValidationError):
        TranscriptReplaceRequest(expected_revision=3, items=items)


def test_small_mutation_requests():
    """Verify that spacing, clearing, and ending accept the same valid revision."""
    assert SpaceRequest(expected_revision=3).expected_revision == 3
    assert TranscriptClearRequest(expected_revision=3).expected_revision == 3
    assert EndRequest(expected_revision=3).expected_revision == 3


@pytest.mark.parametrize(
    "value",
    [True, "3", -1],
)
def test_small_mutation_requests_reject_invalid_revision(value):
    # Clear, space and end use the same strict transcript revision rule.
    """Verify that spacing, clearing, and ending all reject invalid revisions.

    :param value: Invalid strict revision case shared across all three request models.
    """
    for request_type in (SpaceRequest, TranscriptClearRequest, EndRequest):
        with pytest.raises(ValidationError):
            request_type(expected_revision=value)


def test_valid_query_schemas():
    """Verify that the vocabulary query accepts word mode and TXT export accepts an integer revision."""
    assert VocabularyQuery(mode="word").mode == "word"
    assert ExportQuery(format="txt", revision=3).revision == 3


@pytest.mark.parametrize(
    "request_type,data",
    [
        (VocabularyQuery, {"mode": "speech"}),
        (ExportQuery, {"format": "csv", "revision": 3}),
        (ExportQuery, {"format": "txt", "revision": True}),
        (ExportQuery, {"format": "txt", "revision": "3"}),
    ],
)
def test_invalid_query_schemas(request_type, data):
    # Vocabulary is limited to public modes.
    # Export is limited to txt and requires a strict integer revision.
    """Verify that malformed vocabulary and export queries raise a validation error.

    :param request_type: Request model to instantiate, either VocabularyQuery or ExportQuery.
    :param data: Invalid query values for the selected schema.
    """
    with pytest.raises(ValidationError):
        request_type(**data)
