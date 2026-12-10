from typing import Annotated

from fastapi import APIRouter, Depends
from jsonschema import ValidationError

from app.agents.contract_agent import analyze
from app.dependencies import Services, services
from app.schemas.agent_result import AgentResult
from app.schemas.errors import ServiceError
from app.schemas.requests import ContractRequest
from app.utils.logging import execute

router = APIRouter(tags=["contract"])


@router.post("/analyze/contract", response_model=AgentResult)
def analyze_contract(request: ContractRequest, resources: Annotated[Services, Depends(services)]):
    try:
        evidences = resources.validator.store(request.evidence_store, request.claim_id)
    except (ValueError, ValidationError) as exc:
        raise ServiceError(
            "invalid_input", "Invalid EvidenceStore, claim ID or duplicate evidence.", 422
        ) from exc
    return execute(
        request.claim_id,
        "contract_agent",
        resources,
        lambda: analyze(request, resources.index, evidences),
    )
