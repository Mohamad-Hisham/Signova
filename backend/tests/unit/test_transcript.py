from types import SimpleNamespace

import pytest

from app.services.commands import RevisionConflict
from app.services.transcript import (
    CaptureActiveError,
    InvalidTranscriptItem,
    SpaceNotAllowedError,
    TranscriptLimitExceeded,
    WrongModeError,
    append_model_item,
    append_space,
    clear_transcript,
    derive_text,
    public_transcript_items,
    replace_transcript,
    validate_transcript,
)
from app.services.label_translation import english_for_label


def test_confirmed_items_keep_english_label_translation():
    """Verify that confirmed model items keep their English translation through transcript
    serialization.
    """
    record = transcript("word")
    item = append_model_item(
        record,
        text="مستشفى",
        english=english_for_label("karsl-92"),
        kind="word",
        label_id="karsl-92",
        score=0.97,
        model_version="test-v1",
    )

    assert item["english"] == "hospital"
    assert public_transcript_items(record.items)[0]["english"] == "hospital"


def test_english_label_translation_supports_alphabet_and_words():
    """Verify educational catalogue English mappings for alphabet letters and words, including unknown
    IDs.
    """
    assert english_for_label("Alef") == "Alef"
    assert english_for_label("karsl-169") == "open"
    assert english_for_label("unknown") is None


def transcript(mode="alphabet"):
    """Create an empty paused record for transcript service tests.

    :param mode: Recognition mode used by rendering and spacing rules.
    :returns: Lightweight session-like record at transcript revision zero.
    """
    return SimpleNamespace(
        mode=mode, status="paused", items=[], transcript_revision=0, updated_at=None
    )


def add_model_item(record, text, kind):
    """Append a synthetic model item with predictable provenance.

    :param record: Session-like transcript record to mutate.
    :param text: Recognized text to add.
    :param kind: Item kind that selects test English text and rendering mode.
    :returns: Appended confirmed item record.
    """
    return append_model_item(
        record,
        text=text,
        english="Test word" if kind == "word" else "Test letter",
        kind=kind,
        label_id="TEST",
        score=0.97,
        model_version="test-v1",
    )


def test_homogeneous_spacing_and_normalization():
    """Verify spacing and Unicode normalization in single-mode word and alphabet transcripts."""
    assert derive_text("word", [{"text": "مرحبا"}, {"text": " "}, {"text": "بكم"}]) == (
        "مرحبا بكم"
    )
    assert derive_text("alphabet", [{"text": "ا"}, {"text": "\u0654"}]) == "أ"
    assert (
        derive_text("alphabet", [{"text": "أ"}, {"text": " "}, {"text": "ب"}]) == "أ ب"
    )


def test_mixed_transcript_preserves_spacing_when_active_mode_changes():
    """Verify that mixed transcript spacing remains stable after the active recognition mode changes."""
    record = transcript("word")
    add_model_item(record, "مرحبا", "word")
    add_model_item(record, "بكم", "word")
    record.mode = "alphabet"
    add_model_item(record, "أ", "letter")
    add_model_item(record, "ب", "letter")
    append_space(record, 4)
    record.mode = "word"
    add_model_item(record, "شكرا", "word")
    record.mode = "alphabet"
    add_model_item(record, "ج", "letter")

    assert derive_text("alphabet", record.items) == "مرحبا بكم أب شكرا ج"
    assert derive_text("word", record.items) == "مرحبا بكم أب شكرا ج"
    assert record.transcript_revision == 7


def test_replacement_preserves_provenance_and_rendering_for_unchanged_items():
    """Verify that replacing text preserves unchanged items and their provenance while retaining
    appropriate rendering rules.
    """
    record = transcript("word")
    first = add_model_item(record, "مرحبا", "word")
    second = add_model_item(record, "بكم", "word")
    record.mode = "alphabet"
    replace_transcript(
        record,
        2,
        [
            {"item_id": first["item_id"], "text": first["text"]},
            {"item_id": second["item_id"], "text": "بك"},
            {"text": "ا\u0654\r\nب\rج\t"},
        ],
    )

    assert record.items[0] == first
    assert record.items[1]["item_id"] != second["item_id"]
    for item in record.items[1:]:
        assert item["kind"] == "manual"
        assert item["source"] == "user"
        assert item["confirmed_by"] == "edit"
        assert item["label_id"] is item["score"] is item["model_version"] is None
    assert derive_text("alphabet", record.items) == "مرحبا بك أ\nب\nج\t"
    assert derive_text("word", record.items) == "مرحبا بك أ\nب\nج\t"
    public = public_transcript_items(record.items)
    assert all("_render_mode" not in item for item in public)
    assert all(item["created_at"].endswith("Z") for item in public)
    assert record.transcript_revision == 3


@pytest.mark.parametrize(
    ("replacements", "bad_field"),
    [
        ([{"text": "أ"}, {"text": "ب\x00ج"}], "items.1.text"),
        ([{"text": "\ud800"}], "items.0.text"),
        ([{"text": ""}], "items.0.text"),
        ([{"text": "أ" * 2001}], "items.0.text"),
        ([{"item_id": "foreign-id", "text": "أ"}], "items.0.item_id"),
    ],
)
def test_invalid_item_cannot_partially_replace_transcript(replacements, bad_field):
    """Verify that invalid replacement items leave the prior transcript and revision intact.

    :param replacements: Replacement list with a single invalid item.
    :param bad_field: Expected dotted path of the invalid field.
    """
    record = transcript()
    existing = add_model_item(record, "أ", "letter")

    with pytest.raises(InvalidTranscriptItem) as failure:
        replace_transcript(record, 1, replacements)

    assert failure.value.path == bad_field
    assert record.items == [existing]
    assert record.transcript_revision == 1


def test_duplicate_item_identity_cannot_partially_replace_transcript():
    """Verify that repeating an existing item ID aborts transcript replacement without applying
    changes.
    """
    record = transcript()
    existing = add_model_item(record, "أ", "letter")
    duplicate = {"item_id": existing["item_id"], "text": "ب"}

    with pytest.raises(InvalidTranscriptItem, match="Duplicate item ID"):
        replace_transcript(record, 1, [duplicate, duplicate])

    assert record.items == [existing]
    assert record.transcript_revision == 1


def test_transcript_limits_count_items_and_rendered_characters():
    """Verify that transcript limits are based on confirmed item count and rendered character count."""
    items = [{"kind": "word", "text": "أ"}, {"kind": "letter", "text": "ب"}]
    validate_transcript("word", items, max_items=2, max_characters=3)
    with pytest.raises(TranscriptLimitExceeded):
        validate_transcript("word", items, max_items=1)
    with pytest.raises(TranscriptLimitExceeded):
        validate_transcript("word", items, max_characters=2)


def test_append_and_replace_reject_limits_without_mutating_record():
    """Verify that over-limit append and replacement attempts keep the record unchanged."""
    record = transcript()
    replace_transcript(record, 0, [{"text": "أ" * 2000}] * 10)
    previous_items = record.items
    previous_time = record.updated_at

    with pytest.raises(TranscriptLimitExceeded):
        add_model_item(record, "ب", "letter")
    with pytest.raises(TranscriptLimitExceeded):
        replace_transcript(record, 1, [{"text": "أ" * 2000}] * 11)

    assert record.items is previous_items
    assert record.updated_at is previous_time
    assert record.transcript_revision == 1


def test_space_and_clear_enforce_state_revision_and_idempotent_order():
    """Verify revision checks, space restrictions, and the interaction between clearing and cached
    command replays.
    """
    record = transcript()
    with pytest.raises(SpaceNotAllowedError, match="Leading"):
        append_space(record, 0)
    add_model_item(record, "أ", "letter")
    with pytest.raises(RevisionConflict):
        append_space(record, 0)
    record.mode = "word"
    with pytest.raises(WrongModeError):
        append_space(record, 1)
    record.mode = "alphabet"
    record.status = "capturing"
    with pytest.raises(CaptureActiveError):
        append_space(record, 1)
    with pytest.raises(CaptureActiveError):
        replace_transcript(record, 1, [])
    record.status = "paused"
    append_space(record, 1)
    with pytest.raises(SpaceNotAllowedError, match="Repeated"):
        append_space(record, 2)
    with pytest.raises(RevisionConflict):
        clear_transcript(record, 1)
    clear_transcript(record, 2)
    assert record.items == []
    assert record.transcript_revision == 3
