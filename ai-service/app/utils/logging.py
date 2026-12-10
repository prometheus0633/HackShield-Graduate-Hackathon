import json
import logging
import time

from app.schemas.agent_result import AgentResult
from app.schemas.errors import ServiceError

logger = logging.getLogger("vericlaim")


def execute(claim_id, agent, resources, operation, attachment_id=None):
    started = time.perf_counter()
    try:
        result = operation()
    except ServiceError as exc:
        if exc.status_code:
            raise
        result = AgentResult(claim_id=claim_id, agent=agent)
        result.fail(exc.code, exc.message, attachment_id, exc.retryable)
    resources.validator.evidences(result.evidences)
    result.metrics.processing_time_ms = round((time.perf_counter() - started) * 1000, 3)
    logger.info(
        json.dumps(
            {
                "event": "agent_result",
                "claim_id": claim_id,
                "attachment_id": attachment_id,
                "agent": agent,
                "status": result.status,
                "metrics": result.metrics.model_dump(),
                "validation_errors": [e.code for e in result.errors],
            }
        )
    )
    return result
