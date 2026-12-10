import json

import httpx
import pytest

from app.providers.ollama_provider import OllamaProvider
from app.schemas.errors import ServiceError
from scripts import ask_local


def test_local_qa_grounds_citations(settings, monkeypatch):
    settings.ai_provider = "ollama"
    settings.llm_model = "mock-local-only"
    service = OllamaProvider(settings)
    service.client.close()
    result = {
        "answer": "The policy deductible is subtracted after a covered claim is accepted.",
        "citations": [{"clause_id": "C-05", "quote": "the deductible stated in the policy"}],
        "insufficient_information": False,
    }

    def handler(request):
        body = json.loads(request.content)
        assert body["format"]["title"] == "Answer"
        assert "tools" not in body
        return httpx.Response(
            200,
            json={
                "message": {"content": json.dumps(result)},
                "prompt_eval_count": 20,
                "eval_count": 10,
            },
        )

    service.client = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(ask_local, "OllamaProvider", lambda config: service)
    response = ask_local.ask("How is the deductible applied?", settings)
    assert response["answer"]["citations"][0]["clause_id"] == "C-05"
    assert response["metrics"]["processing_time_ms"] > 0
    assert response["metrics"]["processing_time_ms"] >= response["metrics"]["provider_latency_ms"]
    assert response["metrics"]["extraction_method"] == "contract_qa"


def test_qa_rejects_cloud_configuration(settings):
    with pytest.raises(ValueError, match="requires AI_PROVIDER=ollama"):
        ask_local.ask("Question", settings)


def test_qa_rejects_fabricated_quotes(settings, monkeypatch):
    settings.ai_provider = "ollama"
    settings.llm_model = "mock-local-only"
    service = OllamaProvider(settings)
    service.client.close()
    service.client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={
                    "message": {
                        "content": json.dumps(
                            {
                                "answer": "Unsupported answer",
                                "citations": [{"clause_id": "C-05", "quote": "invented"}],
                                "insufficient_information": False,
                            }
                        )
                    }
                },
            )
        )
    )
    monkeypatch.setattr(ask_local, "OllamaProvider", lambda config: service)
    with pytest.raises(ServiceError, match="Unsupported model quotation"):
        ask_local.ask("Question", settings)
