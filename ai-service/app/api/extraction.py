from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile

from app.agents import document_agent, form_agent, vision_agent
from app.dependencies import Services, services
from app.schemas.agent_result import AgentResult
from app.schemas.errors import ServiceError
from app.schemas.requests import FormRequest, Identifier
from app.utils.logging import execute

router = APIRouter(prefix="/extract", tags=["extraction"])
Resources = Annotated[Services, Depends(services)]


def upload(file, settings):
    data = file.file.read(settings.max_upload_size_mb * 1024 * 1024 + 1)
    if not data:
        raise ServiceError("invalid_input", "Uploaded file is empty.", 422)
    if len(data) > settings.max_upload_size_mb * 1024 * 1024:
        raise ServiceError("invalid_input", "Uploaded file exceeds size limit.", 413)
    return data


@router.post("/form", response_model=AgentResult)
def extract_form(request: FormRequest, resources: Resources):
    try:
        return execute(
            request.claim_id, "form_agent", resources, lambda: form_agent.extract(request)
        )
    except ValueError as exc:
        raise ServiceError("invalid_input", "Invalid form field value.", 422) from exc


@router.post("/document", response_model=AgentResult)
def extract_document(
    resources: Resources,
    claim_id: Annotated[Identifier, Form()],
    attachment_id: Annotated[Identifier, Form()],
    document_type: Annotated[str, Form(min_length=1, max_length=80)],
    file: Annotated[UploadFile, File()],
):
    data = upload(file, resources.settings)
    return execute(
        claim_id,
        "document_agent",
        resources,
        lambda: document_agent.extract(
            claim_id, attachment_id, document_type, data, resources.settings, resources.provider
        ),
        attachment_id,
    )


@router.post("/image", response_model=AgentResult)
def extract_image(
    resources: Resources,
    claim_id: Annotated[Identifier, Form()],
    attachment_id: Annotated[Identifier, Form()],
    file: Annotated[UploadFile, File()],
):
    data = upload(file, resources.settings)
    return execute(
        claim_id,
        "vision_agent",
        resources,
        lambda: vision_agent.extract(
            claim_id, attachment_id, data, resources.settings, resources.provider
        ),
        attachment_id,
    )
