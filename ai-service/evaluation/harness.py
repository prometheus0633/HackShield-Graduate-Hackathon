"""Evaluation/test-only orchestration. Never imported by production app code."""

import json

from app.config import REPO_ROOT
from app.schemas.evidence import Evidence
from app.services.evidence_builder import evidence_id


def cases():
    root = REPO_ROOT / "data/synthetic-dataset"
    for claim in json.loads((root / "claims.json").read_text()):
        yield claim, root
    yield (
        json.loads((REPO_ROOT / "data/sample-claim/claim.json").read_text()),
        REPO_ROOT / "data/sample-claim",
    )


def policy_fact(claim):
    policies = json.loads((REPO_ROOT / "data/synthetic-dataset/policies.json").read_text())
    for index, policy in enumerate(policies):
        if policy["policy_id"] == claim.get("policy_id"):
            return Evidence(
                evidence_id=evidence_id(
                    claim["claim_id"], "policies.json", "policy_facts", str(index)
                ),
                source_type="contract",
                source_ref=f"policies.json#/{index}",
                confidence=1,
                claim="Authoritative synthetic policy lookup simulated by the evaluation harness.",
                attributes={
                    **policy,
                    "evidence_type": "policy_facts",
                    "authoritative": True,
                    "contract_id": "auto-policy-synthetic",
                },
            ).model_dump(mode="json")
    return None


def run_case(client, claim, root):
    results = []
    form = client.post("/extract/form", json={"claim_id": claim["claim_id"], "form": claim})
    form.raise_for_status()
    results.append({"source": "claim.json", "result": form.json()})
    for index, attachment in enumerate(claim.get("attachments", [])):
        ref = attachment["path"] if isinstance(attachment, dict) else attachment
        path = (root / ref).resolve()
        if not path.is_relative_to(REPO_ROOT / "data"):
            raise ValueError("Evaluation attachment outside synthetic data root")
        is_image = path.suffix.lower() in {".svg", ".png", ".jpg", ".jpeg", ".webp"}
        data = {"claim_id": claim["claim_id"], "attachment_id": f"att-{index + 1:03d}"}
        if not is_image:
            data["document_type"] = "repair_estimate"
        response = client.post(
            "/extract/image" if is_image else "/extract/document",
            data=data,
            files={"file": (path.name, path.read_bytes(), "application/octet-stream")},
        )
        response.raise_for_status()
        results.append({"source": path.name, "result": response.json()})
    evidences = [e for entry in results for e in entry["result"]["evidences"]]
    policy = policy_fact(claim)
    if policy:
        evidences.append(policy)
    store = {
        "claim_id": claim["claim_id"],
        "domain": "auto",
        "evidences": evidences,
        "fraud": {"score": 0, "signals": []},
        "consistency": {"status": "ambiguous", "issues": ["Audit pending"]},
    }
    request = {
        "claim_id": claim["claim_id"],
        "contract_id": "auto-policy-synthetic",
        "evidence_store": store,
    }
    response = client.post("/analyze/contract", json=request)
    response.raise_for_status()
    results.append({"source": "auto-policy-synthetic", "result": response.json()})
    return {"claim_id": claim["claim_id"], "agents": results, "contract_request": request}
