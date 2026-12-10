import json

import pytest

from app.config import REPO_ROOT
from app.rag.indexer import ContractIndex
from app.rag.loader import load_contract
from app.rag.reasoner import Facts, assess
from app.rag.retriever import bm25, retrieve
from app.schemas.errors import ServiceError
from app.schemas.evidence import Evidence


def policy_evidence():
    policy = json.loads((REPO_ROOT / "data/synthetic-dataset/policies.json").read_text())[0]
    return Evidence(
        evidence_id="ev-policy",
        source_type="contract",
        source_ref="policies.json#/0",
        claim="Authoritative test policy lookup",
        confidence=1,
        attributes={
            **policy,
            "evidence_type": "policy_facts",
            "authoritative": True,
            "contract_id": "auto-policy-synthetic",
        },
    )


def form_evidences():
    return [
        Evidence(
            evidence_id="ev-incident",
            source_type="form",
            claim="Declared facts",
            confidence=1,
            attributes={
                "incident_date": "2026-11-17",
                "incident_type": "collision",
                "description": "Impact",
            },
        ),
        Evidence(
            evidence_id="ev-policy-ref",
            source_type="form",
            claim="Declared policy",
            confidence=1,
            attributes={"policy_id": "POL-SYN-AUTO-001"},
        ),
    ]


def test_chunking_retrieval_and_persistence(settings):
    index = ContractIndex(settings)
    clauses, method = retrieve(index, "auto-policy-synthetic", "mechanical failure")
    assert len(clauses) == 5
    assert clauses[0].clause_id == "C-02"
    assert method == "full_clause_lexical"
    assert all(c.source_ref.endswith(c.clause_id) for c in clauses)
    assert (settings.contract_index_dir / "auto-policy-synthetic.json").exists()
    assert (
        ContractIndex(settings).get("auto-policy-synthetic")[0]
        == index.get("auto-policy-synthetic")[0]
    )
    with pytest.raises(ServiceError):
        index.get("../unrelated")
    assert bm25("collision", ["collision collision", "glass"])[0] > 0


def test_change_invalidation_and_contract_filtering(settings, tmp_path):
    root = tmp_path / "contracts"
    root.mkdir()
    (root / "a.md").write_text("## Clause C-01 - A\n\nCollision A")
    (root / "b.md").write_text("## Clause C-01 - B\n\nCollision B")
    settings.contract_data_dir = root
    index = ContractIndex(settings)
    old = index.get("a")[0][0]
    assert all(c.contract_id == "a" for c in retrieve(index, "a", "collision B")[0])
    (root / "a.md").write_text("## Clause C-01 - A\n\nModified A")
    new = index.get("a")[0][0]
    assert old.contract_version != new.contract_version
    assert new.text == "Modified A"


def test_reasoning_does_not_decide(settings):
    clauses, _ = ContractIndex(settings).get("auto-policy-synthetic")
    evidences = [*form_evidences(), policy_evidence()]
    facts = Facts(evidences, "auto-policy-synthetic")
    results = {c.clause_id: assess(c, facts, "full_clause_lexical") for c in clauses}
    assert results["C-01"].assessment == "unknown"  # no Java consistency finding
    states = {c.name: c.status for c in results["C-01"].conditions}
    assert states["policy_active"] == states["coverage_membership"] == "satisfied"
    assert results["C-04"].assessment == "unknown"
    assert results["C-04"].requires_java_evaluation
    assert results["C-05"].deductible_eur == 300
    assert results["C-05"].assessment == "unknown"
    assert results["C-03"].assessment == "unknown"  # missing damage evidence != failed condition
    assert set(results["C-01"].supporting_evidence_ids) <= {e.evidence_id for e in evidences}


def test_mismatched_policy_and_conflicts(settings):
    clauses, _ = ContractIndex(settings).get("auto-policy-synthetic")
    policy = policy_evidence()
    policy.attributes["policy_id"] = "UNRELATED"
    facts = Facts([*form_evidences(), policy], "auto-policy-synthetic")
    assert facts.get("effective_from", policy=True)[0] is None
    evidences = form_evidences()
    contrary = evidences[0].model_copy(deep=True)
    contrary.evidence_id = "ev-conflict"
    contrary.attributes["incident_date"] = "2020-01-01"
    facts = Facts([*evidences, contrary, policy_evidence()], "auto-policy-synthetic")
    result = assess(clauses[0], facts, "full_clause_lexical")
    assert next(c.status for c in result.conditions if c.name == "policy_active") == "unknown"
    assert "incident_date" in facts.conflicts


def test_changed_wording_has_no_old_predicate(settings, tmp_path):
    path = tmp_path / "auto-policy-synthetic.md"
    path.write_text("## Clause C-01 - Collision damage\n\nCollision is never covered.")
    clause = load_contract(path)[0]
    result = assess(
        clause, Facts([*form_evidences(), policy_evidence()], clause.contract_id), "full"
    )
    assert result.assessment == "unknown"
    assert result.conditions[0].name == "unsupported_wording"


def test_fabricated_clause_citation(settings):
    from app.services.evidence_validator import validate_assessment

    clauses, _ = ContractIndex(settings).get("auto-policy-synthetic")
    evidences = [*form_evidences(), policy_evidence()]
    result = assess(clauses[0], Facts(evidences, "auto-policy-synthetic"), "full")
    result.quote = "Invented contract text"
    with pytest.raises(ValueError):
        validate_assessment(result, evidences, clauses)
    result.quote = clauses[0].text
    result.clause_id = "C-999"
    with pytest.raises(ValueError):
        validate_assessment(result, evidences, clauses)


def test_hybrid_ranking_retains_exclusions(settings):
    import numpy as np

    index = ContractIndex(settings)
    clauses, _ = index.get("auto-policy-synthetic")

    class Embeddings:
        model = object()

        def encode(self, texts):
            return np.array([[1.0, 0.0] for _ in texts])

    index.embeddings = Embeddings()
    index.get = lambda contract_id: (clauses, [[1.0, 0.0]] * len(clauses))
    ranked, method = retrieve(index, "auto-policy-synthetic", "collision")
    assert method == "hybrid_exhaustive"
    assert {c.clause_id for c in ranked} == {c.clause_id for c in clauses}


def test_missing_embeddings_fallback(settings):
    settings.embedding_model = "/nonexistent/local/model"
    index = ContractIndex(settings)
    assert index.embeddings.model is None
    assert retrieve(index, "auto-policy-synthetic", "collision")[1] == "full_clause_lexical"


def test_embedding_inference_failure_falls_back(settings):
    from app.rag.embeddings import LocalEmbeddings

    embedding = LocalEmbeddings("")

    class FailedModel:
        def encode(self, *args, **kwargs):
            raise RuntimeError("Local model cannot run")

    embedding.model = FailedModel()
    index = ContractIndex(settings)
    index.embeddings = embedding
    clauses, method = retrieve(index, "auto-policy-synthetic", "collision")
    assert len(clauses) == 5 and method == "full_clause_lexical"
    assert embedding.model is None
