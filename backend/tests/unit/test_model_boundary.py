from dataclasses import replace
from unittest.mock import Mock

import pytest

from app.models.base import AdapterRegistry, Prediction, validate_prediction


def valid_prediction():
    """Create baseline valid usable recognition evidence for boundary tests.

    :returns: Prediction with consistent label, text, confidence, and version fields.
    """
    return Prediction("Alef", "ا", 0.9, False, True, model_version="test-model")


@pytest.mark.parametrize(
    ("score", "error", "message"),
    [
        ("0.9", TypeError, "numeric"),
        (True, TypeError, "boolean"),
        (float("nan"), ValueError, "finite"),
        (float("inf"), ValueError, "finite"),
        (-0.1, ValueError, "between"),
        (1.1, ValueError, "between"),
    ],
)
def test_prediction_rejects_invalid_adapter_scores(score, error, message):
    """Verify rejection of invalid score values using the expected exception type and diagnostic.

    :param score: Malformed score to put in the prediction.
    :param error: Expected exception class.
    :param message: Expected message pattern.
    """
    with pytest.raises(error, match=message):
        validate_prediction(replace(valid_prediction(), score=score))


@pytest.mark.parametrize(
    "changes",
    [{"text": None}, {"label_id": None}, {"neutral": True}, {"usable": False}],
)
def test_prediction_rejects_inconsistent_evidence(changes):
    """Verify that combinations of label, text, neutral, and usable fields obey the evidence contract.

    :param changes: Field overrides applied to a valid prediction.
    """
    with pytest.raises(ValueError):
        validate_prediction(replace(valid_prediction(), **changes))


def test_prediction_distinguishes_rejected_and_evaluated_neutral():
    """Verify that rejected evidence and evaluated neutral evidence retain their distinct flags at the
    adapter boundary.
    """
    for neutral in (False, True):
        prediction = Prediction(
            None, None, 0, neutral, False, model_version="test-model"
        )
        validated = validate_prediction(prediction)
        assert validated == prediction
        assert type(validated.score) is float


def test_registry_rejects_duplicate_and_unsupported_modes():
    """Verify that the registry accepts only the supported modes and refuses duplicate registration."""
    registry = AdapterRegistry()
    adapter = Mock()
    with pytest.raises(ValueError, match="alphabet or word"):
        registry.register("unknown", adapter)
    registry.register("word", adapter)
    with pytest.raises(ValueError, match="already registered"):
        registry.register("word", adapter)
    assert registry.get("word") is adapter
    assert registry.readiness() == {"alphabet": False, "word": True}
    registry.unregister("word")
    with pytest.raises(KeyError):
        registry.get("word")
