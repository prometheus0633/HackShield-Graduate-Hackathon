import json

import httpx
import pytest
from pydantic import SecretStr

from app.agents.document_agent import extract, suggestion_number
from app.providers.ollama_provider import OllamaProvider
from app.providers.openai_compatible import OpenAICompatible
from app.schemas.agent_result import Metrics
from app.schemas.attributes import DamageObservation, DocumentSuggestion, DocumentSuggestions
from app.schemas.errors import ServiceError

DAMAGE = {
    "damage_detected": True,
    "damage_side": "unknown",
    "damaged_parts": [{"part": "front_bumper", "damage_type": "dent", "severity": "minor"}],
    "image_quality": "acceptable",
    "is_synthetic_illustration": None,
    "uncertainties": ["Mock response for transport tests only"],
    "model_reported_confidence": 0.7,
}


def provider(settings, handler):
    settings.ai_provider = "openai"
    settings.llm_model = "test-model"
    settings.vision_model = "test-vision"
    settings.llm_api_key = SecretStr("test-only-not-a-real-key")
    settings.max_retries = 1
    result = OpenAICompatible(settings)
    result.client.close()
    result.client = httpx.Client(transport=httpx.MockTransport(handler))
    return result


def response(content=DAMAGE):
    return httpx.Response(
        200,
        json={
            "model": "test-version",
            "choices": [{"message": {"content": json.dumps(content)}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        },
    )


def test_openai_image_transport(settings):
    def handler(request):
        assert request.url.path == "/v1/chat/completions"
        body = json.loads(request.content)
        assert body["model"] == "test-vision"
        assert body["response_format"]["json_schema"]["strict"] is True
        assert body["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/png;")
        return response()

    service = provider(settings, handler)
    metrics = Metrics()
    result = service.generate("trusted", "untrusted", DamageObservation, metrics, image=b"png")
    assert result.damage_detected is True
    assert metrics.input_tokens == 10 and metrics.output_tokens == 5
    assert metrics.estimated_cost_usd is None
    service.close()


@pytest.mark.parametrize("failure", ["timeout", "rate_limit", "invalid_json", "unknown_part"])
def test_retries(settings, failure):
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            if failure == "timeout":
                raise httpx.ReadTimeout("timeout")
            if failure == "rate_limit":
                return httpx.Response(429)
            if failure == "invalid_json":
                return httpx.Response(200, json={"choices": [{"message": {"content": "garbage"}}]})
            return response(
                {
                    **DAMAGE,
                    "damaged_parts": [
                        {"part": "flying_door", "damage_type": "dent", "severity": "minor"}
                    ],
                }
            )
        return response()

    service = provider(settings, handler)
    metrics = Metrics()
    service.generate("trusted", "untrusted", DamageObservation, metrics)
    assert metrics.retries == 1 and len(calls) == 2
    service.close()


def test_timeout_exhausted(settings):
    def handler(request):
        raise httpx.ReadTimeout("secret raw provider error")

    service = provider(settings, handler)
    metrics = Metrics()
    with pytest.raises(ServiceError) as error:
        service.generate("trusted", "untrusted", DamageObservation, metrics)
    assert error.value.code == "provider_timeout"
    assert "secret" not in error.value.message
    assert metrics.input_tokens is None
    assert metrics.estimated_cost_usd is None
    service.close()


@pytest.mark.parametrize(
    "source,amount_text",
    [
        ("The repair cost is 1850 EUR", "1850"),
        ("The repair cost is 1850 EUR", "1850 EUR"),
        ("Le coût des réparations est de 1 850,00 EUR", "1 850,00 EUR"),
    ],
)
def test_document_grounding(settings, source, amount_text):
    suggestion = {
        "amounts": [
            {"page": 1, "line": 1, "quote": source, "amount_text": amount_text, "currency": "EUR"}
        ]
    }
    service = provider(settings, lambda request: response(suggestion))
    result = extract("c", "att", "estimate", source.encode(), settings, service)
    assert result.status == "success"
    assert result.metrics.extraction_method == "text+llm"
    assert result.evidences[0].attributes["repair_amount_eur"] == 1850
    suggestion["amounts"][0]["quote"] = "Invented Total: 999 EUR"
    result = extract("c", "att", "estimate", source.encode(), settings, service)
    assert result.status == "failed"
    assert any(e.code == "citation_invalid" for e in result.errors)
    service.close()


def test_missing_credentials_and_auth_rejection(settings):
    service = OpenAICompatible(settings)
    with pytest.raises(ServiceError, match="not configured"):
        service.generate("a", "b", DamageObservation, Metrics())
    service.close()
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(401)

    service = provider(settings, handler)
    with pytest.raises(ServiceError) as error:
        service.generate("a", "b", DamageObservation, Metrics())
    assert not error.value.retryable and len(calls) == 1
    service.close()


@pytest.mark.parametrize("text", ["1850 USD", "not available", "12.1234 EUR"])
def test_suggestion_normalization_rejects_invalid_values(text):
    item = DocumentSuggestion(page=1, line=1, quote=text, amount_text=text, currency="EUR")
    with pytest.raises(ServiceError) as exc:
        suggestion_number(item)
    assert exc.value.code == "citation_invalid"


def test_ollama_transport(settings):
    settings.ai_provider = "ollama"
    settings.llm_model = "test-only"
    service = OllamaProvider(settings)
    service.client.close()

    def handler(request):
        body = json.loads(request.content)
        assert body["format"]["type"] == "object" and not body["stream"]
        assert body["keep_alive"] == "5m"
        assert body["options"] == {
            "num_ctx": 4096,
            "num_predict": 768,
            "num_thread": 4,
            "temperature": 0,
            "repeat_penalty": 1.15,
        }
        return httpx.Response(
            200,
            json={
                "message": {"content": '{"amounts": []}'},
                "prompt_eval_count": 4,
                "eval_count": 3,
            },
        )

    service.client = httpx.Client(transport=httpx.MockTransport(handler))
    metrics = Metrics()
    assert service.generate("trusted", "untrusted", DocumentSuggestions, metrics).amounts == []
    assert metrics.estimated_cost_usd == 0
    service.close()


def test_ollama_truncated_output_keeps_usage(settings):
    settings.ai_provider = "ollama"
    settings.llm_model = "test-only"
    settings.max_retries = 2
    service = OllamaProvider(settings)
    service.client.close()
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(
            200,
            json={
                "message": {"content": '{"amounts": []}'},
                "done_reason": "length",
                "prompt_eval_count": 20,
                "eval_count": 768,
            },
        )

    service.client = httpx.Client(transport=httpx.MockTransport(handler))
    metrics = Metrics()
    with pytest.raises(ServiceError) as exc:
        service.generate("trusted", "untrusted", DocumentSuggestions, metrics)
    assert exc.value.code == "model_output_truncated"
    assert not exc.value.retryable
    assert metrics.input_tokens == 20 and metrics.output_tokens == 768
    assert metrics.estimated_cost_usd == 0
    assert len(calls) == 1
    service.close()


def test_gemini_sdk_transport(settings):
    pytest.importorskip("google.genai")
    from google import genai
    from google.genai import types

    from app.providers.gemini_provider import GeminiProvider

    settings.ai_provider = "gemini"
    settings.vision_model = "test-only"
    settings.gemini_api_key = SecretStr("test-only")
    service = GeminiProvider(settings)
    assert service.configured(vision=True)
    service.sdk.close()

    def handler(request):
        body = json.loads(request.content)
        assert "responseJsonSchema" in body["generationConfig"]
        assert body["contents"][0]["parts"][1]["inlineData"]["mimeType"] == "image/png"
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {"role": "model", "parts": [{"text": json.dumps(DAMAGE)}]},
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 4},
                "modelVersion": "test-version",
            },
        )

    service.sdk = genai.Client(
        api_key="test-only",
        http_options=types.HttpOptions(
            client_args={"transport": httpx.MockTransport(handler)},
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )
    metrics = Metrics()
    result = service.generate("trusted", "untrusted", DamageObservation, metrics, image=b"png")
    assert result.damage_detected
    assert metrics.input_tokens == 10
    service.close()


def test_malformed_usage_is_unavailable(settings):
    def handler(request):
        value = response().json()
        value["usage"] = {"prompt_tokens": -1, "completion_tokens": "invented"}
        return httpx.Response(200, json=value)

    service = provider(settings, handler)
    metrics = Metrics()
    service.generate("trusted", "untrusted", DamageObservation, metrics)
    assert metrics.input_tokens is None and metrics.estimated_cost_usd is None
    service.close()
