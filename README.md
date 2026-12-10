# VeriClaim — HackShield E2 Data & AI Challenge

Explainable, traceable arbitration of automobile insurance claims.

A claim file goes in; a decision comes out with the evidence it rests on, the contract clauses it
applies, an explainable fraud score, and a step-by-step trace of how it got there. The pipeline runs
**fully offline with no API key**, so any reviewer can reproduce every number in our report.

> The original starter-kit README is preserved at [docs/STARTER-KIT-README.md](docs/STARTER-KIT-README.md).
> `BRIEF.md`, `ARCHITECTURE.md`, `EVALUATION.md`, `DATASETS.md` and `contracts/` are unmodified.

---

## 1. Quick start

### Everything at once (backend, portal, AI service, vision model)

```bash
./run-all.sh
```

One command on Linux, WSL or macOS. It creates the AI service's Python environment on the first
run, starts Ollama and the vision model if they are installed (otherwise it says so and carries on
without them), starts the AI service, then starts the backend already connected to it, and prints
the portal address and the reviewer token. Ctrl+C stops everything it started. Logs go to `logs/`.

| Option | Effect |
| --- | --- |
| `./run-all.sh --no-vision` | AI service without the vision model |
| `./run-all.sh --no-ai` | Backend alone, AI off: the configuration all reported figures come from |
| `AI_PORT=9090 BACKEND_PORT=8081 ./run-all.sh` | Other ports |
| `VERICLAIM_REVIEWER_TOKEN=... ./run-all.sh` | Your own reviewer token (default `demo-token-123`) |

Needs JDK 21 and Maven 3.9+, plus Python 3.12+ for the AI service. The vision model also needs
Ollama and `ollama pull qwen3-vl:2b-instruct-q4_K_M` (~1.9 GB, see `ai-service/LOCAL_MODELS.md`).

### Backend only

Requirements: **JDK 21** and **Maven 3.9+**. Nothing else — no database, no API key, no network.

```bash
cd backend && mvn test
```

That runs the whole suite, including the four supplied synthetic cases and the eight held-out
cases. Expect `Tests run: 72, Failures: 0`.

```bash
cd backend && mvn spring-boot:run
```

Open **`http://localhost:8080`**: the claims portal is served by the same jar (its built assets are
committed under `backend/src/main/resources/static/`, so Node is not needed to run it). The API is on
the same port; Swagger UI: `http://localhost:8080/swagger-ui.html`.

**Reviewer token.** Recording a reviewer's verdict, resetting the counters and writing artefacts
need the `X-Reviewer-Token` header (the portal's review form has a field for it). Put
`VERICLAIM_REVIEWER_TOKEN=...` in your local `.env` (never committed); if it is unset, a random token
is generated at startup and printed once in the log. Reading claims and running the pipeline stay
open.

**Persistence.** Processed claims and reviews are journaled under `backend/var/` (git-ignored) and
replayed at startup, so they survive a restart. `VERICLAIM_STORE_DIR=none` keeps them in memory only.

To produce the measured results and write the artefacts to `results/`:

```bash
curl -X POST "http://localhost:8080/api/evaluation/run?write_artefacts=true" \
     -H "X-Reviewer-Token: $VERICLAIM_REVIEWER_TOKEN"
```

Run it as a jar instead:

```bash
cd backend && mvn -DskipTests package && java -jar target/vericlaim-backend-1.0.0.jar
```

### The portal

| Page | What it shows |
| --- | --- |
| Overview | Runs the measured evaluation on load: accuracy, routing, fraud confusion matrix, expected vs actual per case |
| Claims | Every processed claim; buttons to run the four synthetic cases or the sample claim |
| Claim detail | Verdict, payout, fraud gauge, confidence, and the arbiter's explanation with every cited id clickable. Tabs: evidence store, fraud signals (how each one moved the score), contract clauses, consistency audit, pipeline trace, attachments (rendered inert), customer letter, raw JSON |
| New claim | A form plus one-click what-if scenarios (inflated amount, missing estimate, mechanical breakdown, incident before policy start, liability-only policy, no attachments) |
| Review queue | Claims the system would not decide alone; record a human verdict next to the machine's and see the agreement rate |
| System | Live metrics, per-agent failure rates, integrity guards, fraud rule book, clauses, configuration |

To work on the portal with hot reload (needs Node 18+), keep the backend running and:

```bash
cd frontend && npm install && npm run dev
```

The dev server is on `http://localhost:5173` and proxies `/api` to `:8080`. `npm run build` type-checks and
writes the production bundle into `backend/src/main/resources/static/`; rebuild the jar afterwards.

---

## 2. What it does

| Requirement from the brief | Where it lives |
| --- | --- |
| Receive and validate a claim file | `intake/ClaimIntakeValidator` |
| Analyse at least two modalities | `agents/FormAgent`, `DocumentAgent`, `ImageAgent`, `PolicyAgent` |
| Extract and structure evidence | `evidence/EvidenceStoreAssembler` + `contracts/evidence-store.schema.json` |
| Identify applicable policy clauses | `contract/ClauseRepository`, `contract/ContractReasoner` |
| Explainable fraud-risk score | `fraud/FraudRules`, `fraud/FraudAggregator` |
| Covered / not covered / human review | `arbiter/BlindArbiter` |
| Handle missing, contradictory, invalid data | `orchestration/ClaimOrchestrator`, `consistency/ConsistencyAuditor` |
| Demonstration, tests, measurable results | `evaluation/EvaluationService`, `src/test/java`, `results/` |

### Architecture

```text
Claim file
    |
 [1] intake validation ................ invalid_input
    |
 [2] classification + policy lookup
    |
 [3] specialist agents, in parallel (virtual threads)
    |     form-agent   document-agent (PDFBox)   image-agent   policy-agent
    |                                  |
    |                      AiDamageAnalyzer port  <-- the vision model plugs in here
    v
 [4] EvidenceStore ---- JSON-Schema validated ... extraction_failed / low_quality
    |                   (rebuilt once on violation)
 [5] consistency audit  -> consistent | ambiguous | inconsistent
 [6] fraud aggregation  -> score + signals (noisy-OR)
 [7] contract reasoning -> applicable clauses + citations
    |
 [8] BLIND ARBITER  (reads the EvidenceStore and nothing else)
    |                   |
    |            citation guard ....... citation_invalid -> withdraw the verdict
    v
 Decision: covered | not_covered | undetermined
 Route:    automatic | human_review | fraud_review ... needs_human_review
    |
 [9] outbound letter (deterministic template; optional LLM rewrite only)
```

**The coordinator is code.** `ARCHITECTURE.md` requires that no language model decide which control
steps run, so the sequence above is a fixed method, retries are a counted loop, and a model is
reachable from exactly two places: the image agent's analyzer port and the letter rewrite.

### The blind arbiter is blind by construction

`BlindArbiter.decide(EvidenceStore, List<ClauseFinding>)` takes no path, no file handle and no
reference to the submission — there is nothing for it to read. `BlindArbiterIsolationTest` performs
the test `ARCHITECTURE.md` prescribes: it processes a claim from a throwaway copy of the data,
**deletes every attachment**, then recomputes the decision from the retained EvidenceStore and
asserts the verdict, amount, confidence and citations are identical.

### Every citation resolves, or the verdict is withdrawn

`evidence/CitationValidator` checks that each citation names either an `evidence_id` present in the
EvidenceStore or a clause id present in the contract. If any does not, the decision is regenerated;
if it still does not, the verdict is **withdrawn** and the file is routed to a human with
`citation_invalid`. A decision is never shipped citing something that does not exist.

---

## 3. Measured results

All figures below are produced by `POST /api/evaluation/run` and committed to
[`results/evaluation-report.json`](results/evaluation-report.json). Full write-up:
[REPORT.md](REPORT.md).

| Case | Expected | Produced | Route | Fraud risk | Score |
| --- | --- | --- | --- | --- | --- |
| CLM-SYN-001 | covered | **covered** | automatic | low | 0.120 |
| CLM-SYN-002 | undetermined | **undetermined** | human_review | unknown | 0.120 |
| CLM-SYN-003 | undetermined | **undetermined** | fraud_review | high | 0.856 |
| CLM-SYN-004 | not_covered | **not_covered** | automatic | low | 0.120 |

| Metric | Value |
| --- | --- |
| Decision accuracy | 100% (4/4) |
| Routing accuracy | 100% (4/4) |
| Fraud-risk band accuracy | 100% (4/4) |
| Required clause citations present | 100% |
| Citations resolving to real evidence | 100% |
| Decisions without a valid citation | **0** |
| Human-review rate | 50% (2/4) |
| Fraud precision / recall / F1 | 1.00 / 1.00 / 1.00 |
| Mean latency per claim | 31 ms on a cold JVM: 99 ms for the first claim, 4–14 ms after |
| Estimated cost per claim | €0.0004 (fully local) |

With four cases these fraud figures are illustrative, not statistically meaningful — stated plainly
in the report rather than presented as model performance.

### Held-out cases: the generalisation measure

The four supplied cases are the set the rules were developed on, so their 100% says the rules work
as written, not that they generalise. Eight further synthetic claims in
[`data/holdout-dataset/`](data/holdout-dataset) were written from the contract wording afterwards,
and their expected results were **committed before the pipeline was first run on them**
(commit history shows the order).

| Held-out run | Fully correct | Decision | Route | Fraud risk | Payout amount | Fraud F1 |
| --- | --- | --- | --- | --- | --- | --- |
| **First, blind** ([`results/holdout-first-run.json`](results/holdout-first-run.json)) | **6/8 (75%)** | 87.5% | 100% | 71.4% | 100% | 1.00 |
| After fixing the two bugs it found (no longer blind) | 8/8 | 100% | 100% | 100% | 100% | 1.00 |

The blind run found two real bugs: a theft claim (a guarantee the contract wording does not govern)
was declared *covered* under the collision clause, and an incident before the policy start fed the
fraud score as a "contradiction". Both are fixed and guarded by tests. **The 75% is the honest
generalisation figure**; the 8/8 only shows the fixes hold. Routing — the decision that matters most
for safety — was right on all eight from the first run, with no false fraud alarm.

### Do the decisions hinge on the hand-set fraud weights?

The weights are expert-set, not learned (there is no labelled data to learn them from). The
evaluation therefore re-runs all 12 cases with each weight ×0.75 and ×1.25 and each risk threshold
±0.05, one at a time: **0 of 18 perturbations change any decision, route or risk band.** The report
also lists each case's distance to the nearest threshold; the closest is CLM-HOLD-006 at 0.700,
0.05 above the 0.65 fraud-review threshold, so a larger re-weighting could flip it.

---

## 4. API

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/claims` | Submit a claim file and run the pipeline |
| `GET` | `/api/claims` | List processed claims |
| `GET` | `/api/claims/{id}` | Full record: intake, evidence, decision, trace |
| `GET` | `/api/claims/{id}/decision` | The decision only |
| `GET` | `/api/claims/{id}/evidence-store` | The EvidenceStore (the arbiter's only input) |
| `GET` | `/api/claims/{id}/trace` | Step-by-step trace with timings |
| `GET` | `/api/claims/{id}/attachments/{n}` | Attachment `n` of a claim, served inert (sandbox CSP, `nosniff`); only files inside the claim folder |
| `POST` | `/api/claims/synthetic/{id}/run` | Run one supplied synthetic case |
| `POST` | `/api/claims/synthetic/run-all` | Run all four |
| `POST` | `/api/claims/sample/run` | Run the `data/sample-claim` demo (3 images + estimate) |
| `GET` | `/api/review/queue` | Human-review queue, highest fraud score first |
| `POST` | `/api/review/{id}` | Record a reviewer's verdict **(reviewer token)** |
| `GET` | `/api/review/agreement` | Machine/reviewer agreement rate |
| `GET` | `/api/metrics` | Latency, routing, per-agent failures, citations, cost |
| `POST` | `/api/metrics/reset` | Reset the live counters **(reviewer token)** |
| `GET` | `/api/fraud/rules` | The fraud rule book with its weights |
| `GET` | `/api/contract/clauses` | Clauses parsed from the policy wording |
| `GET` | `/api/system` | Active agents, analyzer, schema and contract in use |
| `POST` | `/api/evaluation/run` | Run the measured evaluation, both datasets and the sensitivity sweep (writes `results/` unless `write_artefacts=false`; writing needs the reviewer token) |
| `GET` | `/api/catalog/policies` | The synthetic policies (for the portal's form) |
| `GET` | `/api/catalog/cases` | The four synthetic cases with their expected results |
| `GET` | `/api/catalog/attachments` | Sample attachments a what-if claim may reference |

JSON is `snake_case` throughout, matching `RESULTS_EXPECTATIONS.md`.

---

## 5. Plugging in the vision model

`ai/AiDamageAnalyzer` is the single seam between this pipeline and the vision work. The default
implementation, `SvgGeometryDamageAnalyzer`, does real geometric analysis of the supplied vector
illustrations: it parses the SVG, reconstructs each path as a polygon, identifies the vehicle body as
the largest non-background polygon, identifies damage overlays by red-dominant fill, and reports the
damaged area as a fraction of the body area. Severity bands come from that ratio.
`SvgGeometryDamageAnalyzerTest` asserts this numerically and proves it is not reading file names: a
damaged illustration renamed `totally-intact-vehicle.svg` still reports damage.

To serve a real model (VehiDE), set one property:

```bash
export VERICLAIM_DAMAGE_ANALYZER_URL=http://localhost:8000/analyze
```

The service receives

```json
{ "file_name": "...", "content_type": "image/jpeg", "image_base64": "..." }
```

and must answer

```json
{ "zone": "portiere avant gauche",
  "severity": "moderate",
  "damage_area_ratio": 0.12,
  "confidence": 0.88,
  "model": "vehide-maskrcnn/0.3" }
```

`severity` is one of `none | minor | moderate | severe`. Nothing downstream changes: the
EvidenceStore contract is identical either way, so the arbiter cannot tell which analyzer ran.

**Degradation is tested.** With the service configured but unreachable, the router falls back to the
geometry analyzer and the claim is decided identically; with no analyzer able to read a file, the
image yields `low_quality` and the claim is routed to a human rather than assuming no damage.

An optional LLM (`VERICLAIM_LLM_URL`, OpenAI-compatible) may only rewrite the already-decided
letter. It never sees the decision rules, never chooses a route and never produces a citation.

### The Python AI service (`ai-service/`)

A separate, stateless FastAPI service written by the AI side of the team. It extracts evidence only;
it never scores fraud or decides cover, which stays in the Java pipeline. Full documentation:
[`ai-service/README.md`](ai-service/README.md), integration contract:
[`ai-service/JAVA_HANDOFF.md`](ai-service/JAVA_HANDOFF.md), status:
[`ai-service/IMPLEMENTATION_STATUS.md`](ai-service/IMPLEMENTATION_STATUS.md).

| Endpoint | Does | Needs a model? |
| --- | --- | --- |
| `POST /extract/form` | Declaration form to evidence | No |
| `POST /extract/document` | Estimate / invoice (TXT, PDF; OCR for scans via Tesseract) to evidence | No (OCR for scans) |
| `POST /extract/image` | Damage description by a vision-language model (Ollama `qwen3-vl:2b`, Gemini or OpenAI-compatible) | **Yes** |
| `POST /analyze/contract` | Clause retrieval (BM25) and citation-checked clause assessments | No |

```bash
cd ai-service && python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.lock
python -m pytest -q                 # 94 passed, 5 skipped without Tesseract (99 with it)
uvicorn app.main:app --port 8000    # GET /health lists what is available
```

**Wired into the Java pipeline, off by default.** One variable turns on all four endpoints:

```bash
export VERICLAIM_AI_SERVICE_URL=http://localhost:8000      # VERICLAIM_VISION_SERVICE_URL also works
# optional, default 330000: the service's guidance for its local CPU profile (300 s model timeout)
export VERICLAIM_AI_SERVICE_TIMEOUT_MS=330000
```

| Endpoint | How the backend uses it |
| --- | --- |
| `/extract/image` | **Primary image analyzer.** Its observation becomes the image evidence (mapping below). |
| `/extract/form` | **Second opinion.** Incident date, type and declared amount compared with the form agent's. |
| `/extract/document` | **Second opinion.** Repair amount and estimate date compared with the document agent's. |
| `/analyze/contract` | **Second opinion.** Receives the service's own evidence plus an authoritative `policy_facts` record built from VeriClaim's policy repository, exactly as `JAVA_HANDOFF.md` specifies; its C-01/C-02/C-03 assessments are compared with VeriClaim's, each in the clause's own terms. |

The second opinion is a step of its own in each claim's trace (`ai-service-crosscheck`, visible in
the portal's *Pipeline trace* tab): points of agreement, disagreements spelled out, conditions the
service leaves to Java (C-04, C-05 and C-01's damage consistency, by its design), and any endpoint
that was unavailable. **It never changes a decision**: the handoff states that the service does not
decide cover or fraud, and a second extractor's disagreement is a reason for a person to look, not
a vote. The backend's own form and document agents stay the authority. No server file path is ever
sent: the form goes without its attachment list, files go as uploads.

**Measured on the 12 cases against the real service (no model installed):** every one of the 548
requests answered HTTP 200; 79 points of agreement and 2 disagreements. Both disagreements are the
same genuine difference of interpretation, on CLM-SYN-004 and CLM-HOLD-003, which have a repair
estimate but no photograph: the service counts an estimate as "reasonable evidence of the damage"
under C-03, VeriClaim requires an image of the damage. Decisions and scores are unchanged
(4/4 and 8/8).

`ai/VisionServiceDamageAnalyzer` sends the file as multipart and reads the AgentResult. The
`vehicle_damage` evidence is mapped onto what the pipeline already uses:

| Service field | Pipeline |
| --- | --- |
| `damage_detected = false` | severity `none` |
| `damage_detected = true` | severity = the most severe known `damaged_parts[].severity`; zone = the part names and `damage_side` |
| `damage_detected = null`, `image_quality = poor`, or every part severity `unknown` | not an answer: the next analyzer is tried, else the image goes to human review |
| no `vehicle_damage` evidence (e.g. `provider_unavailable`) | same: next analyzer, else human review |
| `model_reported_confidence` | recorded as the evidence confidence; the model's own, uncalibrated figure |

The service measures no damaged area, so `damage_area_ratio` is left out of the evidence rather
than written as 0. Order of analyzers: AI service, then the older `VERICLAIM_DAMAGE_ANALYZER_URL`
adapter if set, then the geometry analyzer (vector illustrations only). Answers from all four
endpoints are cached by a hash of what was sent, so the evaluation and its 18-run sensitivity sweep
call the model once per distinct image (measured: 4 calls instead of 674). Answers reporting no
model, a timeout, a provider error, truncated output or a retryable error are not cached.

**Status, stated plainly.**

- **Tested live against the real service, without a model.** CLM-SYN-001: the backend calls
  `/extract/image`, gets `provider_unavailable`, logs it, falls back to geometry, and the claim is
  decided as before (covered, €1 550, automatic). The four synthetic cases and the eight held-out
  cases score as in `results/`.
- **Tested with a stand-in that answers like the service with a model** (one fixed "moderate, left
  door" observation): the upload is accepted, the observation reaches the EvidenceStore
  (`analyzer: vision-service:<model>`), and the decision uses it. Because the stand-in calls every
  image "moderate", the two held-out cases that hinge on a *light* scratch against a large estimate
  (HOLD-006, HOLD-008) lose their severity-mismatch signal. This shows the model's answer genuinely
  drives the fraud check, so the real model's accuracy must be measured on the held-out images
  before it is switched on.
- **The vision model was run on the AI developer's machine, not here.** Ollama with
  `qwen3-vl:2b-instruct-q4_K_M` on CPU (`ai-service/LOCAL_MODEL_TEST_REPORT.md`): on six image
  attempts it answered three times and abstained three times (50% coverage), all three answers on the
  same left-side illustration, 8.5 to 68.5 s per image. Abstentions are handled as "no answer", so
  they fall back as above. Its accuracy on the held-out images has not been measured, so every figure
  in this README comes from the geometry analyzer.
- It is a prompted general vision-language model, not a trained damage detector; VehiDE is not
  downloaded and no model was trained.
- The `Dockerfile` has not been built or run yet.

---

## 6. Configuration

Every tunable lives in `backend/src/main/resources/application.yml` under `vericlaim`, so the report
can state the exact configuration a measurement was taken under.

| Property | Default | Meaning |
| --- | --- | --- |
| `vericlaim.fraud.base-rate` | `0.12` | Portfolio prior; a clean file never scores exactly zero |
| `vericlaim.fraud.medium-threshold` | `0.35` | Medium-risk band |
| `vericlaim.fraud.high-threshold` | `0.65` | At or above this, route to fraud review |
| `vericlaim.fraud.amount-mismatch-tolerance` | `0.20` | Declared-vs-documented gap that counts |
| `vericlaim.decision.min-automatic-confidence` | `0.70` | Below this, a human decides anyway |
| `vericlaim.decision.agent-retries` | `1` | Retries per failing agent |
| `vericlaim.decision.max-regenerations` | `1` | Attempts at a schema-valid, fully cited decision |
| `vericlaim.ai.damage-analyzer-url` | *(blank)* | Vision service; blank keeps everything local |
| `vericlaim.ai.llm-url` | *(blank)* | Optional letter rewriting |
| `vericlaim.fraud.weights.<RULE_ID>` | see yml | Weight of each fraud rule (expert-set, not learned) |
| `vericlaim.fraud.unwitnessed-markers` | see yml | Whole-word markers of an unwitnessed incident |
| `vericlaim.fraud.minor-ceiling-eur` / `moderate-ceiling-eur` | `1500` / `4000` | Amount a minor / moderate visible damage explains |
| `vericlaim.store.dir` (`VERICLAIM_STORE_DIR`) | `var` | Claim and review journal; `none` = memory only |
| `vericlaim.security.reviewer-token` (`VERICLAIM_REVIEWER_TOKEN`) | *(blank → random, logged)* | Token for reviewer actions; keep it in `.env` |

No secret is committed. `LLM_API_KEY` is read from the environment and never logged.

---

## 7. Repository layout

```text
README.md                     This file
REPORT.md                     Report content with the measured results
backend/                      Spring Boot 3.4 / Java 21 backend
  src/main/java/com/hackshield/vericlaim/
    domain/                   Records and the EvidenceStore contract
    intake/                   Claim validation -> invalid_input
    agents/                   Form, document, image and policy specialists
    ai/                       AiDamageAnalyzer port + SVG geometry + HTTP adapters
    facts/                    Flat projection of the EvidenceStore
    evidence/                 Assembly, JSON-Schema validation, citation guard
    contract/                 Clause parsing and hybrid clause retrieval
    consistency/              Contradiction vs ambiguity audit
    fraud/                    Explainable rule book and noisy-OR aggregation
    arbiter/                  The blind arbiter
    orchestration/            Deterministic coordinator
    letter/                   Outbound letter
    metrics/, evaluation/     Measurement and the experimental protocol
    api/                      REST controllers
  src/main/resources/static/  Built portal (generated by frontend/, committed so the jar is self-contained)
  src/test/java/              72 tests
frontend/                     React 18 + TypeScript + Vite claims portal (source)
ai-service/                   Python FastAPI evidence-extraction service (all four endpoints wired, off by default)
data/, contracts/             Starter-kit data and contracts (unmodified)
data/holdout-dataset/         Eight held-out synthetic claims, expectations committed before the first run
results/                      Generated: decisions, evidence stores, letters, report
docs/STARTER-KIT-README.md    The original starter-kit README
```

---

## 8. Known limitations

- Curves in SVG paths are approximated by their endpoints when computing areas, which is accurate
  enough for the supplied illustrations but is an approximation.
- The geometry analyzer handles vector illustrations only; raster photographs require the vision
  service, and the pipeline degrades to human review without it rather than guessing.
- The AI service's image endpoint is wired but no vision model is installed, so no figure here
  measures a model; its observations must be scored on the held-out images before it is enabled.
- The plausibility ceilings mapping severity to a euro amount (€1 500 minor / €4 000 moderate) are
  coarse assumptions on this synthetic book, not an actuarial model.
- Clause retrieval is lexical (IDF-weighted overlap), not semantic; applicability is decided by
  explicit predicates per clause, so a newly added clause is retrieved and ranked but is not treated
  as decisive until a predicate is written for it.
- Twelve synthetic cases (4 supplied + 8 held-out) cannot support meaningful fraud-performance
  statistics, and the held-out set is no longer blind since the two bugs it found were fixed.
- The fraud weights are expert-set, not learned. The sensitivity sweep shows the outcomes do not
  hinge on them within ±25%, which is not the same as showing they are right.
- Unwitnessed-incident detection is keyword-based (whole words, configurable): a reworded
  description evades it. It is the lightest-weighted signal for that reason.
- Persistence is a journal replayed at startup, not a database: fine for one instance, not for
  several writing at once.
- The reviewer token is one shared secret, not user accounts: it stops anonymous writes but does not
  say which reviewer acted (the review records the name the reviewer types).
- While the evaluation's sensitivity sweep runs (under a second), live metrics are paused; a claim
  submitted in that moment is processed but not counted.
