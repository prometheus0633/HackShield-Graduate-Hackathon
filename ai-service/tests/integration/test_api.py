import io
import json
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr

from app.config import REPO_ROOT
from app.main import create_app
from app.providers.openai_compatible import OpenAICompatible
from app.schemas.evidence import Evidence
from evaluation.harness import cases, run_case


def png():
    image = Image.new("RGB", (320, 240), "white")
    # Nonuniform test image, not a damage prediction.
    for x in range(320):
        for y in range(240):
            image.putpixel((x, y), ((x * 17) % 256, (y * 19) % 256, (x + y) % 256))
    stream = io.BytesIO()
    image.save(stream, "PNG")
    return stream.getvalue()


def test_complete_actual_cases(client):
    for claim, root in cases():
        run = run_case(client, claim, root)
        assert run["agents"][0]["result"]["status"] == "success"
        assert len(run["agents"][-1]["result"]["evidences"]) == 5
        for entry in run["agents"]:
            result = entry["result"]
            client.app.state.services.validator.evidences(
                [Evidence.model_validate(e) for e in result["evidences"]]
            )
            assert "decision" not in result and "fraud_score" not in result
            if result["agent"] == "vision_agent":
                assert result["status"] == "partial"
                assert any(e["code"] == "provider_unavailable" for e in result["errors"])


def test_mock_vision_success(settings):
    settings.ai_provider = "openai"
    settings.vision_model = "test-only"
    settings.llm_api_key = SecretStr("test-only")
    provider = OpenAICompatible(settings)
    provider.client.close()

    def handler(request):
        body = json.loads(request.content)
        assert "claim_id" not in json.dumps(body["messages"])
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "damage_detected": False,
                                    "damage_side": "unknown",
                                    "damaged_parts": [],
                                    "image_quality": "acceptable",
                                    "is_synthetic_illustration": None,
                                    "uncertainties": ["Mock test only"],
                                    "model_reported_confidence": 0.5,
                                }
                            )
                        }
                    }
                ]
            },
        )

    provider.client = httpx.Client(transport=httpx.MockTransport(handler))
    with TestClient(create_app(settings, provider)) as client:
        response = client.post(
            "/extract/image",
            data={"claim_id": "A", "attachment_id": "att-1"},
            files={"file": ("random.jpg", png(), "image/jpeg")},
        )
        assert response.status_code == 200
        result = response.json()
        assert result["status"] == "success"
        assert len(result["evidences"]) == 2
        assert result["metrics"]["estimated_cost_usd"] is None
        assert result["evidences"][0]["attributes"]["original_format"] == "png"


@pytest.mark.parametrize("mode", ["timeout", "invalid_output", "contradictory_output"])
def test_model_failure_keeps_metadata(settings, mode):
    settings.ai_provider = "openai"
    settings.vision_model = "test-only"
    settings.llm_api_key = SecretStr("test-only")
    settings.max_retries = 0
    provider = OpenAICompatible(settings)
    provider.client.close()

    def handler(request):
        if mode == "timeout":
            raise httpx.ReadTimeout("private")
        if mode == "contradictory_output":
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "damage_detected": True,
                                        "damage_side": "left",
                                        "damaged_parts": [
                                            {
                                                "part": "front_left_door",
                                                "damage_type": "dent",
                                                "severity": "moderate",
                                            }
                                        ],
                                        "image_quality": "unknown",
                                        "is_synthetic_illustration": True,
                                        "uncertainties": ["the damage is not visible in the image"],
                                        "model_reported_confidence": 0.75,
                                    }
                                )
                            }
                        }
                    ]
                },
            )
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    provider.client = httpx.Client(transport=httpx.MockTransport(handler))
    with TestClient(create_app(settings, provider)) as client:
        result = client.post(
            "/extract/image",
            data={"claim_id": "c", "attachment_id": "att"},
            files={"file": ("image.png", png())},
        ).json()
        assert result["status"] == "partial"
        assert len(result["evidences"]) == 1
        assert result["errors"][0]["code"] in {
            "provider_timeout",
            "extraction_failed",
            "needs_human_review",
        }


def test_corrupt_missing_and_unsupported(client):
    base = {"claim_id": "C", "attachment_id": "att", "document_type": "estimate"}
    assert client.post("/extract/document", data=base).status_code == 422
    for data, code in [(b"", 422), (b"%PDF-invalid", 422), (b"PK\x03\x04binary", 415)]:
        response = client.post("/extract/document", data=base, files={"file": ("x.pdf", data)})
        assert response.status_code == code
        assert response.json()["error"]["code"] == "invalid_input"
    response = client.post("/extract/image", data=base, files={"file": ("x.png", b"corrupted")})
    assert response.status_code == 422
    result = client.post(
        "/extract/document", data=base, files={"file": ("x.txt", b"Reference: DEV-X")}
    ).json()
    assert result["status"] == "partial"
    assert any(e["code"] == "extraction_failed" for e in result["errors"])


def test_invalid_store_and_duplicate_ids(client, claim):
    request = {
        "claim_id": claim["claim_id"],
        "contract_id": "auto-policy-synthetic",
        "evidence_store": {},
    }
    assert client.post("/analyze/contract", json=request).status_code == 422
    run = run_case(client, claim, REPO_ROOT / "data/synthetic-dataset")
    request = run["contract_request"]
    request["evidence_store"]["evidences"] *= 2
    assert client.post("/analyze/contract", json=request).status_code == 422
    request["evidence_store"]["evidences"] = []
    request["evidence_store"]["claim_id"] = "OTHER"
    assert client.post("/analyze/contract", json=request).status_code == 422
    request["evidence_store"]["claim_id"] = claim["claim_id"]
    request["contract_id"] = "missing"
    assert client.post("/analyze/contract", json=request).status_code == 404


def test_concurrency_and_invalid_form(client, claim):
    def submit(index):
        body = dict(claim, claim_id=f"CONCURRENT-{index}")
        return client.post(
            "/extract/form", json={"claim_id": body["claim_id"], "form": body}
        ).json()

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(submit, range(8)))
    identifiers = [e["evidence_id"] for r in results for e in r["evidences"]]
    assert len(set(identifiers)) == len(identifiers)
    claim["incident"]["date"] = "impossible"
    assert (
        client.post(
            "/extract/form", json={"claim_id": claim["claim_id"], "form": claim}
        ).status_code
        == 422
    )


def test_upload_size(settings):
    settings.max_upload_size_mb = 1
    with TestClient(create_app(settings)) as client:
        for size in (1_100_000, 2_200_000):
            response = client.post(
                "/extract/image",
                data={"claim_id": "c", "attachment_id": "a"},
                files={"file": ("big.png", b"x" * size)},
            )
            assert response.status_code == 413


def test_malformed_fact_types_are_request_errors(client, claim):
    run = run_case(client, claim, REPO_ROOT / "data/synthetic-dataset")
    request = run["contract_request"]
    request["evidence_store"]["evidences"][0]["attributes"]["policy_id"] = {"invalid": "object"}
    assert client.post("/analyze/contract", json=request).status_code == 422


def test_bad_document_amount_is_structured(client):
    result = client.post(
        "/extract/document",
        data={"claim_id": "c", "attachment_id": "att", "document_type": "invoice"},
        files={"file": ("x.txt", b"Total: 12.1234 EUR")},
    )
    assert result.status_code == 200
    assert result.json()["status"] == "failed"
    assert result.json()["errors"][0]["code"] == "extraction_failed"
