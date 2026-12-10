from typing import Literal

from pydantic import Field

from app.schemas.evidence import Evidence, StrictModel


class AgentError(StrictModel):
    code: str
    message: str
    attachment_id: str | None = None
    retryable: bool = False


class RequestError(StrictModel):
    error: AgentError


class Metrics(StrictModel):
    processing_time_ms: float = Field(0, ge=0)
    model: str | None = None
    provider: str | None = None
    extraction_method: str | None = None
    provider_latency_ms: float = Field(0, ge=0)
    retries: int = Field(0, ge=0)
    input_tokens: int | None = Field(None, ge=0)
    output_tokens: int | None = Field(None, ge=0)
    estimated_cost_usd: float | None = Field(0, ge=0)


class AgentResult(StrictModel):
    claim_id: str
    agent: Literal["form_agent", "document_agent", "vision_agent", "contract_agent"]
    status: Literal["success", "partial", "failed"] = "success"
    evidences: list[Evidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    errors: list[AgentError] = Field(default_factory=list)
    metrics: Metrics = Field(default_factory=Metrics)

    def fail(self, code: str, message: str, attachment_id=None, retryable=False):
        self.errors.append(
            AgentError(code=code, message=message, attachment_id=attachment_id, retryable=retryable)
        )
        self.status = "partial" if self.evidences else "failed"
