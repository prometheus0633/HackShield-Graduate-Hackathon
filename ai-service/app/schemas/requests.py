from typing import Annotated, Any

from pydantic import Field, field_validator, model_validator

from app.schemas.evidence import StrictModel, finite_json

Identifier = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.-]+$")]


class FormRequest(StrictModel):
    claim_id: Identifier
    form: dict[str, Any]

    @field_validator("form")
    @classmethod
    def check_form(cls, value):
        finite_json(value)
        if not value or not isinstance(value.get("incident"), dict):
            raise ValueError("form.incident must be an object")
        return value

    @model_validator(mode="after")
    def matching_ids(self):
        if self.form.get("claim_id", self.claim_id) != self.claim_id:
            raise ValueError("claim_id mismatch")
        return self


class ContractRequest(StrictModel):
    claim_id: Identifier
    contract_id: Identifier
    evidence_store: dict[str, Any]
