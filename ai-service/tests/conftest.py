import json

import pytest
from fastapi.testclient import TestClient

from app.config import REPO_ROOT, Settings
from app.main import create_app


@pytest.fixture
def settings(tmp_path):
    return Settings(
        _env_file=None,
        ai_provider="none",
        llm_model="",
        vision_model="",
        embedding_model="",
        contract_index_dir=tmp_path / "index",
    )


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def claim():
    return json.loads((REPO_ROOT / "data/synthetic-dataset/claims.json").read_text())[0]
