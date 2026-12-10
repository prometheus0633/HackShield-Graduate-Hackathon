import hashlib
import json
from datetime import UTC, datetime

from pydantic import BaseModel

from app.schemas.evidence import Evidence


def evidence_id(claim_id: str, source: str, kind: str, observation: str) -> str:
    identity = json.dumps([claim_id, source, kind, observation], ensure_ascii=False)
    return "ev-" + hashlib.sha256(identity.encode()).hexdigest()[:32]


def build(
    claim_id,
    source_type,
    source_ref,
    claim,
    attributes: BaseModel,
    observation="0",
    confidence=1.0,
    method="deterministic",
    **provenance,
):
    attrs = attributes.model_dump(mode="json")
    if not source_ref:
        raise ValueError("Generated evidence requires a source location")
    attrs["provenance"] = {
        "extraction_method": method,
        "inference_timestamp": datetime.now(UTC).isoformat(),
        "confidence_method": "extraction_reliability"
        if method in {"deterministic", "text", "digital_pdf"}
        else "uncalibrated_heuristic",
        **provenance,
    }
    return Evidence(
        evidence_id=evidence_id(claim_id, source_ref, attrs["evidence_type"], observation),
        source_type=source_type,
        source_ref=source_ref,
        claim=claim,
        confidence=confidence,
        attributes=attrs,
    )
