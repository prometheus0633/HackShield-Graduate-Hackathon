import json

from scripts.evaluate_agents import evaluate


def test_evaluation_outputs(client, tmp_path):
    metrics = evaluate(client, tmp_path, "deterministic_no_provider")
    assert metrics["claims"] == 5
    assert metrics["field_accuracy"] == 1
    assert metrics["citation_validity"] == 1
    assert metrics["real_photograph_damage_detection"] is None
    assert metrics["synthetic_damage_detection"]["precision"] is None
    assert metrics["synthetic_damage_detection"]["abstentions"] == 6
    assert metrics["synthetic_damage_detection"]["prediction_coverage"] == 0
    assert metrics["unique_labeled_image_sources"] == 3
    for name in (
        "agent-predictions.json",
        "metrics.json",
        "errors.json",
        "processing-times.csv",
        "evaluation-summary.md",
    ):
        assert (tmp_path / name).exists()
    assert json.loads((tmp_path / "metrics.json").read_text())["estimated_api_cost_usd"] == 0
