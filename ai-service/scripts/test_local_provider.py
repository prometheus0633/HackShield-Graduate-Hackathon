"""Explicit live Ollama checks on synthetic inputs; never part of ordinary pytest.

These are development checks, not holdout accuracy estimates. Raw outputs are saved
even on failures, which cause a nonzero exit status after all checks finish.
"""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import httpx
from fastapi.testclient import TestClient

from app.config import SERVICE_ROOT, Settings
from app.main import create_app
from scripts.ask_local import ask


def run(settings):
    if settings.ai_provider != "ollama" or urlparse(settings.ollama_base_url).hostname not in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        raise ValueError("Live checks require a loopback Ollama server; no cloud calls allowed.")
    with httpx.Client(base_url=settings.ollama_base_url, timeout=10) as client:
        version = client.get("/api/version")
        version.raise_for_status()
        tags = client.get("/api/tags")
        tags.raise_for_status()
    checks = []
    for question, clause, insufficient in [
        ("How is the deductible applied?", "C-05", False),
        ("Les pannes mécaniques sans événement accidentel sont-elles couvertes ?", "C-02", False),
        ("What exact numeric deductible in EUR is stated in this contract?", None, True),
    ]:
        entry = {"kind": "contract_qa", "input": question}
        try:
            result = ask(question, settings)
            answer = result["answer"]
            entry["result"] = result
            entry["passed"] = answer["insufficient_information"] is insufficient and (
                clause is None or any(c["clause_id"] == clause for c in answer["citations"])
            )
        except Exception as exc:
            entry.update(passed=False, error_code=getattr(exc, "code", type(exc).__name__))
        checks.append(entry)
    with TestClient(create_app(settings)) as client:
        for source in [
            "The repair cost is 1850 EUR",
            "Le coût des réparations est de 1 850,00 EUR",
        ]:
            response = client.post(
                "/extract/document",
                data={
                    "claim_id": "CLM-LIVE-DOC",
                    "attachment_id": "att-001",
                    "document_type": "estimate",
                },
                files={"file": ("synthetic.txt", source.encode(), "text/plain")},
            )
            result = response.json()
            amounts = [
                e
                for e in result.get("evidences", [])
                if e["attributes"]["evidence_type"] == "repair_amount"
            ]
            checks.append(
                {
                    "kind": "document_llm_fallback",
                    "input": source,
                    "result": result,
                    "passed": response.status_code == 200
                    and result.get("status") == "success"
                    and len(amounts) == 1
                    and amounts[0]["attributes"]["repair_amount_eur"] == 1850
                    and amounts[0]["attributes"]["quote"] == source
                    and result["metrics"]["provider"] == "ollama",
                }
            )
    return {
        "mode": "real_local_model_development_checks",
        "generated_at": datetime.now(UTC).isoformat(),
        "ollama": version.json(),
        "models": [
            m
            for m in tags.json()["models"]
            if m["name"] in {settings.llm_model, settings.vision_model}
        ],
        "checks": checks,
        "passed": sum(c["passed"] for c in checks),
        "total": len(checks),
        "limitations": (
            "QA checks citation existence and expected abstention, not full semantic correctness."
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=SERVICE_ROOT / ".env.local")
    parser.add_argument(
        "--output",
        type=Path,
        default=SERVICE_ROOT / "evaluation/results-local/live-provider-checks.json",
    )
    args = parser.parse_args()
    result = run(Settings(_env_file=args.env_file))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(
        json.dumps(
            {"passed": result["passed"], "total": result["total"], "output": str(args.output)}
        )
    )
    if result["passed"] != result["total"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
