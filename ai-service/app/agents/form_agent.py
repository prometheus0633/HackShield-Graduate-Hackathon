from app.schemas.agent_result import AgentResult
from app.schemas.attributes import DeclaredAmount, Incident, PolicyReference, VehicleIdentity
from app.services.evidence_builder import build
from app.utils.normalization import incident_type, money, normalize_date


def extract(request):
    result = AgentResult(claim_id=request.claim_id, agent="form_agent")
    result.metrics.extraction_method = "structured_fields"
    form = request.form
    incident = form["incident"]
    date_value = normalize_date(incident.get("date"))
    description = incident.get("description")
    if description is not None and not isinstance(description, str):
        raise ValueError("incident.description must be a string")
    result.evidences.append(
        build(
            request.claim_id,
            "form",
            "claim.json#/incident",
            "The declaration records the following incident facts; the event is not verified.",
            Incident(
                incident_date=date_value,
                incident_type=incident_type(incident.get("type")),
                description=description,
                original_declaration=form,
            ),
        )
    )
    for key in ("date", "description"):
        if not incident.get(key):
            result.fail("extraction_failed", f"Missing incident {key}.")
    if not incident.get("type"):
        result.warnings.append(
            "Incident type unavailable; free text was not treated as explicit type."
        )
    amount = form.get("estimated_amount_eur", incident.get("estimated_amount_eur"))
    if amount is not None:
        path = (
            "#/estimated_amount_eur"
            if "estimated_amount_eur" in form
            else "#/incident/estimated_amount_eur"
        )
        result.evidences.append(
            build(
                request.claim_id,
                "form",
                "claim.json" + path,
                "The claimant declares an estimated EUR amount.",
                DeclaredAmount(declared_amount_eur=float(money(amount))),
            )
        )
    else:
        result.fail("extraction_failed", "Declared repair amount is unavailable.")
    policy = form.get("policy", {})
    if not isinstance(policy, dict):
        raise ValueError("policy must be an object")
    policy_id = form.get("policy_id", policy.get("policy_id"))
    if policy_id is not None:
        if not isinstance(policy_id, str) or not policy_id.strip():
            raise ValueError("policy_id must be a nonempty string")
        path = "#/policy_id" if "policy_id" in form else "#/policy/policy_id"
        result.evidences.append(
            build(
                request.claim_id,
                "form",
                "claim.json" + path,
                "The claimant references this policy; Java must verify it.",
                PolicyReference(policy_id=policy_id),
            )
        )
    vehicle = form.get("vehicle")
    if vehicle:
        if not isinstance(vehicle, dict):
            raise ValueError("vehicle must be an object")
        identity = VehicleIdentity(
            vehicle_model=vehicle.get("model"),
            vin=vehicle.get("vin"),
            registration=vehicle.get("registration"),
        )
        if any((identity.vehicle_model, identity.vin, identity.registration)):
            result.evidences.append(
                build(
                    request.claim_id,
                    "form",
                    "claim.json#/vehicle",
                    "The declaration supplies vehicle identifiers.",
                    identity,
                )
            )
    return result
