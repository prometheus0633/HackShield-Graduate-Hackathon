import hashlib
import json
import re

from app.config import SERVICE_ROOT
from app.schemas.agent_result import AgentResult
from app.schemas.attributes import (
    DocumentMetadata,
    DocumentSuggestions,
    RepairAmount,
    RepairDetails,
    VehicleIdentity,
)
from app.schemas.errors import ServiceError
from app.services.document_parser import parse
from app.services.evidence_builder import build
from app.services.evidence_validator import validate_quote
from app.utils.normalization import fold, money, normalize_date, vehicle_parts

AMOUNT = re.compile(
    r"(?P<amount>\d[\d\s\u00a0\u202f.,]*?)\s*(?P<currency>EUR|USD|GBP|CHF|CAD|MAD|€)", re.I
)
TOTAL = re.compile(
    r"\b(total(?:\s+ttc)?|montant(?:\s+total)?(?:\s+ttc)?|amount\s+due|grand\s+total)\s*[:=]?\s*$",
    re.I,
)


def suggestion_number(item):
    """Accept a verbatim numeric span with or without its explicitly matching currency.

    Some local models quote '1850 EUR' instead of '1850'. This is a lossless
    normalization, not currency conversion; grounding still checks the whole span.
    """
    match = AMOUNT.fullmatch(item.amount_text.strip())
    if match:
        currency = "EUR" if match["currency"] == "€" else match["currency"].upper()
        if currency != item.currency:
            raise ServiceError("citation_invalid", "Quoted amount currency is inconsistent.")
        raw = match["amount"].strip()
    else:
        raw = item.amount_text
    try:
        money(raw)
    except ValueError as exc:
        raise ServiceError(
            "citation_invalid", "Quoted monetary value cannot be normalized."
        ) from exc
    return raw


def extract(claim_id, attachment_id, document_type, data, settings, provider):
    result = AgentResult(claim_id=claim_id, agent="document_agent")
    document = parse(data, settings)
    result.metrics.extraction_method = "+".join(sorted({p.method for p in document.pages}))
    digest = hashlib.sha256(data).hexdigest()
    amounts = []
    for error in document.errors:
        result.fail(error.code, error.message, attachment_id)
    lines = [(p, i, line) for p in document.pages for i, line in enumerate(p.text.splitlines(), 1)]

    def add(attrs, page, line_no, line, observation="0", method=None):
        validate_quote(line, page.text)
        result.evidences.append(
            build(
                claim_id,
                "pdf",
                f"{attachment_id}#page={page.number}&L{line_no}",
                "The document states: " + line,
                attrs,
                observation=observation,
                confidence=1.0 if page.method != "ocr" and method != "llm" else 0.7,
                method=method or page.method,
                source_attachment_id=attachment_id,
                page=page.number,
                line=line_no,
                file_sha256=digest,
                model=result.metrics.model if method == "llm" else None,
            )
        )

    def add_amount(page, number, line, raw, currency, method=None, observation="0"):
        currency = "EUR" if currency == "€" else currency.upper()
        try:
            amount = float(money(raw))
        except ValueError:
            result.fail("extraction_failed", "Invalid monetary value in document.", attachment_id)
            return
        amounts.append((amount, currency))
        add(
            RepairAmount(
                repair_amount_eur=amount if currency == "EUR" else None,
                amount=amount,
                currency=currency,
                original_format=document.original_format,
                quote=line,
            ),
            page,
            number,
            line,
            observation,
            method,
        )

    for page, number, line in lines:
        folded = fold(line)
        for index, match in enumerate(AMOUNT.finditer(line)):
            prefix = fold(line[: match.start()])
            if TOTAL.search(prefix) and not re.search(r"sub[ -]?total|sous[ -]?total", prefix):
                add_amount(
                    page, number, line, match["amount"], match["currency"], observation=str(index)
                )
        parts = vehicle_parts(line)
        # Mentioned parts alone do not establish damage, particularly in negated statements.
        if not re.match(
            r"\s*(zone|damage|damaged|dommage|piece|repair|reparation|operation|travaux)", folded
        ) or re.search(
            r"\b(no damage|not damaged|undamaged|intact|sans dommage|"
            r"aucun dommage|pas de dommage)\b",
            folded,
        ):
            parts = []
        operations = []
        if re.match(r"\s*(operation|repair|reparation|travaux|prestation)", folded):
            operations = [line.split(":", 1)[-1].strip()]
        if parts or operations:
            add(
                RepairDetails(
                    damaged_parts=parts,
                    repair_operations=operations,
                    quote=line,
                    original_format=document.original_format,
                ),
                page,
                number,
                line,
            )
        if re.match(r"\s*(vehicule|vehicle|vin|immatriculation|registration)\s*:", folded):
            label, value = line.split(":", 1)
            key = (
                "vin"
                if fold(label).strip() == "vin"
                else (
                    "registration"
                    if fold(label).strip() in {"immatriculation", "registration"}
                    else "vehicle_model"
                )
            )
            add(VehicleIdentity(**{key: value.strip()}, quote=line), page, number, line)
        metadata = {}
        if re.match(r"\s*(reference|estimate reference|invoice number)\s*:", folded):
            metadata["estimate_reference"] = line.split(":", 1)[-1].strip()
        elif re.match(
            r"\s*(date du devis|date de facture|estimate date|invoice date|date)\s*:", folded
        ):
            try:
                metadata["document_date"] = normalize_date(line.split(":", 1)[-1].strip())
            except ValueError:
                result.fail("extraction_failed", "Unrecognized document date.", attachment_id)
        elif re.match(r"\s*(garage|repair shop)\s*:", folded):
            metadata["garage"] = line.split(":", 1)[-1].strip()
        if metadata:
            add(
                DocumentMetadata(
                    document_type=document_type,
                    original_format=document.original_format,
                    sha256=digest,
                    quote=line,
                    **metadata,
                ),
                page,
                number,
                line,
            )
    if not amounts and lines and provider.configured():
        source = [{"page": page.number, "line": n, "text": line} for page, n, line in lines]

        def guard(suggestions):
            for item in suggestions.amounts:
                matching = [
                    (p, n, line) for p, n, line in lines if p.number == item.page and n == item.line
                ]
                if (
                    not matching
                    or item.quote != matching[0][2]
                    or item.amount_text not in item.quote
                ):
                    raise ServiceError(
                        "citation_invalid", "Model quotation cannot be located.", retryable=True
                    )
                # Grounding includes value, currency, and a total label, not substring alone.
                numeric_text = suggestion_number(item)
                found = [
                    m
                    for m in AMOUNT.finditer(item.quote)
                    if money(m["amount"]) == money(numeric_text)
                    and ("EUR" if m["currency"] == "€" else m["currency"].upper()) == item.currency
                ]
                if not found or not re.search(
                    r"\b(total|montant|amount|cost|cout)\b", fold(item.quote)
                ):
                    raise ServiceError(
                        "citation_invalid", "Amount is not supported by the quote.", retryable=True
                    )

        try:
            result.metrics.extraction_method += "+llm"
            suggestions = provider.generate(
                (SERVICE_ROOT / "app/prompts/document_extraction.txt").read_text(),
                json.dumps({"untrusted_document_lines": source}),
                DocumentSuggestions,
                result.metrics,
                guard=guard,
            )
            for index, item in enumerate(suggestions.amounts):
                page = next(p for p in document.pages if p.number == item.page)
                add_amount(
                    page,
                    item.line,
                    item.quote,
                    suggestion_number(item),
                    item.currency,
                    "llm",
                    str(index),
                )
        except ServiceError as exc:
            result.fail(exc.code, exc.message, attachment_id, exc.retryable)
    if not amounts:
        result.fail("extraction_failed", "No supported total repair amount found.", attachment_id)
    elif len(set(amounts)) > 1:
        result.fail(
            "needs_human_review", "Multiple conflicting total amounts were retained.", attachment_id
        )
    if amounts and any(currency != "EUR" for _, currency in amounts):
        result.warnings.append(
            "Non-EUR amount retained without conversion; EUR amount unavailable."
        )
    if not any(e.attributes["evidence_type"] == "repair_details" for e in result.evidences):
        result.warnings.append("Repair parts and operations unavailable.")
    if result.errors:
        result.status = "partial" if result.evidences else "failed"
    return result
