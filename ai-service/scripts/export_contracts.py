"""Generate only the additive Python/Java handoff files; never rewrite the official schema."""

import json

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from app.config import REPO_ROOT, Settings
from app.main import create_app
from app.schemas.agent_result import AgentResult
from app.schemas.requests import ContractRequest, FormRequest
from evaluation.harness import cases, run_case


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def export(root):
    for name, model in [
        ("agent-result", AgentResult),
        ("form-request", FormRequest),
        ("contract-request", ContractRequest),
    ]:
        schema = model.model_json_schema()
        schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        if name == "contract-request":
            schema["properties"]["evidence_store"] = {"$ref": "./evidence-store.schema.json"}
        Draft202012Validator.check_schema(schema)
        write_json(root / f"{name}.schema.json", schema)
    settings = Settings(
        _env_file=None, ai_provider="none", llm_model="", vision_model="", embedding_model=""
    )
    with TestClient(create_app(settings)) as client:
        spec = client.get("/openapi.json").json()
        write_json(root / "ai-service-openapi.json", spec)
        claim, source = next(cases())
        run = run_case(client, claim, source)
        write_json(
            root / "examples/form-request.json", {"claim_id": claim["claim_id"], "form": claim}
        )
        for entry in run["agents"]:
            name = entry["result"]["agent"].removesuffix("_agent")
            name = "image" if name == "vision" else name
            write_json(root / f"examples/{name}-response.json", entry["result"])
        write_json(root / "examples/contract-request.json", run["contract_request"])
        failure = client.post("/extract/form", json={"claim_id": "invalid", "form": {}})
        write_json(root / "examples/invalid-input-response.json", failure.json())
    print(f"Exported validated additive contracts to {root}")


if __name__ == "__main__":
    export(REPO_ROOT / "contracts")
