import pytest

from app.schemas.attributes import DamageObservation
from app.schemas.errors import ServiceError
from app.services.vision_validator import validate_observation
from evaluation.metrics import binary_metrics


def observation(present, limitation):
    return DamageObservation(
        damage_detected=present,
        damage_side="unknown",
        damaged_parts=[],
        image_quality="acceptable",
        is_synthetic_illustration=True,
        uncertainties=[limitation],
        model_reported_confidence=0.5,
    )


@pytest.mark.parametrize(
    "limitation",
    [
        "the damage is not visible in the image",
        "No visible damage is detected.",
        "Aucun dommage n'est visible sur l'image.",
        "Cannot determine whether damage is present.",
    ],
)
def test_explicit_contradictions(limitation):
    with pytest.raises(ServiceError, match="conflicts"):
        validate_observation(observation(True, limitation))


@pytest.mark.parametrize(
    "present,limitation",
    [
        (False, "the damage is not visible in the image"),
        (True, "the damage is not visible on the rear"),
        (True, "The exact damage type is unclear."),
        (None, "Cannot determine whether damage is present."),
    ],
)
def test_compatible_limitations(present, limitation):
    validate_observation(observation(present, limitation))


def test_abstentions_not_hidden():
    result = binary_metrics([(True, True), (None, True), (False, False), (True, False)])
    assert result["labeled_attempts"] == 4
    assert result["evaluated_predictions"] == 3
    assert result["abstentions"] == 1
    assert result["prediction_coverage"] == 0.75
    assert result["recall"] == 1
    assert result["recall_including_abstentions"] == 0.5
    assert result["precision"] == 0.5
