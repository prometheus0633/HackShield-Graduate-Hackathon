from fastapi import Request

from app.providers.base import Provider
from app.providers.gemini_provider import GeminiProvider
from app.providers.ollama_provider import OllamaProvider
from app.providers.openai_compatible import OpenAICompatible
from app.rag.indexer import ContractIndex
from app.services.evidence_validator import EvidenceValidator


class Services:
    def __init__(self, settings, provider=None):
        self.settings = settings
        provider_type = {
            "openai": OpenAICompatible,
            "ollama": OllamaProvider,
            "gemini": GeminiProvider,
            "none": Provider,
        }[settings.ai_provider]
        self.provider = provider or provider_type(settings)
        self.validator = EvidenceValidator(settings.evidence_schema_path)
        self.index = ContractIndex(settings)
        self.index.warm()


def services(request: Request):
    return request.app.state.services
