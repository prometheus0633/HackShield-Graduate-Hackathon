import json

from jsonschema import Draft202012Validator

from app.schemas.evidence import Evidence, finite_json


class EvidenceValidator:
    def __init__(self, path):
        self.schema = json.loads(path.read_text())
        Draft202012Validator.check_schema(self.schema)
        self.store_validator = Draft202012Validator(self.schema)
        self.item_validator = Draft202012Validator(self.schema["properties"]["evidences"]["items"])

    def evidences(self, items):
        seen = set()
        for item in items:
            value = item.model_dump(mode="json", exclude_none=True)
            finite_json(value)
            self.item_validator.validate(value)
            if item.evidence_id in seen:
                raise ValueError("Duplicate evidence IDs")
            seen.add(item.evidence_id)

    def store(self, store, claim_id):
        finite_json(store)
        self.store_validator.validate(store)
        if store["claim_id"] != claim_id:
            raise ValueError("claim_id mismatch")
        items = [Evidence.model_validate(e) for e in store["evidences"]]
        self.evidences(items)
        for item in items:
            validate_fact_types(item.attributes)
            for key in ("supporting_evidence_ids",):
                if key in item.attributes:
                    validate_citations(item.attributes[key], items)
        return items


def validate_citations(ids, evidences):
    existing = {e.evidence_id for e in evidences}
    if not set(ids).issubset(existing):
        raise ValueError("Citation references missing evidence")


def validate_quote(quote, text):
    if not quote or quote not in text:
        raise ValueError("Quotation is absent from the source")


def validate_fact_types(attrs):
    """Validate Java facts consumed by predicates; arbitrary unused attributes remain compatible."""
    for key in (
        "policy_id",
        "contract_id",
        "product",
        "incident_date",
        "incident_type",
        "effective_from",
        "effective_to",
        "description",
    ):
        if attrs.get(key) is not None and not isinstance(attrs[key], str):
            raise ValueError(f"{key} must be a string or null")
    for key in ("authoritative", "damage_consistent", "damage_detected"):
        if attrs.get(key) is not None and not isinstance(attrs[key], bool):
            raise ValueError(f"{key} must be a boolean or null")
    for key in ("supporting_evidence_ids",):
        if key in attrs and (
            not isinstance(attrs[key], list) or not all(isinstance(v, str) for v in attrs[key])
        ):
            raise ValueError(f"{key} must contain string identifiers")
    if attrs.get("coverage") is not None:
        value = attrs["coverage"]
        if not isinstance(value, str | list) or (
            isinstance(value, list) and not all(isinstance(v, str) for v in value)
        ):
            raise ValueError("Invalid coverage facts")


def validate_assessment(assessment, evidences, clauses):
    matching = [
        c
        for c in clauses
        if c.clause_id == assessment.clause_id
        and c.contract_id == assessment.contract_id
        and c.contract_version == assessment.contract_version
    ]
    if len(matching) != 1:
        raise ValueError("Unknown clause or contract version")
    validate_quote(assessment.quote, matching[0].text)
    validate_citations(assessment.supporting_evidence_ids, evidences)
    for condition in assessment.conditions:
        validate_citations(condition.evidence_ids, evidences)
        if not set(condition.evidence_ids) <= set(assessment.supporting_evidence_ids):
            raise ValueError("Condition citations missing from supporting evidence")
