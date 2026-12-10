# Implementation status

The Python evidence service is implemented. Java remains the sole owner of authoritative claim state,
fraud assessment, consistency auditing, blind arbitration, final decisions and review workflow.

## Completed phases and evidence

| Phase | Delivered | Executed verification |
| --- | --- | --- |
| 1 — Foundation | Configuration, FastAPI/health, typed Evidence/AgentResult, deterministic IDs, official-schema validation | Initial foundation suite: 20 passed |
| 2 — Deterministic extraction | Both supplied form layouts, bilingual TXT parsing, digital PDF, Decimal/date/part normalization, provenance | Document/image suite: 18 passed, including generated digital PDF |
| 3 — AI extraction | OCR adapter, safe SVG/raster processing, hashes, independent vision, three provider adapters, retries and quotation guards | Mock HTTP transport tests; Gemini SDK serialization; native OCR on PNG/JPEG/scanned PDF |
| 4 — Contract RAG | Clause boundaries, exact wording/version preservation, persistent invalidating index, BM25, optional cosine/hybrid, reviewed clause predicates | Filtering, modified wording, conflicts, missing bindings, citations and exhaustive retrieval tested; real index build executed |
| 5 — Evaluation | Five-case test-only harness, field annotations, failure/cost/latency measurements, generated artifacts | Evaluator executed on four synthetic claims plus demo; no expected decision labels used |
| 6 — Delivery | Locked dependencies, Dockerfile, README, Java handoff, generated shared schemas/OpenAPI/examples | Ruff and format checks, shared-schema/example validation, actual Uvicorn startup and all endpoint smoke requests executed |

## Verification snapshot

Local-model regression verification (2026-12-10): **99 passed, no skips**, **93% app statement coverage**
(7.71 seconds). Final regression transcript: `.cache/tests-local-final.log`.
Ruff, formatting, shared schemas/examples, index build, evaluation
and live Uvicorn smoke checks passed. Native Tesseract ran successfully on generated PNG/JPEG scans
and an image-only PDF, extracting the repair amount and date. Optional Gemini SDK transport tests
also ran. Full transcript: `.cache/verification.log`.

Local-model support adds bounded Ollama context/output/threads, a one-model CPU profile,
local launchers and citation-checked contract QA CLI. The user installed Ollama and
`qwen3-vl:2b-instruct-q4_K_M` (~1.9 GB); live local tests have now been executed.
No paid calls were made. See `LOCAL_MODEL_TEST_REPORT.md` for actual results, fixes and limitations,
and `LOCAL_MODELS.md` for commands and hardware details.

Earlier deterministic server smoke results: `/health` OK; form success; document success; image partial because no
model is configured; contract partial because Java review conditions remain pending. These are intended
states, not fabricated complete AI results. The temporary server was shut down after verification.

Evaluation snapshot (deterministic mode, five visible development cases):

- 27 annotated extracted fields: 100% exact match; repair amounts, dates and document parts matched.
- 66 generated evidence records: 100% official-schema validity.
- All five clauses retained: 100% exhaustive retrieval recall.
- Annotated C-02/C-03 assessments: 100%; this does not measure final insurance decisions.
- Clause quotation/source-ID checks: 100%; semantic entailment/calibration is not measured.
- Extraction non-success rate: 40% (six image requests out of 15 extraction requests lack a model).
- API cost: USD 0; no paid provider calls. Hardware/energy cost is not estimated.
- Synthetic damage precision/recall and real-photo metrics: unavailable, not zero-performance claims.
- Measured per-agent latency: mean 25.71 ms, median 1.69 ms,
  P95 63.88 ms. Full predictions/times are in `evaluation/results/metrics.json`
  and `processing-times.csv`. Timing includes first-use image processing overhead and varies by run.

These small development fixtures were also used during implementation. The repeated estimate is not
four independent documents. No hidden holdout, trained detector, statistically calibrated confidence,
fraud metric or final-decision metric is claimed. Mock transport tests are separate from real-model
and real-photograph evaluation.

## Compatibility decisions

- Official EvidenceStore enum has no TXT/document category: document evidence uses `source_type=pdf`
  with actual `original_format`, as requested. The schema file is unchanged.
- Existing Java adapter expects `/analyze` with base64 and an area ratio. The new requested interface
  is `/extract/image` multipart with AgentResult. No fabricated area ratio/compatibility shim was added;
  Java must explicitly adopt the new handoff.
- The sample declaration omits incident type. Python preserves unknown rather than inferring a fact.
- Authoritative policies require a matching Java-provided policy/contract/product binding. Inline form
  policies are declarations only. New contract wording has unknown assessments until predicates are reviewed.
- C-04 does not consume a placeholder zero fraud score. C-01 consistency and C-05 acceptance remain Java work.

## Environment and manual blockers

- Python 3.12.3 tested; pinned runtime/dev/Gemini lock files included. `pip check` passed.
- Tesseract 5.3.4 and English/French/orientation language data are installed under `.cache/native`.
  A `.venv/bin/tesseract` wrapper supplies local libraries; activate the virtualenv before running.
  System installation was blocked by a sudo password requirement, so system packages were not changed.
  Native OCR tests passed. Reproduction: `python -m scripts.install_local_ocr`.
- Docker is unavailable: Dockerfile was reviewed but image build/run remains unverified.
- No cloud credentials or embedding weights were supplied. All three provider adapters were tested
  with mocked transports; Ollama additionally has live local model tests. Semantic ranking mathematics
  was tested with deterministic vectors, not real multilingual embeddings.
- VehiDE files are absent. Preparation utility was tested with synthetic VIA fixtures only; actual class
  key/layout must be inspected after download. It does not train a model or generate fraud labels.
- FastAPI TestClient stalls inside this environment's sandbox even for a minimal empty app. API tests and
  localhost server checks passed outside it with approval. This was an environment issue, not a service failure.
- Third-party Starlette/PyMuPDF deprecation warnings remain; no failing automated tests are known.

## Prioritized manual checklist

1. **Integrate Java:** adopt AgentResult endpoints, immutable attachment IDs, authoritative policy facts,
   merge/upsert semantics and pending clause conditions from `JAVA_HANDOFF.md`.
2. **OCR is enabled locally:** activate `.venv` and test additional real document layouts. Native tests pass.
3. **Run the installed local model:** keep the existing Ollama server running, then use
   `scripts.run_local api` and `scripts.ask_local`; see `LOCAL_MODELS.md`. Inspect partial results
   and review model limitations before accepting visual observations.
4. **Build/run Docker:** verify service startup, OCR, non-root cache permissions and volume mounts.
5. **Measure a holdout:** independently annotate unseen documents/photos and condition assessments;
   report real-model errors/false positives, costs, calibration limits and latency separately.
6. **Optional enhancements:** provision local multilingual embeddings; download licensed VehiDE, inspect
   its schema, supply related-image groups, prepare splits, then separately approve/execute GPU training.

The local-model follow-up changes only `ai-service/`. The original implementation also added shared
contracts. No Java source, organizer schema, dataset, original result or ground-truth file is modified.
Nothing was committed or pushed by this follow-up. Virtualenv,
indexes, logs, coverage and generated evaluation artifacts are ignored by Git.
