from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from app.schemas.evidence import StrictModel
from app.utils.normalization import fold, vehicle_parts

Part = Literal[
    "front_bumper",
    "rear_bumper",
    "front_left_fender",
    "front_right_fender",
    "rear_left_fender",
    "rear_right_fender",
    "front_left_door",
    "front_right_door",
    "rear_left_door",
    "rear_right_door",
    "left_headlight",
    "right_headlight",
    "hood",
    "windshield",
    "rear_windshield",
    "roof",
    "trunk",
    "wheel",
    "mirror",
    "unknown",
]
Assessment = Literal["satisfied", "not_satisfied", "applicable", "not_applicable", "unknown"]


class Incident(StrictModel):
    evidence_type: Literal["incident"] = "incident"
    incident_date: str | None
    incident_type: str
    description: str | None
    original_declaration: dict[str, Any]
    inferred: bool = False


class DeclaredAmount(StrictModel):
    evidence_type: Literal["declared_amount"] = "declared_amount"
    declared_amount_eur: float = Field(ge=0)


class PolicyReference(StrictModel):
    evidence_type: Literal["policy_reference"] = "policy_reference"
    policy_id: str
    authoritative: bool = False


class VehicleIdentity(StrictModel):
    evidence_type: Literal["vehicle_identity"] = "vehicle_identity"
    vehicle_model: str | None = None
    vin: str | None = None
    registration: str | None = None
    quote: str | None = None


class RepairAmount(StrictModel):
    evidence_type: Literal["repair_amount"] = "repair_amount"
    repair_amount_eur: float | None = Field(None, ge=0)
    amount: float = Field(ge=0)
    currency: str
    original_format: str
    quote: str


class RepairDetails(StrictModel):
    evidence_type: Literal["repair_details"] = "repair_details"
    damaged_parts: list[Part]
    repair_operations: list[str]
    quote: str
    original_format: str


class DocumentMetadata(StrictModel):
    evidence_type: Literal["document_metadata"] = "document_metadata"
    document_type: str
    original_format: str
    sha256: str
    estimate_reference: str | None = None
    document_date: str | None = None
    garage: str | None = None
    quote: str | None = None


class DamagedPart(StrictModel):
    part: Part
    damage_type: Literal[
        "dent", "scratch", "crack", "broken", "deformation", "shattered", "unknown"
    ]
    severity: Literal["minor", "moderate", "severe", "unknown"]

    @field_validator("part", mode="before")
    @classmethod
    def normalize_part(cls, value):
        parts = vehicle_parts(value) if isinstance(value, str) else []
        return parts[0] if len(parts) == 1 else value

    @field_validator("damage_type", "severity", mode="before")
    @classmethod
    def normalize_terms(cls, value):
        aliases = {
            "bosse": "dent",
            "rayure": "scratch",
            "fissure": "crack",
            "casse": "broken",
            "eclate": "shattered",
            "leger": "minor",
            "legere": "minor",
            "modere": "moderate",
            "severe": "severe",
        }
        return aliases.get(fold(value), value) if isinstance(value, str) else value


class DamageObservation(StrictModel):
    damage_detected: bool | None
    damage_side: Literal["left", "right", "front", "rear", "multiple", "unknown"]
    damaged_parts: list[DamagedPart]
    image_quality: Literal["good", "acceptable", "poor", "unknown"]
    is_synthetic_illustration: bool | None
    uncertainties: list[str]
    model_reported_confidence: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def coherent_damage(self):
        if self.damage_detected is not True and self.damaged_parts:
            raise ValueError("Damage parts require observed damage")
        return self


class VehicleDamage(DamageObservation):
    evidence_type: Literal["vehicle_damage"] = "vehicle_damage"


class ImageMetadata(StrictModel):
    evidence_type: Literal["image_metadata"] = "image_metadata"
    sha256: str
    perceptual_hash: str
    hash_algorithm: str = "phash-64"
    image_width: int
    image_height: int
    processed_width: int
    processed_height: int
    original_format: str
    image_quality: Literal["good", "acceptable", "poor", "unknown"]
    blur_laplacian_variance: float


class Condition(StrictModel):
    name: str
    status: Assessment
    evidence_ids: list[str]
    detail: str


class ClauseAssessment(StrictModel):
    evidence_type: Literal["clause_assessment"] = "clause_assessment"
    clause_id: str
    category: str
    assessment: Assessment
    supporting_evidence_ids: list[str]
    conditions: list[Condition]
    quote: str
    contract_id: str
    contract_version: str
    retrieval_method: str
    deductible_eur: float | None = Field(None, ge=0)
    requires_java_evaluation: bool = False


class DocumentSuggestion(StrictModel):
    # Only verbatim, located facts are accepted; free-form model claims never become evidence.
    page: int = Field(ge=1)
    line: int = Field(ge=1)
    quote: str = Field(min_length=1, max_length=2000)
    amount_text: str
    currency: Literal["EUR", "USD", "GBP", "CHF", "CAD", "MAD"]


class DocumentSuggestions(StrictModel):
    amounts: list[DocumentSuggestion] = Field(max_length=20)
