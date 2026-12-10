import hashlib
import json
import os
import re
import tempfile
from threading import RLock

from app.rag.embeddings import LocalEmbeddings
from app.rag.loader import Clause, load_contract
from app.schemas.errors import ServiceError


class ContractIndex:
    def __init__(self, settings):
        self.settings = settings
        self.lock = RLock()
        self.embeddings = LocalEmbeddings(settings.embedding_model)
        self.cache = {}
        self.errors = {}

    def identifiers(self):
        root = self.settings.contract_data_dir
        return sorted(
            {p.stem for p in root.glob("*") if p.suffix.lower() in {".md", ".txt", ".pdf"}}
        )

    def get(self, contract_id):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", contract_id):
            raise ServiceError("invalid_input", "Invalid contract identifier.", 422)
        with self.lock:
            paths = [
                p
                for p in self.settings.contract_data_dir.glob("*")
                if p.stem == contract_id and p.suffix.lower() in {".md", ".txt", ".pdf"}
            ]
            if len(paths) != 1:
                raise ServiceError("contract_not_found", "Contract is missing or ambiguous.", 404)
            path = paths[0]
            if path.stat().st_size > 5_000_000:
                raise ServiceError("invalid_input", "Contract exceeds size limit.", 413)
            fingerprint = hashlib.sha256(path.read_bytes()).hexdigest()
            model_key = self.settings.embedding_model if self.embeddings.model is not None else ""
            key = hashlib.sha256((fingerprint + model_key).encode()).hexdigest()
            if contract_id in self.cache and self.cache[contract_id][0] == key:
                return self.cache[contract_id][1:]
            disk = self.settings.contract_index_dir / f"{contract_id}.json"
            clauses, vectors = None, None
            try:
                cached = json.loads(disk.read_text())
                if cached["key"] == key:
                    clauses = [Clause(**item) for item in cached["clauses"]]
                    # Verify cached clauses against the source before reusing citations.
                    if clauses != load_contract(path):
                        clauses = None
                    else:
                        vectors = cached["vectors"]
            except (OSError, ValueError, KeyError, TypeError):
                pass
            try:
                if clauses is None:
                    clauses = load_contract(path)
                    encoded = self.embeddings.encode([c.title + "\n" + c.text for c in clauses])
                    vectors = encoded.tolist() if encoded is not None else None
                    try:
                        disk.parent.mkdir(parents=True, exist_ok=True)
                        with tempfile.NamedTemporaryFile("w", dir=disk.parent, delete=False) as out:
                            json.dump(
                                {
                                    "key": key,
                                    "clauses": [c.to_dict() for c in clauses],
                                    "vectors": vectors,
                                },
                                out,
                            )
                            temporary = out.name
                        os.replace(temporary, disk)
                    except OSError:
                        self.errors[contract_id] = "Index persistence unavailable; using memory."
                self.cache[contract_id] = (key, clauses, vectors)
                return clauses, vectors
            except (ValueError, RuntimeError) as exc:
                raise ServiceError("extraction_failed", "Contract cannot be indexed.") from exc

    def warm(self):
        for identifier in self.identifiers():
            try:
                self.get(identifier)
            except ServiceError as exc:
                self.errors[identifier] = exc.message

    def status(self):
        return {
            "contracts": self.identifiers(),
            "indexed_contracts": sorted(self.cache),
            "semantic_available": self.embeddings.model is not None,
            "warnings": list(self.errors.values())
            + ([self.embeddings.error] if self.embeddings.error else []),
        }
