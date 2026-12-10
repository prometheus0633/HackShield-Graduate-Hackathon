import json

from app.config import Settings
from app.rag.indexer import ContractIndex


def main():
    index = ContractIndex(Settings())
    index.warm()
    print(json.dumps(index.status(), indent=2))
    if not index.cache:
        raise SystemExit("No contracts indexed")


if __name__ == "__main__":
    main()
