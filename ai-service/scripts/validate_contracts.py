import json

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from app.config import REPO_ROOT


def main():
    root = REPO_ROOT / "contracts"
    schemas = {p.name: json.loads(p.read_text()) for p in root.glob("*.schema.json")}
    registry = Registry()
    for name, schema in schemas.items():
        Draft202012Validator.check_schema(schema)
        registry = registry.with_resource(name, Resource.from_contents(schema))
        registry = registry.with_resource("./" + name, Resource.from_contents(schema))
    for path in (root / "examples").glob("*.json"):
        if path.name.endswith("-response.json") and not path.name.startswith("invalid"):
            schema = schemas["agent-result.schema.json"]
        elif path.name == "form-request.json":
            schema = schemas["form-request.schema.json"]
        elif path.name == "contract-request.json":
            schema = schemas["contract-request.schema.json"]
        else:
            continue
        Draft202012Validator(schema, registry=registry).validate(json.loads(path.read_text()))
    print(f"Validated {len(schemas)} shared schemas and generated request/response examples.")


if __name__ == "__main__":
    main()
