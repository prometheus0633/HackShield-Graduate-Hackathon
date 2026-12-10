import json

from app.schemas.attributes import ClauseAssessment, Condition
from app.services.evidence_validator import validate_citations, validate_quote
from app.utils.normalization import money, normalize_date

# Predicates are version-bound to the exact supplied wording, never inferred from clause ID alone.
SUPPORTED_WORDING = {
    "C-01": (
        "Collision damage is covered when the incident occurs between the policy "
        "effective dates and the reported damage is consistent with the declared event."
    ),
    "C-02": (
        "Mechanical failure without an insured collision is excluded from "
        "`collision_damage` coverage."
    ),
    "C-03": (
        "The claimant must provide a description of the incident and reasonable "
        "evidence of the damage. Missing evidence does not prove fraud; it requires "
        "human review."
    ),
    "C-04": (
        "Material contradictions between the declared date, the damage description, the "
        "repair estimate and available history require a fraud review. A fraud signal "
        "is not, by itself, proof of fraud."
    ),
    "C-05": (
        "When a covered claim is accepted, the deductible stated in the policy is "
        "subtracted from the eligible repair amount."
    ),
}
PRODUCTS = {"auto-premium", "auto-standard", "auto-basic"}


class Facts:
    def __init__(self, evidences, contract_id):
        self.evidences = evidences
        self.contract_id = contract_id
        self.conflicts = []
        references = [
            (e.attributes.get("policy_id"), e.evidence_id)
            for e in evidences
            if e.source_type == "form" and e.attributes.get("policy_id")
        ]
        policy_ids = {value for value, _ in references}
        self.policy_id = next(iter(policy_ids)) if len(policy_ids) == 1 else None
        self.reference_ids = [identifier for _, identifier in references]
        self.policies = [
            e
            for e in evidences
            if e.source_type == "contract"
            and e.attributes.get("authoritative") is True
            and e.attributes.get("contract_id") == contract_id
            and e.attributes.get("policy_id") == self.policy_id
            and self.policy_id is not None
            and (contract_id != "auto-policy-synthetic" or e.attributes.get("product") in PRODUCTS)
        ]

    def get(self, key, policy=False):
        candidates = (
            self.policies if policy else [e for e in self.evidences if e.source_type == "form"]
        )
        values = [
            (e.attributes[key], e.evidence_id)
            for e in candidates
            if e.attributes.get(key) is not None
        ]
        distinct = {json.dumps(value, sort_keys=True) for value, _ in values}
        ids = [identifier for _, identifier in values]
        if policy and values:
            ids += self.reference_ids
        if len(distinct) != 1:
            if len(distinct) > 1:
                self.conflicts.append(key)
            return None, sorted(set(ids))
        return values[0][0], sorted(set(ids))


def condition(name, status="unknown", ids=None, detail="Evidence unavailable."):
    return Condition(name=name, status=status, evidence_ids=ids or [], detail=detail)


def assess(clause, facts, retrieval_method):
    conditions = []
    assessment = "unknown"
    deductible = None
    java = False
    supported = (
        clause.contract_id == "auto-policy-synthetic"
        and SUPPORTED_WORDING.get(clause.clause_id) == clause.text
    )
    if not supported:
        conditions = [
            condition("unsupported_wording", detail="No reviewed predicate for this wording.")
        ]
        java = True
    elif clause.clause_id == "C-01":
        incident, incident_ids = facts.get("incident_type")
        conditions.append(
            condition(
                "collision_event",
                "unknown"
                if incident in (None, "unknown")
                else "satisfied"
                if incident == "collision"
                else "not_satisfied",
                incident_ids,
                "Explicit declared incident type.",
            )
        )
        coverage, ids = facts.get("coverage", policy=True)
        status = "unknown"
        if isinstance(coverage, list) and all(isinstance(x, str) for x in coverage):
            status = "satisfied" if "collision_damage" in coverage else "not_satisfied"
        conditions.append(
            condition(
                "coverage_membership",
                status,
                ids,
                "Authoritative policy must belong to this declaration and contract.",
            )
        )
        date, date_ids = facts.get("incident_date")
        start, start_ids = facts.get("effective_from", policy=True)
        end, end_ids = facts.get("effective_to", policy=True)
        status = "unknown"
        try:
            if all((date, start, end)) and normalize_date(start) <= normalize_date(end):
                status = (
                    "satisfied"
                    if normalize_date(start) <= normalize_date(date) <= normalize_date(end)
                    else "not_satisfied"
                )
        except (ValueError, TypeError):
            pass
        conditions.append(
            condition(
                "policy_active",
                status,
                date_ids + start_ids + end_ids,
                "Inclusive effective date comparison.",
            )
        )
        # Consistency is Java's responsibility. A cited completed assessment may be supplied later.
        audits = [
            e
            for e in facts.evidences
            if e.attributes.get("evidence_type") == "consistency_assessment"
            and e.attributes.get("authoritative") is True
        ]
        audit_values = {
            e.attributes.get("damage_consistent")
            for e in audits
            if isinstance(e.attributes.get("damage_consistent"), bool)
        }
        status = "unknown"
        if len(audit_values) == 1:
            status = "satisfied" if next(iter(audit_values)) else "not_satisfied"
        conditions.append(
            condition(
                "damage_consistent",
                status,
                [e.evidence_id for e in audits],
                "Requires Java consistency assessment; no audit is performed here.",
            )
        )
        assessment = (
            "not_satisfied"
            if any(c.status == "not_satisfied" for c in conditions)
            else "satisfied"
            if all(c.status == "satisfied" for c in conditions)
            else "unknown"
        )
        java = status == "unknown"
    elif clause.clause_id == "C-02":
        incident, ids = facts.get("incident_type")
        assessment = (
            "unknown"
            if incident in (None, "unknown")
            else "applicable"
            if incident == "mechanical_failure"
            else "not_applicable"
        )
        conditions = [
            condition(
                "reported_excluded_event",
                assessment,
                ids,
                "Reported event type only; this is not a final coverage decision.",
            )
        ]
    elif clause.clause_id == "C-03":
        description, ids = facts.get("description")
        conditions.append(
            condition(
                "incident_description",
                "satisfied" if isinstance(description, str) and description.strip() else "unknown",
                ids,
                "A declared description is required.",
            )
        )
        damage = [
            e
            for e in facts.evidences
            if (e.source_type == "image" and e.attributes.get("damage_detected") is True)
            or (
                e.source_type == "pdf"
                and e.attributes.get("evidence_type") == "repair_details"
                and e.attributes.get("damaged_parts")
            )
        ]
        conditions.append(
            condition(
                "damage_evidence",
                "satisfied" if damage else "unknown",
                [e.evidence_id for e in damage],
                "Missing evidence remains unknown and does not prove fraud.",
            )
        )
        assessment = "satisfied" if all(c.status == "satisfied" for c in conditions) else "unknown"
        java = assessment == "unknown"
    elif clause.clause_id == "C-04":
        conditions = [
            condition(
                "final_fraud_and_consistency_review",
                detail="Java must evaluate material contradictions after merging results; "
                "the initial fraud score is not proof that checks passed.",
            )
        ]
        java = True
    elif clause.clause_id == "C-05":
        value, ids = facts.get("deductible_eur", policy=True)
        try:
            deductible = float(money(value)) if value is not None else None
        except ValueError:
            pass
        conditions = [
            condition(
                "policy_deductible",
                "satisfied" if deductible is not None else "unknown",
                ids,
                "Deductible is recorded without computing any payout.",
            ),
            condition(
                "claim_accepted", detail="Only Java determines acceptance and eligible amount."
            ),
        ]
        java = True
    supporting = sorted({i for c in conditions for i in c.evidence_ids})
    validate_citations(supporting, facts.evidences)
    validate_quote(clause.text, clause.text)
    return ClauseAssessment(
        clause_id=clause.clause_id,
        category=clause.category,
        assessment=assessment,
        supporting_evidence_ids=supporting,
        conditions=conditions,
        quote=clause.text,
        contract_id=clause.contract_id,
        contract_version=clause.contract_version,
        retrieval_method=retrieval_method,
        deductible_eur=deductible,
        requires_java_evaluation=java,
    )
