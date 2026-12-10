from app.rag.reasoner import Facts, assess
from app.rag.retriever import retrieve
from app.schemas.agent_result import AgentResult
from app.services.evidence_builder import build
from app.services.evidence_validator import validate_assessment


def analyze(request, index, evidences):
    result = AgentResult(claim_id=request.claim_id, agent="contract_agent")
    facts = Facts(evidences, request.contract_id)
    query = "coverage exclusions evidence deductible fraud review " + " ".join(
        str(e.attributes.get("incident_type", "")) for e in evidences
    )
    clauses, method = retrieve(index, request.contract_id, query)
    result.metrics.extraction_method = method
    for clause in clauses:
        assessment = assess(clause, facts, method)
        validate_assessment(assessment, evidences, clauses)
        result.evidences.append(
            build(
                request.claim_id,
                "contract",
                clause.source_ref,
                f"Clause {clause.clause_id}: {assessment.assessment}. See conditions.",
                assessment,
                observation=clause.contract_version,
                contract_version=clause.contract_version,
            )
        )
    if facts.conflicts:
        result.fail(
            "needs_human_review",
            "Conflicting values prevent assessment: " + ", ".join(sorted(set(facts.conflicts))),
        )
    if any(e.attributes["assessment"] == "unknown" for e in result.evidences):
        result.status = "partial"
        result.warnings.append(
            "Some conditions remain unknown or await Java review; no final decision made."
        )
    return result
