"""Run from ai-service: python -m scripts.evaluate_agents [--real-model]."""

import argparse
import csv
import json
import platform
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import SERVICE_ROOT, Settings
from app.main import create_app
from app.rag.loader import load_contract
from app.schemas.evidence import Evidence
from app.services.evidence_validator import validate_citations
from evaluation.harness import cases, run_case
from evaluation.metrics import accuracy, binary_metrics, latency


def evaluate(client, output, mode):
    annotations = json.loads((SERVICE_ROOT / "evaluation/fixtures/annotations.json").read_text())
    predictions, errors, timings = [], [], []
    fields, amounts, dates, parts, clauses, retrieval, damage = [], [], [], [], [], [], []
    valid_evidence = total_evidence = valid_citations = total_citations = 0
    total_cost = 0.0
    costs_known = True
    schema = client.app.state.services.validator
    contract = {
        c.clause_id: c
        for c in load_contract(
            client.app.state.services.settings.contract_data_dir / "auto-policy-synthetic.md"
        )
    }
    observed_examples = {"correct": [], "incorrect": [], "false_positives": [], "abstentions": []}
    image_sources = set()
    for claim, root in cases():
        run = run_case(client, claim, root)
        predictions.append(run)
        expected = annotations["claims"][claim["claim_id"]]
        for entry in run["agents"]:
            result = entry["result"]
            timings.append(
                {
                    "claim_id": claim["claim_id"],
                    "agent": result["agent"],
                    "source": entry["source"],
                    "status": result["status"],
                    "processing_time_ms": result["metrics"]["processing_time_ms"],
                }
            )
            cost = result["metrics"]["estimated_cost_usd"]
            costs_known &= cost is not None
            total_cost += cost or 0
            errors.extend(
                {"claim_id": claim["claim_id"], "agent": result["agent"], **err}
                for err in result["errors"]
            )
            evidence = [Evidence.model_validate(e) for e in result["evidences"]]
            total_evidence += len(evidence)
            try:
                schema.evidences(evidence)
                valid_evidence += len(evidence)
            except ValueError:
                pass
            attrs = [e.attributes for e in evidence]

            def value(key, attrs=attrs):
                found = [a[key] for a in attrs if key in a and a[key] is not None]
                return found[0] if len(found) == 1 else None

            if result["agent"] == "form_agent":
                for key in ("incident_date", "declared_amount_eur", "incident_type"):
                    pair = (value(key), expected[key])
                    fields.append(pair)
                    if key == "incident_date":
                        dates.append(pair)
            if result["agent"] == "document_agent":
                target = annotations["documents"].get(entry["source"])
                if target:
                    for key in ("repair_amount_eur", "document_date", "damaged_parts"):
                        pair = (value(key), target[key])
                        fields.append(pair)
                        {
                            "repair_amount_eur": amounts,
                            "document_date": dates,
                            "damaged_parts": parts,
                        }[key].append(pair)
                        bucket = "correct" if pair[0] == pair[1] else "incorrect"
                        observed_examples[bucket].append(
                            {
                                "claim_id": claim["claim_id"],
                                "field": key,
                                "predicted": pair[0],
                                "expected": pair[1],
                            }
                        )
            if result["agent"] == "vision_agent":
                predicted = value("damage_detected")
                target = annotations["synthetic_images"].get(entry["source"])
                if isinstance(target, bool):
                    image_sources.add(entry["source"])
                    damage.append((predicted, target))
                    bucket = (
                        "abstentions"
                        if predicted is None
                        else "correct"
                        if predicted == target
                        else "incorrect"
                    )
                    observed_examples[bucket].append(
                        {
                            "claim_id": claim["claim_id"],
                            "source": entry["source"],
                            "field": "damage_detected",
                            "predicted": predicted,
                            "expected": target,
                        }
                    )
                    if predicted and not target:
                        observed_examples["false_positives"].append(
                            {"claim_id": claim["claim_id"], "source": entry["source"]}
                        )
            if result["agent"] == "contract_agent":
                found = {a["clause_id"]: a for a in attrs}
                retrieval.extend(
                    (identifier in found, True)
                    for identifier in annotations["retrieval_clause_ids"]
                )
                clauses.extend(
                    (found.get(key, {}).get("assessment"), expected[key])
                    for key in ("C-02", "C-03")
                )
                inputs = [
                    Evidence.model_validate(e)
                    for e in run["contract_request"]["evidence_store"]["evidences"]
                ]
                for attr in attrs:
                    total_citations += 1
                    try:
                        validate_citations(attr["supporting_evidence_ids"], inputs)
                        assert attr["quote"] == contract[attr["clause_id"]].text
                        assert (
                            attr["contract_version"] == contract[attr["clause_id"]].contract_version
                        )
                        valid_citations += 1
                    except (ValueError, KeyError, AssertionError):
                        pass
    extraction = [t for t in timings if t["agent"] != "contract_agent"]
    metrics = {
        "mode": mode,
        "python": platform.python_version(),
        "generated_at": datetime.now(UTC).isoformat(),
        "claims": len(predictions),
        "field_accuracy": accuracy(fields),
        "annotated_field_count": len(fields),
        "repair_amount_accuracy": accuracy(amounts),
        "date_accuracy": accuracy(dates),
        "vehicle_part_exact_match": accuracy(parts),
        "synthetic_damage_detection": binary_metrics(damage),
        "unique_labeled_image_sources": len(image_sources),
        "real_photograph_damage_detection": None,
        "clause_retrieval_recall": accuracy(retrieval),
        "clause_assessment_accuracy": accuracy(clauses),
        "clause_assessment_scope": "C-02 and C-03 only; five visible development cases",
        "citation_validity": valid_citations / total_citations if total_citations else None,
        "evidence_schema_validity": valid_evidence / total_evidence if total_evidence else None,
        "evidence_count": total_evidence,
        "latency_per_agent": latency([t["processing_time_ms"] for t in timings]),
        "extraction_failure_rate": sum(t["status"] != "success" for t in extraction)
        / len(extraction),
        "estimated_api_cost_usd": total_cost if costs_known else None,
        "examples": observed_examples,
        "limitations": [
            "Development data also used during implementation; no hidden holdout.",
            "Failure rate includes partial vision results when no model is configured.",
            "No decision, fraud, real-photo or trained-detector metrics.",
            "Confidence calibration and semantic citation entailment not measured.",
            "Image attempts include repeated source files; they are not independent samples.",
        ],
    }
    output.mkdir(parents=True, exist_ok=True)
    for name, value in [
        ("agent-predictions", predictions),
        ("metrics", metrics),
        ("errors", errors),
    ]:
        (output / f"{name}.json").write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    with (output / "processing-times.csv").open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(timings[0]))
        writer.writeheader()
        writer.writerows(timings)
    (output / "evaluation-summary.md").write_text(
        "# Agent evaluation\n\nMode: "
        + mode
        + ". No final insurance decisions are evaluated.\n\n"
        + "```json\n"
        + json.dumps(metrics, indent=2)
        + "\n```\n"
    )
    return metrics


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=SERVICE_ROOT / "evaluation/results")
    parser.add_argument("--env-file", type=Path, default=SERVICE_ROOT / ".env")
    parser.add_argument(
        "--real-model",
        action="store_true",
        help="Explicitly enable configured provider calls on supplied synthetic data.",
    )
    args = parser.parse_args()
    settings = (
        Settings(_env_file=args.env_file)
        if args.real_model
        else Settings(
            _env_file=None, ai_provider="none", llm_model="", vision_model="", embedding_model=""
        )
    )
    with TestClient(create_app(settings)) as client:
        if args.real_model and not client.get("/health").json()["provider_configured"]:
            raise SystemExit(
                "Real model evaluation requires configured credentials and model names."
            )
        metrics = evaluate(
            client,
            args.output,
            "real_model_synthetic" if args.real_model else "deterministic_no_provider",
        )
    print(json.dumps({k: v for k, v in metrics.items() if k != "examples"}, indent=2))


if __name__ == "__main__":
    main()
