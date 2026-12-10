from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.agents.form_agent import extract
from app.schemas.evidence import Evidence
from app.schemas.requests import FormRequest
from app.services.evidence_builder import evidence_id
from app.services.evidence_validator import EvidenceValidator, validate_citations, validate_quote
from app.utils.normalization import money, normalize_date, vehicle_parts


@pytest.mark.parametrize("raw", ["1 850,00", "1,850.00", "1850", "1\u202f850,00", 1850])
def test_money(raw):
    assert money(raw) == Decimal("1850.00")


@pytest.mark.parametrize("raw", ["NaN", "Infinity", -1, True, "1,23,4", "12.1234"])
def test_bad_money(raw):
    with pytest.raises(ValueError):
        money(raw)


def test_dates_parts():
    assert normalize_date("17/11/2026") == "2026-11-17"
    with pytest.raises(ValueError):
        normalize_date("2026-02-30")
    assert vehicle_parts("aile avant gauche et portière avant gauche") == [
        "front_left_door",
        "front_left_fender",
    ]


def test_ids():
    assert evidence_id("a", "b", "c", "d") == evidence_id("a", "b", "c", "d")
    assert evidence_id("a", "b", "c", "d") != evidence_id("x", "b", "c", "d")


def test_official_schema(settings, claim):
    result = extract(FormRequest(claim_id=claim["claim_id"], form=claim))
    validator = EvidenceValidator(settings.evidence_schema_path)
    validator.evidences(result.evidences)
    with pytest.raises(ValueError):
        validator.evidences(result.evidences * 2)
    with pytest.raises(ValueError):
        validate_citations(["ev-invented"], result.evidences)
    with pytest.raises(ValueError):
        validate_quote("fake", "source")
    assert result.evidences[0].attributes["original_declaration"] == claim


@pytest.mark.parametrize(
    "updates",
    [
        {"confidence": float("nan")},
        {"confidence": 1.1},
        {"evidence_id": "WRONG"},
        {"source_type": "txt"},
        {"attributes": {"amount": float("inf")}},
    ],
)
def test_evidence_validation(updates):
    values = dict(
        evidence_id="ev-a", source_type="form", source_ref="claim.json", claim="fact", confidence=1
    )
    values.update(updates)
    with pytest.raises(ValidationError):
        Evidence(**values)


def test_health_form(client, claim):
    assert client.get("/health").json()["capabilities"]["form"]
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200
    body = {"claim_id": claim["claim_id"], "form": claim}
    first = client.post("/extract/form", json=body)
    assert first.status_code == 200
    assert first.json()["status"] == "success"
    second = client.post("/extract/form", json=body).json()
    assert [e["evidence_id"] for e in first.json()["evidences"]] == [
        e["evidence_id"] for e in second["evidences"]
    ]


def test_part_aliases_do_not_overlap():
    from app.schemas.attributes import DamagedPart

    assert vehicle_parts("rear windshield") == ["rear_windshield"]
    assert vehicle_parts("left front door") == ["front_left_door"]
    result = DamagedPart(part="portière avant gauche", damage_type="bosse", severity="modéré")
    assert result.part == "front_left_door" and result.damage_type == "dent"


@pytest.mark.parametrize(
    "method, expected",
    [
        ("text", "extraction_reliability"),
        ("digital_pdf", "extraction_reliability"),
        ("ocr", "uncalibrated_heuristic"),
        ("vision_model", "uncalibrated_heuristic"),
    ],
)
def test_confidence_provenance_matches_method(method, expected):
    from app.schemas.attributes import DeclaredAmount
    from app.services.evidence_builder import build

    item = build(
        "c",
        "form",
        "claim.json",
        "Explicit value",
        DeclaredAmount(declared_amount_eur=1),
        method=method,
    )
    assert item.attributes["provenance"]["confidence_method"] == expected
