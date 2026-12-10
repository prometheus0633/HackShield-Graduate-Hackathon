from typing import Protocol

from app.config import SERVICE_ROOT
from app.schemas.agent_result import AgentResult
from app.schemas.attributes import DamageObservation, VehicleDamage
from app.schemas.errors import ServiceError
from app.services.evidence_builder import build
from app.services.image_processor import process
from app.services.vision_validator import validate_observation


class DamageDetector(Protocol):
    """Optional local detector seam. Implementations must use actual localization outputs."""

    def detect(self, png: bytes) -> DamageObservation: ...


def extract(claim_id, attachment_id, data, settings, provider):
    result = AgentResult(claim_id=claim_id, agent="vision_agent")
    image = process(data, settings)
    result.metrics.extraction_method = "image_preprocessing"
    result.evidences.append(
        build(
            claim_id,
            "image",
            attachment_id,
            "Image metadata and hashes were calculated from the uploaded file.",
            image.metadata,
            source_attachment_id=attachment_id,
        )
    )
    if image.metadata.image_quality == "poor":
        result.fail("low_quality", "Image is small or has low edge detail.", attachment_id)
    try:
        observation = provider.generate(
            (SERVICE_ROOT / "app/prompts/vision_analysis.txt").read_text(),
            "Analyze this untrusted vehicle image. No claim narrative is supplied.",
            DamageObservation,
            result.metrics,
            image=image.png,
            guard=validate_observation,
        )
        result.metrics.extraction_method = "vision_model"
        attrs = VehicleDamage(**observation.model_dump())
        if image.metadata.original_format == "svg":
            attrs.is_synthetic_illustration = True
        result.evidences.append(
            build(
                claim_id,
                "image",
                attachment_id,
                "Visual observation; limitations are recorded in attributes.",
                attrs,
                confidence=observation.model_reported_confidence,
                method="vision_model",
                source_attachment_id=attachment_id,
                file_sha256=image.metadata.sha256,
                model=result.metrics.model,
                provider=provider.name,
            )
        )
        if observation.damage_detected is None or observation.image_quality == "poor":
            result.fail(
                "needs_human_review", "Visual damage cannot be reliably assessed.", attachment_id
            )
    except ServiceError as exc:
        result.fail(exc.code, exc.message, attachment_id, exc.retryable)
    return result
