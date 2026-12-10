import hashlib
import re
from dataclasses import asdict, dataclass

import pymupdf


@dataclass(frozen=True)
class Clause:
    clause_id: str
    contract_id: str
    title: str
    category: str
    text: str
    source_ref: str
    contract_version: str

    def to_dict(self):
        return asdict(self)


def load_contract(path):
    raw = path.read_bytes()
    version = hashlib.sha256(raw).hexdigest()
    if path.suffix.lower() == ".pdf":
        with pymupdf.open(stream=raw, filetype="pdf") as doc:
            if doc.needs_pass or len(doc) > 200:
                raise ValueError("Contract PDF is protected or exceeds page limit")
            text = "\n".join(p.get_text() for p in doc)
    else:
        text = raw.decode("utf-8-sig")
    headings = list(re.finditer(r"(?m)^(?:#{1,6}\s*)?(?:Clause\s+)?(C-\d+)\s*[-–:]\s*(.+)$", text))
    if not headings:
        raise ValueError("No explicit clause boundaries found")
    clauses = []
    seen = set()
    for i, match in enumerate(headings):
        clause_id, title = match.groups()
        if clause_id in seen:
            raise ValueError("Duplicate clause identifier")
        seen.add(clause_id)
        body = text[
            match.end() : headings[i + 1].start() if i + 1 < len(headings) else len(text)
        ].strip()
        if not body:
            raise ValueError("Empty clause")
        lower = title.lower()
        category = (
            "exclusion"
            if any(x in lower for x in ("exclusion", "mechanical"))
            else "deductible"
            if "deductible" in lower
            else "fraud_review"
            if "fraud" in lower
            else "required_documents"
            if "evidence" in lower
            else "coverage"
            if "collision" in lower
            else "other"
        )
        clauses.append(
            Clause(clause_id, path.stem, title, category, body, f"{path.name}#{clause_id}", version)
        )
    return clauses
