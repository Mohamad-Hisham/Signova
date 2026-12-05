"""Derive and mutate the confirmed transcript while the session lock is held."""

import unicodedata
from datetime import datetime

from app.services.commands import check_revision
from app.utilities.ids import new_uuid
from app.utilities.time import utc_now

MAX_TRANSCRIPT_ITEMS = 2000
MAX_TRANSCRIPT_CHARACTERS = 20_000
MAX_ITEM_CHARACTERS = 2000


class TranscriptLimitExceeded(Exception):
    pass


class CaptureActiveError(Exception):
    pass


class WrongModeError(Exception):
    pass


class SpaceNotAllowedError(ValueError):
    pass


class InvalidTranscriptItem(ValueError):
    def __init__(self, index: int, field: str, reason: str) -> None:
        """Record a replacement validation error and locate its field within the item list.

        :param index: Zero-based index of the replacement item.
        :param field: Name of the rejected field.
        :param reason: Safe explanation for the validation failure.
        """
        super().__init__(reason)
        self.path = f"items.{index}.{field}"


def normalize_text(text: str) -> str:
    """Normalize transcript line endings to LF and compose Unicode characters using NFC.

    :param text: Raw transcript or item text.
    :returns: Normalized text.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return unicodedata.normalize("NFC", text)


def _render_mode(item: dict, default: str) -> str:
    """Select the spacing rules for one confirmed item from its kind or stored rendering mode.

    :param item: Internal transcript item.
    :param default: Session mode to use if a manual item has no stored mode.
    :returns: Mode used to render this item.
    """
    kind = item.get("kind")
    if kind == "word":
        return "word"
    if kind in ("letter", "space"):
        return "alphabet"
    return item.get("_render_mode", default)


def derive_text(mode: str, items: list[dict]) -> str:
    """Assemble transcript text with word separators and boundaries between alphabet and word runs.

    :param mode: Fallback recognition mode for items without one.
    :param items: Confirmed transcript items in display order.
    :returns: Normalized transcript string.
    """
    fragments: list[str] = []
    previous_mode = None
    for item in items:
        text = item["text"]
        item_mode = _render_mode(item, mode)
        if not text or (item_mode == "word" and not text.strip()):
            continue
        if previous_mode == item_mode == "word" or (
            fragments
            and previous_mode != item_mode
            and not fragments[-1][-1].isspace()
            and not text[0].isspace()
        ):
            fragments.append(" ")
        fragments.append(text)
        previous_mode = item_mode
    return normalize_text("".join(fragments))


def public_transcript_items(items: list[dict]) -> list[dict]:
    """Convert internal items to public fields without mutating the original list.

    :param items: Internal transcript items, possibly carrying rendering metadata and datetime
        values.
    :returns: Item copies with private render mode removed and datetime timestamps serialized.
    """
    wire_items = []
    for item in items:
        wire_item = {key: value for key, value in item.items() if key != "_render_mode"}
        if isinstance(created_at := wire_item["created_at"], datetime):
            wire_item["created_at"] = created_at.isoformat().replace("+00:00", "Z")
        wire_items.append(wire_item)
    return wire_items


def validate_transcript(
    mode: str,
    items: list[dict],
    *,
    max_items: int = MAX_TRANSCRIPT_ITEMS,
    max_characters: int = MAX_TRANSCRIPT_CHARACTERS,
) -> None:
    """Enforce both item-count and rendered-character budgets.

    :param mode: Recognition mode used as the rendering fallback.
    :param items: Proposed transcript items to check.
    :param max_items: Maximum allowed item count.
    :param max_characters: Maximum allowed length of the rendered Unicode text.
    :raises TranscriptLimitExceeded: The item count or rendered text exceeds its budget.
    """
    if len(items) > max_items:
        raise TranscriptLimitExceeded
    if len(derive_text(mode, items)) > max_characters:
        raise TranscriptLimitExceeded


def append_model_item(
    record,
    *,
    text: str,
    english: str | None = None,
    kind: str,
    label_id: str,
    score: float,
    model_version: str,
    confirmed_by: str = "manual",
) -> dict:
    """Append accepted model evidence, update the timestamp, and advance the transcript revision after
    validation.

    :param record: Session record whose lock the caller holds.
    :param text: Recognized Arabic text.
    :param english: Optional approved English gloss.
    :param kind: Public item kind, such as letter or word.
    :param label_id: Public model label ID.
    :param score: Model confidence score.
    :param model_version: Version of the adapter that produced the evidence.
    :param confirmed_by: How the prediction was confirmed.
    :returns: Confirmed item with a fresh ID and creation time.
    :raises TranscriptLimitExceeded: The append would exceed the transcript budget.
    """
    item = {
        "item_id": new_uuid(),
        "text": normalize_text(text),
        "english": normalize_text(english) if english else None,
        "kind": kind,
        "source": "model",
        "label_id": label_id,
        "score": score,
        "model_version": model_version,
        "confirmed_by": confirmed_by,
        "created_at": utc_now(),
    }
    candidates = [*record.items, item]
    validate_transcript(record.mode, candidates)
    record.items = candidates
    record.transcript_revision += 1
    record.updated_at = utc_now()
    return item


def append_space(record, expected_revision: int) -> None:
    """Insert one user space and advance the transcript revision and timestamp.

    :param record: Locked alphabet session record.
    :param expected_revision: Transcript revision expected by the caller.
    :returns: None after a successful append.
    :raises WrongModeError: The mode is not alphabet.
    :raises CaptureActiveError: A stream is still capturing.
    :raises SpaceNotAllowedError: The edit would add a leading or repeated space.
    :raises TranscriptLimitExceeded: The new transcript exceeds its limits.
    """
    check_revision(record, expected_revision)
    if record.mode != "alphabet":
        raise WrongModeError
    if record.status == "capturing":
        raise CaptureActiveError
    text = derive_text(record.mode, record.items)
    if not text:
        raise SpaceNotAllowedError("Leading space is not allowed.")
    if text.endswith(" "):
        raise SpaceNotAllowedError("Repeated space is not allowed.")

    item = {
        "item_id": new_uuid(),
        "text": " ",
        "english": None,
        "kind": "space",
        "source": "user",
        "label_id": None,
        "score": None,
        "model_version": None,
        "confirmed_by": "manual",
        "created_at": utc_now(),
    }
    candidates = [*record.items, item]
    validate_transcript(record.mode, candidates)
    record.items = candidates
    record.transcript_revision += 1
    record.updated_at = utc_now()


def replace_transcript(
    record,
    expected_revision: int,
    replacements: list[dict],
) -> None:
    """Replace the ordered transcript after validating every item and preserve evidence for unchanged
    text.

    :param record: Locked session record whose transcript is being edited.
    :param expected_revision: Expected transcript revision.
    :param replacements: Ordered item mappings with text and optional existing IDs.
    :returns: None. On success updates the items, revision, and timestamp.
    :raises CaptureActiveError: Capture must be paused before editing.
    :raises InvalidTranscriptItem: Text or an existing item ID is invalid.
    :raises TranscriptLimitExceeded: The replacement exceeds a transcript limit.
    """
    check_revision(record, expected_revision)
    if record.status == "capturing":
        raise CaptureActiveError

    existing_by_id = {item["item_id"]: item for item in record.items}
    seen_ids: set[str] = set()
    items: list[dict] = []

    for index, replacement in enumerate(replacements):
        item_id = replacement.get("item_id")
        text = normalize_text(replacement["text"])
        if not 1 <= len(text) <= MAX_ITEM_CHARACTERS:
            raise InvalidTranscriptItem(
                index, "text", "Expected 1 to 2000 code points."
            )
        if any(
            unicodedata.category(character) in ("Cc", "Cs") and character not in "\t\n"
            for character in text
        ):
            raise InvalidTranscriptItem(index, "text", "Contains an invalid character.")

        render_mode = record.mode
        if item_id is not None:
            if item_id in seen_ids:
                raise InvalidTranscriptItem(index, "item_id", "Duplicate item ID.")
            if item_id not in existing_by_id:
                raise InvalidTranscriptItem(index, "item_id", "Unknown item ID.")
            seen_ids.add(item_id)
            existing = existing_by_id[item_id]
            if existing["text"] == text:
                items.append(existing.copy())
                continue
            render_mode = _render_mode(existing, record.mode)

        items.append(
            {
                "item_id": new_uuid(),
                "text": text,
                "english": None,
                "kind": "manual",
                "source": "user",
                "label_id": None,
                "score": None,
                "model_version": None,
                "confirmed_by": "edit",
                "created_at": utc_now(),
                "_render_mode": render_mode,
            }
        )

    validate_transcript(record.mode, items)
    record.items = items
    record.transcript_revision += 1
    record.updated_at = utc_now()


def clear_transcript(record, expected_revision: int) -> None:
    """Drop all confirmed items and advance the transcript revision and timestamp.

    :param record: Locked session record to clear.
    :param expected_revision: Expected transcript revision.
    :raises RevisionConflict: The current revision differs from the caller's revision.
    """
    check_revision(record, expected_revision)
    record.items = []
    record.transcript_revision += 1
    record.updated_at = utc_now()
