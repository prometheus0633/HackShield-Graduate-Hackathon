from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

SERVICE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = SERVICE_ROOT.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=SERVICE_ROOT / ".env", extra="ignore")
    ai_provider: Literal["none", "openai", "gemini", "ollama"] = "none"
    llm_model: str = ""
    vision_model: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: SecretStr = SecretStr("")
    gemini_api_key: SecretStr = SecretStr("")
    ollama_base_url: str = "http://localhost:11434"
    ollama_num_ctx: int = Field(4096, ge=1024, le=32768)
    ollama_num_predict: int = Field(768, ge=64, le=4096)
    ollama_num_thread: int = Field(4, ge=1, le=64)
    ollama_temperature: float = Field(0, ge=0, le=2, allow_inf_nan=False)
    # Small vision models at temperature 0 can loop on busy photos, repeating one JSON item until
    # num_predict truncates the answer; a mild penalty lets them finish.
    ollama_repeat_penalty: float = Field(1.15, ge=1, le=2, allow_inf_nan=False)
    ollama_keep_alive: str = Field("5m", pattern=r"^(?:0|[0-9]+[smh])$")
    embedding_model: str = ""
    contract_data_dir: Path = REPO_ROOT / "data/synthetic-dataset/contracts"
    contract_index_dir: Path = SERVICE_ROOT / ".cache/contracts"
    evidence_schema_path: Path = REPO_ROOT / "contracts/evidence-store.schema.json"
    request_timeout_seconds: float = Field(45, gt=0, le=300)
    max_retries: int = Field(2, ge=0, le=5)
    max_upload_size_mb: int = Field(20, ge=1, le=100)
    max_image_pixels: int = Field(25_000_000, ge=1, le=100_000_000)
    max_image_dimension: int = Field(1600, ge=64, le=4096)
    max_pdf_pages: int = Field(50, ge=1, le=200)
    max_text_chars: int = Field(100_000, ge=100, le=1_000_000)
    ocr_languages: str = "eng+fra"
    log_level: str = "INFO"
    input_price_per_million: float | None = Field(None, ge=0, allow_inf_nan=False)
    output_price_per_million: float | None = Field(None, ge=0, allow_inf_nan=False)
