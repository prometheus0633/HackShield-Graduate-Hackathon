from typing import Annotated

from fastapi import APIRouter, Depends

from app.dependencies import Services, services
from app.services.ocr import available

router = APIRouter()


@router.get("/health", tags=["health"])
def health(resources: Annotated[Services, Depends(services)]):
    index = resources.index.status()
    return {
        "status": "ok",
        "service": "vericlaim-ai",
        "version": "0.1.0",
        "capabilities": {
            "form": True,
            "document": True,
            "ocr": available(resources.settings.ocr_languages),
            "vision": resources.provider.configured(vision=True),
            "contract_retrieval": bool(index["indexed_contracts"]),
        },
        "provider_configured": resources.provider.configured()
        or resources.provider.configured(vision=True),
        "provider_readiness": "configured_not_probed"
        if resources.provider.configured() or resources.provider.configured(vision=True)
        else "unavailable",
        "contract_index": index,
    }
