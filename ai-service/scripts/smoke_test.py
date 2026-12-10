"""Smoke all five endpoints against a running service; no labels or mock predictions."""

import argparse
import json

import httpx

from app.config import REPO_ROOT


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--timeout", type=float, default=330, help="HTTP timeout in seconds")
    args = parser.parse_args()
    with httpx.Client(base_url=args.base_url, timeout=args.timeout) as client:
        health = client.get("/health")
        health.raise_for_status()
        claim = json.loads((REPO_ROOT / "data/synthetic-dataset/claims.json").read_text())[0]
        response = client.post("/extract/form", json={"claim_id": claim["claim_id"], "form": claim})
        response.raise_for_status()
        evidences = response.json()["evidences"]
        statuses = {"health": health.json()["status"], "form": response.json()["status"]}
        for endpoint, filename in [
            ("document", "repair-estimate.txt"),
            ("image", "damage-left-side.svg"),
        ]:
            data = {"claim_id": claim["claim_id"], "attachment_id": "att-" + endpoint}
            if endpoint == "document":
                data["document_type"] = "repair_estimate"
            response = client.post(
                "/extract/" + endpoint,
                data=data,
                files={
                    "file": (filename, (REPO_ROOT / "data/sample-claim" / filename).read_bytes())
                },
            )
            response.raise_for_status()
            evidences.extend(response.json()["evidences"])
            statuses[endpoint] = response.json()["status"]
        response = client.post(
            "/analyze/contract",
            json={
                "claim_id": claim["claim_id"],
                "contract_id": "auto-policy-synthetic",
                "evidence_store": {
                    "claim_id": claim["claim_id"],
                    "domain": "auto",
                    "evidences": evidences,
                    "fraud": {"score": 0, "signals": []},
                    "consistency": {"status": "ambiguous", "issues": ["Pending"]},
                },
            },
        )
        response.raise_for_status()
        assert len(response.json()["evidences"]) == 5
        statuses["contract"] = response.json()["status"]
        print(json.dumps(statuses, indent=2))


if __name__ == "__main__":
    main()
