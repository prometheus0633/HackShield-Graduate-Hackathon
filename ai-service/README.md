# VeriClaim Python AI service

Stateless evidence extraction and clause assessment for the AXA HackShield prototype.
**Java owns the authoritative EvidenceStore, orchestration, fraud assessment, consistency audit,
blind arbitration, decisions and review workflow.** Python never returns a coverage decision,
fraud score, payout or authenticity verdict.

This addition preserves the organizer schema, synthetic data, existing Java implementation and
existing results. The repository's root README describes the earlier Java-only implementation;
this README describes the new, independent service. See [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md)
for measured verification and blockers, and [JAVA_HANDOFF.md](JAVA_HANDOFF.md) for integration.

## Quick start

The locked environment targets **Python 3.12 / Linux** (tested with 3.12.3).
From the repository root:

```bash
python3.12 -m venv ai-service/.venv
cd ai-service
. .venv/bin/activate
python -m pip install -r requirements-dev.lock
cp .env.example .env
uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Runtime-only installation: `python -m pip install -r requirements.lock`.
`requirements.txt` pins direct dependencies; lock files also pin transitive dependencies.
No API key or model download is necessary. Defaults are `AI_PROVIDER=none`, lexical full-clause
retrieval and deterministic form/document extraction. Swagger: <http://127.0.0.1:8000/docs>.
OpenAPI: <http://127.0.0.1:8000/openapi.json>.

System packages on Debian/Ubuntu:

```bash
sudo apt-get update
sudo apt-get install -y tesseract-ocr tesseract-ocr-eng tesseract-ocr-fra libcairo2 libgomp1 fonts-dejavu-core
```

Tesseract is optional for TXT/digital PDFs; missing OCR returns a structured error. Cairo is needed
for SVG rendering. Image libraries are included in the core environment. Heavy embedding/training
packages are optional. No YOLO training dependency is installed.

## Architecture and implementation

```text
app/main.py                  FastAPI, body limits, sanitized errors, request logging
app/api/                     health, extraction and contract endpoints
app/schemas/                 Evidence, AgentResult, requests, typed attributes
app/agents/                  deterministic form/document, independent vision, contract assessment
app/services/                bounded PDF/OCR/image parsers, evidence builder and validators
app/providers/               reusable OpenAI-compatible HTTPX, Gemini SDK, Ollama clients
app/rag/                     clause loader, cached index, BM25/cosine ranking, reviewed predicates
app/prompts/                 trusted instructions separated from untrusted document/image data
app/utils/                   date/money/part normalization and structured operation logging
scripts/                     indexing, smoke tests, evaluation, contract export, VehiDE preparation
evaluation/                  test-only orchestration, metrics and field-level annotations
  results/                   generated local artifacts, ignored by Git
tests/unit/, tests/integration/  deterministic, mocked-provider and optional native OCR checks
```

All extraction routes are synchronous FastAPI handlers executed in its worker thread pool. OCR,
PDF parsing, image processing and synchronous HTTP calls therefore do not block the async event
loop. Each response is request-local. Only provider clients, embedding models and contract indexes
are reused. Images/documents are never retained by application code; multipart temporary files
are managed by Starlette. There is no claim database or production claim orchestrator in Python.

Forms accept both organizer layouts: top-level amount/policy ID in `claims.json`, and nested
`incident.estimated_amount_eur` / `policy.policy_id` in the demo. Fields are extracted explicitly;
missing incident type stays `unknown`, with a warning. The declaration is preserved in incident
attributes. An embedded declaration policy is **not** an authoritative policy lookup.

Documents are identified from bytes, independently of filenames and declared MIME type. Supported:
UTF-8 TXT, digital or scanned PDF, PNG/JPEG scans. PDF pages preserve page/line references. OCR is
used per page with little digital text. French/English labels and monetary separators are supported;
`Decimal` is used before JSON number serialization. Unsupported currencies are never converted.
Non-EUR amounts retain `amount`/`currency` and a null `repair_amount_eur`.

Deterministic extraction runs first. A configured text model may propose amount quotations when no
total was found. Every proposed page, line, quotation, amount and currency is checked against source
text, including a repair-total/amount label. Unverifiable suggestions are rejected. There is no general
LLM extraction of arbitrary identities or dates: their deterministic patterns are deliberately conservative.

Image processing applies EXIF orientation, pixel limits, alpha compositing, bounded SVG rendering,
aspect-preserving resize, Laplacian quality checks, original-file SHA-256 and 64-bit perceptual hash.
Hashes describe files/visual similarity; they do not prove fraud or authenticity. Dimensions describe
the oriented raster (SVG dimensions before bounded rasterization); processed dimensions are separate.
The visual model gets the image only, never the claim narrative or expected labels. With no provider,
the endpoint returns metadata and `partial/provider_unavailable`, not a fabricated prediction.
`DamageDetector` in `vision_agent.py` is the optional future local detector interface; no YOLO model is
bundled or trained, and no bounding boxes are invented.

## Configuration and providers

For the prepared small-model CPU profile, workspace-local OCR, launchers and contract QA CLI,
see [LOCAL_MODELS.md](LOCAL_MODELS.md). Ollama and the quantized Qwen3-VL model are installed;
real local inference and native OCR have been exercised. See [LOCAL_MODEL_TEST_REPORT.md](LOCAL_MODEL_TEST_REPORT.md)
for measured results and remaining model limitations.

Settings are loaded from environment variables and `ai-service/.env`. See [.env.example](.env.example).
Paths default relative to the checkout, not the current directory. Important settings:

| Variable | Default / purpose |
| --- | --- |
| `AI_PROVIDER` | `none`, `openai`, `gemini`, `ollama` |
| `LLM_MODEL`, `VISION_MODEL` | Explicit deployed model IDs; blank disables that task |
| `LLM_BASE_URL`, `LLM_API_KEY` | OpenAI-compatible API base and secret |
| `GEMINI_API_KEY` | Gemini secret; SDK is optional |
| `OLLAMA_BASE_URL` | `http://localhost:11434` |
| `EMBEDDING_MODEL` | Provisioned **local directory**, never downloaded implicitly |
| `CONTRACT_DATA_DIR` | `../data/synthetic-dataset/contracts` |
| `CONTRACT_INDEX_DIR` | `.cache/contracts`; must be writable for persistence |
| `EVIDENCE_SCHEMA_PATH` | Official repository schema; mount it when packaging separately |
| `REQUEST_TIMEOUT_SECONDS` | 45 seconds per provider attempt / OCR page |
| `MAX_RETRIES` | 2 retries after first model attempt |
| `MAX_UPLOAD_SIZE_MB` | 20 MiB per file, plus 1 MiB multipart envelope budget |
| `MAX_IMAGE_PIXELS` | 25 million; dimension also capped at 30,000 |
| `MAX_IMAGE_DIMENSION` | 1600 for model input; aspect ratio retained |
| `MAX_PDF_PAGES` | 50; scanned pages may require substantial time |
| `MAX_TEXT_CHARS` | 100,000 extracted characters |
| `OCR_LANGUAGES` | `eng+fra` |
| `INPUT_PRICE_PER_MILLION`, `OUTPUT_PRICE_PER_MILLION` | Optional verified USD token rates |

OpenAI-compatible setup: set `AI_PROVIDER=openai`, `LLM_BASE_URL`, `LLM_API_KEY`, and the model IDs
available to your account. The endpoint must support Chat Completions, image inputs for vision,
and `response_format.json_schema`. No vendor fallback silently changes strict output requirements.

Gemini: `python -m pip install -r requirements-gemini.lock`, set `AI_PROVIDER=gemini`,
`GEMINI_API_KEY`, and explicit model IDs. The pinned `google-genai` SDK uses `generate_content`,
`response_json_schema`, image parts and a millisecond timeout. Provider retries are controlled by
this service. Ollama: run a separately provisioned local server/model, set `AI_PROVIDER=ollama`
and its installed model names. This service does not pull models.

The request formats follow the [OpenAI structured-output API](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=chat),
[Gemini structured-output API](https://ai.google.dev/gemini-api/docs/structured-output), and
[Ollama structured-output API](https://docs.ollama.com/capabilities/structured-outputs).
All three adapters have mocked transport tests, including the actual Gemini SDK. These tests are
not evidence that any deployed model was contacted. Live inference requires your credentials or
local server and an explicitly initiated request.

Token counts are reported only when the provider supplies them. Costs are null when unknown,
including failed attempts with unknown usage. Deterministic work and local Ollama calls report zero
**API cost**, excluding hardware/energy. Configured token rates must match the models actually used;
use one model/rate pair or separate service configurations when text/vision pricing differs.

## Contract retrieval and reasoning

```bash
python -m scripts.build_contract_index
```

Markdown/TXT contracts use `## Clause C-01 - Title` boundaries; digital PDF wording with equivalent
headings is supported. Chunks retain exact text, title, category, file/fragment source and SHA-256
version. Contract identifiers are filenames without extensions. Requests select a registered file,
never an arbitrary path. Changes invalidate the in-memory and persisted index. Atomic JSON writes
avoid pickle execution; read-only index directories degrade to memory caching with a health warning.

Default retrieval is `full_clause_lexical`: BM25 ranks **all** clauses. A local Sentence Transformers
model enables normalized embeddings, exact cosine similarity and reciprocal-rank fusion, reported as
`hybrid_exhaustive`. Every clause remains in the assessment set even for larger contracts, preventing
exclusion/mandatory-condition loss; this favors recall over large-corpus throughput.

Optional embeddings: install `python -m pip install '.[embeddings]'` only when you want the additional
ML dependencies, provision a model separately, then set `EMBEDDING_MODEL=/absolute/local/model`.
A small multilingual MiniLM model is suitable for a laptop; BGE-M3 can also be provisioned. Model
weights are never downloaded by this service. No semantic model was available for live validation;
ranking math is tested with deterministic vectors. Missing models fall back to full-clause retrieval.

Reviewed deterministic predicates are bound to the **exact supplied wording** and synthetic contract
ID. Modified/new wording returns `unknown`, rather than reusing an unrelated rule. New products need
reviewed predicates and explicit Java policy bindings. Java must send authoritative policy facts with
matching policy ID, contract ID and product; see the handoff. Missing/conflicting facts remain unknown.
C-01 awaits Java's cited consistency finding. C-04 always exposes the final fraud/consistency review
requirement. C-05 records the policy deductible but awaits acceptance and eligible amount from Java.
No semantic contract verdict is delegated to an LLM in this initial version.

## API examples

```bash
curl http://localhost:8000/health
curl -X POST http://localhost:8000/extract/form -H 'Content-Type: application/json' \
  --data-binary @../contracts/examples/form-request.json
curl -X POST http://localhost:8000/extract/document \
  -F claim_id=CLM-SYN-001 -F attachment_id=att-002 -F document_type=repair_estimate \
  -F file=@../data/sample-claim/repair-estimate.txt
curl -X POST http://localhost:8000/extract/image \
  -F claim_id=CLM-SYN-001 -F attachment_id=att-001 \
  -F file=@../data/sample-claim/damage-left-side.svg
curl -X POST http://localhost:8000/analyze/contract -H 'Content-Type: application/json' \
  --data-binary @../contracts/examples/contract-request.json
```

HTTP 200 contains an `AgentResult`, which may be `success`, `partial` or `failed`. Request rejection
uses HTTP 413/415/422/404 and `{"error": {...}}`. Full field dictionaries, retry semantics and examples
are in [JAVA_HANDOFF.md](JAVA_HANDOFF.md) and [../contracts/evidence-types.md](../contracts/evidence-types.md).

## Testing, smoke tests and evaluation

```bash
pytest -q --cov=app --cov-report=term-missing
ruff check app tests evaluation scripts
ruff format --check app tests evaluation scripts
python -m scripts.smoke_test --base-url http://127.0.0.1:8000
python -m scripts.evaluate_agents
python -m scripts.export_contracts
```

The recorded full run includes the optional Gemini SDK; install `requirements-gemini.lock` alongside
the dev lock to reproduce its SDK test (otherwise that test skips).

Tests isolate provider calls using HTTPX MockTransport. The native OCR test skips if Tesseract/language
packs are absent. Automated tests do not need keys. This development environment requires API tests
outside its sandbox because even a minimal TestClient hangs during its event-loop startup there.

Evaluation covers all four supplied claims and the demo, using an evaluation-only Java simulator.
Field annotations in `evaluation/fixtures/annotations.json` were transcribed from the source files;
they are never imported by production code. Expected insurance decisions/fraud labels are not inputs
or outputs of Python evaluation. No original ground-truth files are modified.

Generated files under `evaluation/results/`:

- `agent-predictions.json`: actual endpoint outputs, including partial failures.
- `metrics.json`: extraction, annotated clause assessment, citation/schema validity, latency and cost.
- `errors.json`: observed structured errors.
- `processing-times.csv`: measured per-agent times.
- `evaluation-summary.md`: protocol limitations and metrics.

`python -m scripts.evaluate_agents --real-model --output evaluation/results-real` explicitly enables
configured models **only on supplied synthetic files**. Keep generated outputs local. Default evaluation
uses no model; synthetic damage metrics stay unavailable until valid predictions exist. Real photograph
metrics remain unavailable without separately reviewed image labels. C-02/C-03 assessments are annotated;
C-01/C-04/C-05 depend on later Java steps and are not included in the assessment accuracy denominator.
Visible development cases do not constitute a hidden holdout. Correct/incorrect/false-positive examples
are reported only when observed; an empty list is not evidence of unmeasured model quality.

## Optional VehiDE preparation

Follow `data/vehide/README.md` to download/license the dataset manually. No files are present here.
Inspect actual JSON `region_attributes` before choosing the class key:

```bash
python -m scripts.prepare_vehide \
  --images ../data/vehide/image \
  --annotations ../data/vehide/0Train_via_annos.json ../data/vehide/0Val_via_annos.json \
  --label-key ACTUAL_CLASS_ATTRIBUTE --output .cache/vehide-prepared --seed 42 \
  --groups /path/to/filename-to-vehicle-group.json --yolo-segmentation
```

The utility accepts VIA polygons (plain records or `_via_img_metadata`), validates coordinates/classes,
keeps originals untouched, writes a manifest/class statistics, and optionally emits normalized YOLO
segmentation labels. It rejects unknown formats rather than guessing. Duplicate SHA-256, near-duplicate
pHash and supplied related-image groups share splits. Related-image metadata is essential where different
views of one vehicle are present. Grouping is quadratic and can take time on the full dataset. This is a
new reproducible split, not a claim to reproduce the author's benchmark split. Labels use collision-safe
names and the manifest maps them to original images; a training project must consume that mapping.
No training, actual-dataset conversion, GPU evaluation or fraud labeling has been performed.

## Docker

Run from the **repository root**:

```bash
docker build -f ai-service/Dockerfile -t vericlaim-ai .
docker run --rm -p 8000:8000 --env-file ai-service/.env \
  -v vericlaim-index:/srv/ai-service/.cache vericlaim-ai
# Optional Gemini SDK image:
docker build --build-arg INSTALL_GEMINI=true -f ai-service/Dockerfile -t vericlaim-ai-gemini .
```

The image runs as UID 10001, installs English/French OCR and includes only the official schema and
synthetic contract data. Mount alternative wording read-only and set `CONTRACT_DATA_DIR`; mount local
models read-only and set `EMBEDDING_MODEL`. Cache mounts need write access for UID 10001. No secrets,
datasets, model weights or Java Docker settings are copied/modified. Docker was unavailable during
local verification, so an image build is still a manual check.

## Provenance, confidence and security limits

Evidence IDs hash claim ID, source reference, type and stable observation ID. Repeated identical requests
reuse IDs; inference timestamps/latency change. Java should upsert by ID. Replacing attachment bytes
requires a new immutable attachment ID. Contract evidence includes its content version in identity.

Confidence 1 means reliable extraction of an explicit structured value or exact text pattern, not
verification of an accident. OCR/fallback extraction uses a documented **uncalibrated heuristic** of 0.7;
vision preserves `model_reported_confidence`, also uncalibrated. Deterministic clause confidence describes
execution of explicit predicates, including unknowns, not coverage probability. Machine attributes and
citations are authoritative outputs; prose is explanatory. No statistical calibration is claimed.

Uploads are untrusted. SVG allows only a small drawing/text subset with no scripts, href/resources,
CSS, DTD or XML entities. Body, pixel, dimension, page and text limits constrain resource use. Filename,
MIME and SVG labels are not used as damage truth. Prompts forbid instructions embedded in source data;
model outputs have no tool, shell, filesystem or network authority. Quotation grounding limits document
hallucinations but visual model interpretations still require evaluation and human review.

Use this service on a trusted private service network behind Java/reverse-proxy authentication, TLS,
request concurrency limits and ingress timeouts; it contains no public authentication layer. Provider
URLs are administrator configuration, never claim-controlled. Logs include claim/attachment identifiers,
status, timings and error codes, not raw forms, text, images, keys or provider bodies. Evidence itself
may contain personal information: Java must control persistence and access. Per-page OCR timeouts mean
large scanned PDFs need longer client deadlines or a smaller `MAX_PDF_PAGES`.
