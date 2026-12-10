# Live local-model test report — 2026-12-10

The service was tested against the user's running Ollama server. These are actual local calls,
separate from mocked automated tests. No cloud requests, additional model downloads or training were
performed. Only Python service files changed; Java, official schemas, datasets and labels are unchanged.

## Environment

- Python 3.12.3, Ubuntu 24.04/WSL2, CPU inference; no GPU used.
- Ollama reports `0.40.21`; model `qwen3-vl:2b-instruct-q4_K_M`, 1,930,568,531 bytes on disk.
- Model digest: `afc393e3572c07db0bc84aa460d928a16c75f3fbb9ca9e0dccc4fbd2dafb573e`.
- Profile: context 4096, output budget 768, four threads, temperature 0, no retries,
  request timeout 300 seconds, resized images at most 768 pixels on the longest edge.
- English/French Tesseract is available through the virtualenv wrapper.
- During testing, available RAM fell below 1 GiB and approximately 1.5 GiB of swap was used.
  Timings are observations on a shared machine, not controlled benchmarks.

## Executed verification

| Check | Actual result |
| --- | --- |
| Full pytest suite | **99 passed**, no skips, 6 dependency warnings; 7.71 seconds |
| Application coverage | **93%** |
| Ruff / formatting | Passed |
| Shared JSON schemas and examples | Four schemas and applicable examples validated |
| Dependency integrity | `pip check`: no broken requirements |
| Contract index | Supplied contract indexed; lexical/full-clause retrieval, no embedding weights |
| Real HTTP smoke | Health OK; form/document/image success; contract partial as expected |
| Swagger / OpenAPI | Both HTTP 200 |
| Native OCR | Generated PNG, JPEG and scanned PDF tests passed, including amount and date |
| Live contract QA | Three of three development checks passed |
| Live document fallback | English and French checks passed, with grounded 1850 EUR extraction |

Contract `partial` is intentional: final consistency, fraud and acceptance conditions belong to Java.
The temporary HTTP server was used only for verification. Keep the user's existing Ollama server running.

QA checks covered the deductible rule (C-05), a French question about mechanical-failure exclusion
(C-02), and a numeric deductible that the supplied contract does not specify. The model correctly
reported insufficient information for the last question. Exact clause quotations were validated.
The French question was understood but the answer was in English. Final QA calls took 3.38–4.60 seconds;
the two document fallback calls took 3.11 and 3.73 seconds.

## Bugs reproduced and fixes

1. **Currency-bearing model amounts failed normalization.** The real model returned
   `amount_text="1850 EUR"`. The old code sent this directly to the numeric parser and surfaced a
   generic invalid-response error. The document agent now accepts an exact numeric source span with
   an optional matching currency suffix. Value, currency, page/line and full quotation checks remain
   mandatory; there is no currency conversion or guessed value. A clearer prompt specifies numeric
   text and a separate currency. Both real English/French calls now succeed; regression tests reject
   mismatched currencies and malformed numbers. Metrics now identify fallback as `text+llm`.
2. **Explicit visual contradiction was accepted.** A real response asserted damage while its
   limitations stated “the damage is not visible in the image.” A conservative English/French guard
   now rejects such global contradictions as `needs_human_review`, keeping metadata but withholding
   the damage record. Part-specific occlusion does not invalidate other visible observations.
   This is a narrow lexical check, not a general proof of semantic consistency. The vision prompt also
   asks for concise, internally consistent observations.
3. **Truncation was indistinguishable from malformed JSON.** Ollama `done_reason=length` now produces
   `model_output_truncated`, retains token usage, and avoids retrying the same exhausted output budget.
   Truncated output is rejected even if a partial response happens to parse. The final six-image run
   had no truncated responses; the baseline had three invalid responses that reached 768 tokens.
4. **QA reported zero total duration.** The CLI now measures retrieval plus inference and labels
   its extraction method `contract_qa`.
5. **Evaluation omitted unanswered images.** Reports now include labeled attempts, abstentions,
   prediction coverage, true negatives and recall including positive abstentions. Boolean-only
   precision/recall are explicitly scoped. Six attempts represent only three unique image sources.
   The evaluation CLI now accepts `--env-file .env.local` explicitly.
6. **Smoke timeout was shorter than the local provider timeout.** The smoke client now defaults to
   330 seconds and accepts `--timeout`; the Java handoff documents this local CPU budget.

## Five-case real-model evaluation

Four supplied synthetic claims plus the demo were run through extraction and contract analysis.
The harness simulates authoritative Java policy facts only for testing; it is not a second production
orchestrator. Annotation files were read only by evaluation/testing code.

- 27 annotated form/document fields: 100% exact match on these development fixtures.
- 72 generated evidence records: 100% official-schema validity.
- All five clauses retrieved; quoted clause text and evidence references valid in every assessment.
- Annotated C-02/C-03 assessments: 100%; final coverage/fraud decisions are not evaluated.
- Six image attempts: **three positive predictions and three abstentions**, no negative predictions.
  All three positives came from the same left-side illustration repeated in different claims.
  The front illustration was assessed twice and the rear once; all three were indeterminate.
- Answered damage-presence predictions matched the annotations, but **prediction coverage is 50%**.
  Zero observed false positives does not establish specificity: no negative case received a Boolean
  prediction. Parts, damage subtype and severity were not independently annotated/scored.
- Image latency: 8.54–68.49 seconds; mean 35.09, median 32.32 seconds.
- Across all 20 agent calls: mean 10.53 seconds, median 1.90 ms, P95 58.16 seconds.
  The very low median reflects deterministic form/document/contract work.
- Extraction non-success rate: 20% (three partial image results among 15 extraction calls).
- API cost: USD 0. Hardware/energy costs are not measured.

These are small, visible development cases. Real vehicle photograph accuracy, calibrated confidence,
general semantic correctness, trained detector performance and production throughput remain unmeasured.
The local model is usable for a supervised prototype, not established as a reliable damage classifier.

## Reproduction and artifacts

From `ai-service/`, with the installed Ollama server running:

```bash
source .venv/bin/activate
pytest -q --cov=app --cov-report=term-missing
ruff check app scripts tests evaluation
python -m scripts.test_local_provider
python -m scripts.evaluate_agents --real-model --env-file .env.local --output evaluation/results-local
python -m scripts.run_local api
```

In another activated terminal: `python -m scripts.smoke_test`.
Run model commands sequentially on this host. Native OCR requires the activated virtualenv PATH.

Raw artifacts are deliberately ignored by Git:

- `evaluation/results-local/`: predictions, metrics, errors, timings, summary and live-provider checks.
- `evaluation/results-local-baseline/`: original image run before the fixes.
- `.cache/live-provider-checks-before-fix.json`: the two reproduced document failures.
- `.cache/tests-local-final.log`: full final test/coverage output.
- `.cache/smoke-local-final.json` and `.cache/http-local-final.log`: live HTTP results.

Next manual work: integrate the Java client using `JAVA_HANDOFF.md`, retain review handling for partial
results, evaluate independently annotated real photographs, and build/run Docker when available.
Cloud providers, real embeddings and VehiDE training remain optional and unverified with real data.
