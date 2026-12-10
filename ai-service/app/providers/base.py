import json
import time
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import ValidationError

from app.schemas.errors import ServiceError


@dataclass
class ProviderReply:
    content: str | dict
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    truncated: bool = False


class Provider:
    def __init__(self, settings):
        self.settings = settings
        self.name = settings.ai_provider
        self.client = httpx.Client(timeout=settings.request_timeout_seconds, follow_redirects=False)

    def configured(self, vision=False):
        model = self.settings.vision_model if vision else self.settings.llm_model
        if not model or self.name == "none":
            return False
        if self.name == "openai":
            return bool(self.settings.llm_api_key.get_secret_value())
        if self.name == "gemini":
            return bool(self.settings.gemini_api_key.get_secret_value())
        return self.name == "ollama"

    def close(self):
        self.client.close()

    def request(self, system, content, schema, image=None):
        raise NotImplementedError

    def generate(self, system, content, output_model, metrics, image=None, guard=None):
        if not self.configured(vision=image is not None):
            raise ServiceError("provider_unavailable", "Required model/provider is not configured.")
        metrics.provider = self.name
        metrics.model = self.settings.vision_model if image is not None else self.settings.llm_model
        metrics.estimated_cost_usd = None
        started = time.perf_counter()
        total_in = total_out = 0
        usage_known = True
        try:
            for attempt in range(self.settings.max_retries + 1):
                metrics.retries = attempt
                reply = None
                try:
                    reply = self.request(system, content, output_model.model_json_schema(), image)
                    if isinstance(reply.model, str):
                        metrics.model = reply.model
                    if not all(
                        type(count) is int and 0 <= count <= 100_000_000
                        for count in (reply.input_tokens, reply.output_tokens)
                    ):
                        usage_known = False
                    else:
                        total_in += reply.input_tokens
                        total_out += reply.output_tokens
                    if reply.truncated:
                        raise ServiceError(
                            "model_output_truncated",
                            "Model output reached its generation limit; "
                            "no prediction was accepted.",
                        )
                    if isinstance(reply.content, str) and len(reply.content) > 200_000:
                        raise ValueError("Model response exceeds limit")
                    parsed = (
                        output_model.model_validate_json(reply.content)
                        if isinstance(reply.content, str)
                        else output_model.model_validate(reply.content)
                    )
                    if guard:
                        guard(parsed)
                    return parsed
                except httpx.HTTPStatusError as exc:
                    transient = exc.response.status_code in {408, 429, 500, 502, 503, 504}
                    error = ServiceError(
                        "provider_error",
                        "Model provider rejected the request.",
                        retryable=transient,
                    )
                    usage_known = False
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    error = ServiceError(
                        "provider_timeout"
                        if isinstance(exc, httpx.TimeoutException)
                        else "provider_error",
                        "Model provider unavailable.",
                        retryable=True,
                    )
                    usage_known = False
                except (
                    ValidationError,
                    ValueError,
                    KeyError,
                    IndexError,
                    TypeError,
                    json.JSONDecodeError,
                ):
                    if reply is None:
                        usage_known = False
                    error = ServiceError(
                        "extraction_failed", "Invalid structured model response.", retryable=True
                    )
                except ServiceError as exc:
                    if reply is None:
                        usage_known = False
                    error = exc
                if not error.retryable or attempt == self.settings.max_retries:
                    raise error
                time.sleep(min(0.2 * (2**attempt), 2))
        finally:
            metrics.provider_latency_ms += (time.perf_counter() - started) * 1000
            metrics.input_tokens = total_in if usage_known else None
            metrics.output_tokens = total_out if usage_known else None
            if self.name == "ollama":
                metrics.estimated_cost_usd = 0
            elif (
                usage_known
                and self.settings.input_price_per_million is not None
                and self.settings.output_price_per_million is not None
            ):
                metrics.estimated_cost_usd = (
                    total_in * self.settings.input_price_per_million
                    + total_out * self.settings.output_price_per_million
                ) / 1_000_000


def strict_schema(schema: dict[str, Any]):
    """OpenAI strict mode requires every property and forbids additional object fields."""
    schema = json.loads(json.dumps(schema))

    def walk(value):
        if isinstance(value, dict):
            value.pop("default", None)
            if value.get("type") == "object":
                value["additionalProperties"] = False
                value["required"] = list(value.get("properties", {}))
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(schema)
    return schema
