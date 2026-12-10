# Java handoff

Python is a stateless evidence service. **Spring Boot alone owns and persists the authoritative
EvidenceStore and initiates every request.** Python does not store claims, compare claims for fraud,
score fraud, audit consistency, arbitrate or decide coverage. Hashes and observations are inputs for
Java's downstream logic.

## Integration discrepancy

The existing `AiDamageAnalyzer` HTTP adapter and root README describe `POST /analyze` with base64 JSON
and a `zone/severity/damage_area_ratio` response. That is a different, existing interface. This addition
implements the requested multipart `/extract/image` and common AgentResult interface. No Java code or
old contract was changed, and there is no misleading `/analyze` compatibility endpoint fabricating area
ratios. Update your Java client explicitly to the new contract. Existing Java extraction/reasoning classes
can be routed to these endpoints when you are ready; do not run duplicate agents into the same store.

## HTTP contract

| Method | Path | Content type | Required fields | Result |
| --- | --- | --- | --- | --- |
| GET | `/health` | none | none | Status, version, capabilities, index and provider configuration |
| POST | `/extract/form` | `application/json` | `claim_id`, `form` object containing `incident` object | `form_agent` AgentResult |
| POST | `/extract/document` | `multipart/form-data` | `claim_id`, `attachment_id`, `document_type`, binary `file` | `document_agent` AgentResult |
| POST | `/extract/image` | `multipart/form-data` | `claim_id`, `attachment_id`, binary `file` | `vision_agent` AgentResult |
| POST | `/analyze/contract` | `application/json` | `claim_id`, `contract_id`, `evidence_store` | `contract_agent` AgentResult |

Identifiers are 1–128 ASCII letters, digits, dot, underscore or hyphen. Attachment IDs should be immutable
and unique within a claim. Requests may run concurrently. No request accepts an attachment URL or server
filesystem path. Files are limited by detected content, not their client MIME declaration.

Form optional fields: top-level or nested `policy.policy_id`; top-level or
`incident.estimated_amount_eur`; `vehicle.model`, `vehicle.vin`, `vehicle.registration`; arbitrary
additional declaration data is preserved. `incident.date`, `incident.type`, `incident.description` are
extracted when supplied. Missing date/description/amount yields partial extraction. Missing type stays
unknown, with a warning. Malformed supplied fields yield 422. If the form contains `claim_id`, it must
match the outer one. Dates accept ISO and unambiguous French day/month formats.

`document_type` is a 1–80 character client description (e.g. `repair_estimate`, `invoice`); it does not
prove the type or authenticity of the file. There are no optional multipart metadata fields.

Contract `evidence_store` must validate against the **unchanged** official schema, have matching claim
ID and unique evidence IDs. Attributes consumed by Python receive additional type validation. The
`domain`, `fraud`, and `consistency` sections are required even while those Java checks are pending.
Python does not treat `fraud.score=0` or `consistency.status` placeholders as verified findings.

HTTP response behavior:

| HTTP | Meaning | Java action |
| --- | --- | --- |
| 200 + `success` | Agent completed its supported extraction | Merge validated evidence |
| 200 + `partial` | Useful evidence plus unavailable/unknown work | Merge evidence, retain warnings/errors |
| 200 + `failed` | No useful evidence from a valid extraction request | Record failure; never infer fraud |
| 413 | Request/file/pixel/page/text limit | Reduce input within limits |
| 415 | Unsupported detected content | Supply a supported format |
| 422 | Missing/invalid request, unreadable file, unsafe SVG or invalid store | Correct request |
| 404 | Unknown or ambiguous contract ID | Correct product-to-contract binding |

Request errors have `{"error":{"code":"invalid_input","message":"...","attachment_id":null,
"retryable":false}}`. Successful HTTP requests always use the AgentResult envelope with `claim_id`,
`agent`, `status`, `evidences`, `warnings`, `errors`, `metrics`. Empty arrays remain arrays. Unknown token
counts, model IDs and costs are null. `processing_time_ms` uses milliseconds. Additional metrics record
provider, extraction method, retries and provider latency.

Error codes: organizer `invalid_input`, `low_quality`, `extraction_failed`, `citation_invalid`,
`needs_human_review`; additional `provider_unavailable`, `provider_timeout`, `provider_error`,
`ocr_unavailable`, `contract_not_found`, `model_output_truncated`. `retryable=true` means a transient provider/invalid-output
failure exhausted Python retries; credentials, unsupported content and missing data are not retried.

Python attempts a configured model up to `1 + MAX_RETRIES` (default 3), with bounded exponential
backoff; no retries for 401/403. Java should avoid multiplicative retries. One client retry may be
reasonable for a network failure; stable evidence IDs make merging idempotent, but provider calls can
still be billed twice. Suggested connect timeout: 5 seconds. Read timeout: 180 seconds for image/text
model calls; for scanned PDFs budget `MAX_PDF_PAGES * REQUEST_TIMEOUT_SECONDS + 180` seconds or
configure a much smaller page limit for an interactive workflow. Parsing is synchronous inside worker
threads; cancelling an HTTP call does not reliably stop a running native OCR/library operation.
For the local CPU profile (`REQUEST_TIMEOUT_SECONDS=300`, `MAX_RETRIES=0`), use at least a
330-second read timeout for single model requests. Avoid concurrent model calls on memory-limited hosts.
`model_output_truncated` means Ollama reached its output token limit; repeating the same request/configuration
is not automatically retried. Inspect the prompt/output budget before retrying. Explicit contradictions
between visual predictions and global limitations return `needs_human_review`: metadata is retained,
but the contradictory damage observation is withheld. This check is deliberately narrow and does not
prove the semantic correctness of all accepted model responses.

## Authoritative policy and consistency evidence

Before contract analysis, Java looks up the policy and emits a `source_type=contract` evidence record
with these attributes (ordinary declarations are never elevated to authoritative facts):

```json
{
  "evidence_type": "policy_facts",
  "authoritative": true,
  "policy_id": "POL-SYN-AUTO-001",
  "contract_id": "auto-policy-synthetic",
  "product": "auto-premium",
  "effective_from": "2026-01-01",
  "effective_to": "2026-12-31",
  "coverage": ["collision_damage", "theft", "glass"],
  "deductible_eur": 300
}
```

Use a real Java policy record source reference and an `ev-...` ID. Synthetic contract bindings permit
`auto-premium`, `auto-standard`, `auto-basic` only. Policy ID must match the form reference, and contract
ID must match the request. Unknown/mismatched bindings produce unknown conditions. Contradictory facts
are retained and block confident predicates; Python does not resolve their truth or score their risk.

C-01's consistency condition remains unknown on the initial parallel run. On an optional later request,
Java may add evidence with `evidence_type=consistency_assessment`, `authoritative=true`, a boolean
`damage_consistent` and `supporting_evidence_ids` referencing the facts it audited. This is Java's
assessment, not an instruction to Python to perform an audit. C-04 always exposes a requirement for final
Java fraud/consistency review. C-05's deductible never implies acceptance or an eligible payout.

## Evidence merging and formats

See [../contracts/evidence-types.md](../contracts/evidence-types.md) for attributes. Source types exactly
follow the official enum: `form`, `image`, `pdf`, `audio`, `contract`. TXT and image scans processed by the
document agent use **`pdf` as the compatibility category**, with actual `original_format` in attributes.
Audio extraction is not implemented. Evidence IDs are `ev-` plus a stable 128-bit hex digest. Store the
entire attributes object; do not flatten away quotations, contract versions, conditions or provenance.

Java should upsert repeated IDs, not append duplicates. Source refs are logical references, not public
URLs: `claim.json#/incident`, `att-002#page=1&L5`, `att-001`, or
`auto-policy-synthetic.md#C-01`. Resolve attachment IDs against Java's own attachment registry. Page and
line numbers are 1-based; lines refer to extracted/OCR text. Input hashes let Java detect replacement.

Schema/example files in `contracts/` are additive:

- `evidence-store.schema.json`: organizer-owned, unchanged.
- `agent-result.schema.json`, `form-request.schema.json`, `contract-request.schema.json`.
- `ai-service-openapi.json`: generated from the running FastAPI application schema.
- `examples/form-request.json`, `form-response.json`, `document-response.json`, `image-response.json`.
- `examples/contract-request.json`, `contract-response.json`, `invalid-input-response.json`.

Examples are executed outputs with provider disabled. The image example is deliberately partial;
contract examples expose pending conditions. Generate fresh examples with `python -m scripts.export_contracts`.
The existing Java arbiter tests and decision metrics remain a separate backend responsibility.

```mermaid
sequenceDiagram
    participant J as Spring Boot
    participant P as Python FastAPI
    participant M as Optional model provider
    participant E as Java EvidenceStore
    J->>J: Validate claim and look up authoritative policy
    par Independent form extraction
        J->>P: POST /extract/form
        P-->>J: AgentResult with declared facts
    and Document extraction
        J->>P: POST /extract/document
        P->>P: Parse text/PDF, optional OCR, validate quotations
        opt Grounded text fallback
            P->>M: Untrusted source data + structured schema
            M-->>P: Candidate observations
        end
        P-->>J: AgentResult with document evidence
    and Independent image extraction
        J->>P: POST /extract/image
        P->>P: Safe decode, quality, hashes
        opt Vision configured
            P->>M: Image only + structured schema
            M-->>P: Visual observations
        end
        P-->>J: AgentResult or partial metadata
    end
    J->>E: Validate and merge evidence + policy facts
    par Contract conditions
        J->>P: POST /analyze/contract with EvidenceStore snapshot
        P->>P: Retrieve all clauses, predicates, validate citations
        P-->>J: Clause assessments with pending conditions
    and Fraud assessment
        J->>J: Score and explain potential fraud indicators
    end
    J->>E: Merge results
    J->>J: Consistency audit, blind arbitration, final decision/review
```
