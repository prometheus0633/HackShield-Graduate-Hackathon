# VeriClaim — HackShield E2 Graduate Hackathon, Data & AI Challenge

> Report content for the PDF submission. Every figure here comes from
> `results/evaluation-report.json`, regenerated with `POST /api/evaluation/run`.
> **Member names and email addresses are deliberately not committed to this repository.**
> They are filled in only in the PDF report sent to `axahackshield.hackthon@axa.com`, so that no
> personal data is published on GitHub (see the challenge notes on committed data).

## 1. Team

| Field | Value |
| --- | --- |
| Team name (as registered) | **2 agents** |
| Member 1 | *(filled in the submitted PDF — backend / frontend)* |
| Member 2 | *(filled in the submitted PDF — AI / vision)* |
| Repository | https://github.com/prometheus0633/HackShield-Graduate-Hackathon |
| Branch | `BRANCH_2-agents`, the official `BRANCH_<Squad Name>` form (`BRANCH_SQUAD_2_agents` holds the same commits) |
| Commit evaluated | `86075d4` (the code the figures in `results/` were generated on). Re-run on the final code on 2026-12-10: every decision, route, score, amount and citation identical; only the timings differ |

## 2. Project description

VeriClaim turns an automobile insurance claim file into a decision a human can audit. It validates
the incoming file, analyses four kinds of information in parallel (declaration form, repair
paperwork, damage images, policy record), writes structured conclusions into a schema-validated
EvidenceStore, retrieves the applicable contract clauses, computes an explainable fraud-risk score,
and then arbitrates: covered, not covered, or routed to a human.

Two properties drove the design.

**Everything is attributable.** Each conclusion carries the identifier of the evidence it came from,
and a decision that cites something non-existent is rejected rather than shipped. The citation guard
is enforced on every claim in production code, not only in tests.

**Everything is reproducible.** The pipeline runs fully offline with no API key, so any evaluator can
regenerate every number in this report with `mvn test`. A language model is optional and confined to
rewriting an already-decided letter; it cannot influence a decision, a route or a citation.

## 3. Architecture and workflow

```text
Claim file
  [1] intake validation ............................. invalid_input
  [2] classification + policy lookup
  [3] four specialist agents, in parallel (virtual threads)
        form-agent | document-agent (PDFBox) | image-agent | policy-agent
                                 |
                      AiDamageAnalyzer port (vision model plugs in here)
  [4] EvidenceStore, JSON-Schema validated .......... extraction_failed / low_quality
  [5] consistency audit  -> consistent | ambiguous | inconsistent
  [6] fraud aggregation  -> score + explainable signals
  [7] contract reasoning -> applicable clauses + citations
  [8] BLIND ARBITER (EvidenceStore only) + citation guard ... citation_invalid
  [9] outbound letter (deterministic template)
Decision: covered | not_covered | undetermined
Route:    automatic | human_review | fraud_review ......... needs_human_review
```

The coordinator is ordinary Java. `ARCHITECTURE.md` requires that no language model decide which
control steps run, so the sequence is a fixed method, retries are a counted loop, and every outcome
including failure is written to a trace.

**The order of arbitration is itself a design decision**, fixed in `BlindArbiter`:

1. structural blockers (no contract, no date, no event type) leave the file undetermined;
2. a decisive exclusion refuses the claim — a claim outside cover needs no fraud work;
3. missing required evidence sends the file to ordinary human review under clause C-03;
4. a high fraud risk or a material contradiction sends it to fraud review under clause C-04;
5. only then is a covered claim paid, with the deductible applied under clause C-05.

### The blind-arbiter boundary

`BlindArbiter.decide(EvidenceStore, List<ClauseFinding>)` accepts no path, no file handle and no
reference to the submission, so there is nothing for it to read. Downstream of the agents, every
component works from `ClaimFacts` — a flat projection of the EvidenceStore in which each value
carries the `evidence_id` it came from.

`BlindArbiterIsolationTest` performs the test `ARCHITECTURE.md` prescribes: it processes a claim from
a throwaway copy of the data, **deletes every attachment**, then recomputes the decision from the
retained EvidenceStore and asserts the verdict, amount, confidence and citations are unchanged. A
second test asserts the serialised store contains no resolvable filesystem location and still
produces the same decision after a JSON round trip.

## 4. Datasets and sources

| Dataset | Use | Source | Licence |
| --- | --- | --- | --- |
| `data/synthetic-dataset/` (4 claims, 4 policies, 5 clauses) | Primary evaluation set | Starter kit | Synthetic, provided |
| `data/sample-claim/` (3 SVG images + repair estimate) | Demonstration, multi-image path | Starter kit | Synthetic, provided |
| `data/holdout-dataset/` (8 claims, 3 policies, 3 SVG images, 4 estimates) | **Held-out evaluation set**, expected results committed before the first run | Written by the team from the contract wording | Synthetic, ours |
| `data/real-test/` (4 claims, 4 repair estimates, 4 photographs) | **Real-photo test of the vision model**; two claims deliberately inflated | Claims and estimates written by the team; photos from Wikimedia Commons, downloaded by `fetch-photos.sh`, not committed | Ours; photos CC BY 2.0 / 3.0 / 4.0 and CC BY-SA 4.0 (credits in `data/real-test/README.md`) |
| VehiDE | **Not used** in the submitted results | `data/vehide/README.md` | Apache 2.0 |

We did not train on VehiDE. With two days we judged a complete, measured, fully traceable chain
worth more than a partially integrated detector: the grading grid awards 20 points for the quality
of the multimodal approach but 40 for completeness, measurement rigour and traceability combined.
The vision seam is built, documented and tested with a fallback path, so a VehiDE model can be
served behind `AiDamageAnalyzer` without changing anything downstream. No personal data and no
unauthorised dataset is committed.

## 5. Models, algorithms and technologies

| Concern | Choice | Why |
| --- | --- | --- |
| Backend | Java 21, Spring Boot 3.4 | Required stack; virtual threads give parallel agents without callbacks |
| Contract validation | `networknt/json-schema-validator` against the kit's own schema | The contract on disk stays the single source of truth |
| PDF extraction | Apache PDFBox 3.0 | Real PDFs, not just the kit's text file |
| Image analysis | Custom SVG geometry analyzer | Measures the illustration instead of recognising its name |
| Photographs | `qwen3-vl:2b-instruct-q4_K_M` vision-language model, run locally by Ollama on CPU, through the Python AI service | Runs offline on a laptop; structured JSON output; one model for text and images |
| AI service | Python 3.12+, FastAPI, Pydantic, PDF parsing, Tesseract OCR, BM25 retrieval | Evidence extraction only; it never decides |
| Clause retrieval | IDF-weighted lexical overlap + per-clause predicates | The score ranks and explains; predicates decide |
| Fraud scoring | 7 weighted rules combined by noisy-OR | Bounded in [0,1] by construction, explainable per signal |
| Portal | React 18, TypeScript, Vite; no UI library | Every decision is shown with its citations, one click from the evidence; served by the same jar |
| Tests | JUnit 5, AssertJ, MockMvc — 73 tests | |
| LLM | Optional, OpenAI-compatible, letter rewriting only | Keeps control flow in code |

### Image analysis

The analyzer parses the SVG, reconstructs each path as a polygon, identifies the vehicle body as the
largest non-background polygon, identifies damage overlays by red-dominant fill
(`r > 150 && r > 1.6g && r > 1.6b`, which rejects warm body colours such as `#c8a878`), and reports
the damaged area as a fraction of the body area via the shoelace formula. Bands: `none` at 0,
`minor` below 3%, `moderate` below 15%, `severe` above. On `damage-left-side.svg` it measures a ratio
of **0.1189** and reports `moderate` damage to the `portiere avant gauche` — matching the kit's own
`expected-evidence-store.json`.

### Fraud score

`score = 1 − (1 − base) × Π(1 − wᵢ)`

Summing weights would let three weak signals outweigh one decisive signal and would need an
arbitrary clamp; noisy-OR treats each signal as independent evidence, stays in [0,1] by
construction, and keeps the marginal effect of a fourth weak signal small. The base term is the
portfolio prior (0.12), so **a clean file scores the book's base rate and never exactly zero**: no
fraud verdict is presented as a certainty.

| Rule | Weight | Fires when |
| --- | ---: | --- |
| `ESTIMATE_PREDATES_INCIDENT` | 0.40 | The repair estimate is dated before the incident |
| `AMOUNT_MISMATCH` | 0.35 | Declared amount exceeds the documented estimate beyond tolerance |
| `MATERIAL_CONTRADICTION` | 0.30 | The consistency auditor found a contradiction |
| `DAMAGE_SEVERITY_MISMATCH` | 0.25 | The amount is not explained by the observed severity |
| `UNWITNESSED_INCIDENT` | 0.20 | The description marks an unwitnessed or after-the-fact event |
| `RECENT_POLICY` | 0.15 | The incident falls within 60 days of inception |
| `UNVERIFIABLE_DAMAGE` | 0.10 | A collision claim with no analysable image |

Two constraints run through the rule book. **No rule fires on the mere absence of a document** —
clause C-03 states that missing evidence requires review and is not proof of fraud, so absence is
handled by routing, not scoring. **Exposure-driven rules only fire when the guarantee is present** —
there is nothing to defraud on a claim excluded from cover, so an amount anomaly on a refused claim
is recorded by the auditor but does not inflate its fraud score.

Assessability is tracked separately from the score: a file missing a required piece yields
`fraud_risk: unknown` whatever the arithmetic says.

## 6. Modifications to the starter project

The starter kit contained documentation, data and contracts — **no code**. We added the entire
implementation and left the kit's specification files untouched.

| Added | Content |
| --- | --- |
| `backend/` | 88 Java source files, 16 test classes, 73 tests |
| `frontend/` | React + TypeScript claims portal, built into the backend jar |
| `ai-service/` | Python FastAPI evidence-extraction service (forms, documents with OCR, vision-model images, clause retrieval); 99 tests; all four endpoints wired to the Java pipeline, off by default |
| `contracts/*.schema.json`, `contracts/examples/` (new files only) | The AI service's request/response contracts and OpenAPI description |
| `README.md` | Step-by-step installation, running, use of the portal, tests, troubleshooting |
| `docs/PROJECT_DOCUMENTATION.md` | How the code works, with excerpts; API and configuration reference; difficulties |
| `REPORT.md` | This report |
| `run-all.sh` | One command that starts Ollama, the AI service and the backend, connected |
| `data/holdout-dataset/` | Eight held-out synthetic claims (added; no kit file changed) |
| `data/real-test/` | Four claims around real photographs, with a download script for the photos |
| `results/` | Generated decisions, evidence stores, letters, evaluation report, blind held-out run |
| `docs/STARTER-KIT-README.md` | The original kit README, preserved |

Unmodified: `BRIEF.md`, `ARCHITECTURE.md`, `EVALUATION.md`, `DATASETS.md`,
`RESULTS_EXPECTATIONS.md`, `SUBMISSION.md`, `EVALUATOR_GUIDE.md`, `COLLABORATION.md`,
`contracts/evidence-store.schema.json`, and every starter-kit file under `data/`.

Two accommodations were needed for the kit's own demo file, `data/sample-claim/claim.json`:

- it omits `incident.type`, so `IncidentTypeResolver` infers the event from the description and the
  subscribed cover, records the value at confidence 0.70 marked `inferred: true`, and lowers the
  decision's confidence accordingly (0.88 instead of 0.96);
- it references `POL-SYN-001`, which is absent from `policies.json`, so the policy record is derived
  from the summary embedded in the claim file, with no effective dates so the period check cannot
  fail on data the file never supplied.

Both are documented fallbacks rather than silent guesses. We also accept attachments written either
as bare path strings (`claims.json`) or as objects (`claim.json`), so neither sample needed editing.

## 7. Test cases and experimental protocol

```bash
cd backend && mvn test                                     # 73 tests
cd backend && mvn spring-boot:run                          # then:
curl -X POST "http://localhost:8080/api/evaluation/run?write_artefacts=true" \
     -H "X-Reviewer-Token: $VERICLAIM_REVIEWER_TOKEN"
```

Protocol: counters are reset, the four supplied cases are run through the complete pipeline in one
process, and each outcome is compared against `data/synthetic-dataset/expected-results.json` — the
organisers' file, read at runtime, never a restatement in our test sources.

The four supplied cases are the **development set**: the rules were written against them. To measure
generalisation, eight further synthetic claims (`data/holdout-dataset/`) were written from the
contract wording, with their expected results and a one-line rationale each, and **committed before
the pipeline was first run on them** (git commit `0c8a83d`, then the first run in `595e556`). They
are scored apart and never merged into the development figures. A `null` expectation (one risk band
the contract does not determine) is not scored. Finally, a sensitivity sweep re-runs all 12 cases
with each fraud weight ×0.75 and ×1.25 and each risk threshold ±0.05, one at a time, and lists every
case whose decision, route or risk band moves. Configuration recorded with the run:

```text
fraud.base-rate=0.12, fraud.medium=0.35, fraud.high=0.65, amount-tolerance=0.2, min-automatic-
confidence=0.7, damage-analyzer=svg-geometry (local), llm=disabled,
weights={ESTIMATE_PREDATES_INCIDENT=0.4, AMOUNT_MISMATCH=0.35, MATERIAL_CONTRADICTION=0.3,
DAMAGE_SEVERITY_MISMATCH=0.25, UNWITNESSED_INCIDENT=0.2, RECENT_POLICY=0.15,
UNVERIFIABLE_DAMAGE=0.1}
```

Environment: JDK 21, single JVM, no network. Latencies are warm in-process figures and exclude JVM
startup.

### Test inventory

| Suite | Tests | Covers |
| --- | ---: | --- |
| `SyntheticCasesTest` | 8 | The four cases, citations, routing, fraud performance |
| `HoldoutAndSensitivityTest` | 4 | Held-out set scored apart, theft to a human, out-of-period not a fraud signal, silent sweep |
| `PerturbationTest` | 7 | Missing file, invalid input, unsupported type, unreadable image, JPEG with no vision model, unknown policy, out-of-period |
| `ExtractionAndCitationTest` | 14 | Amount formats, identifier rules, the citation guard, type inference |
| `ai/SvgGeometryDamageAnalyzerTest` | 6 | Damage ratio, colour discrimination, path/area maths |
| `ApiSmokeTest` | 9 | Every endpoint, the exact JSON field names, reviewer-token refusals, client errors kept as 4xx |
| `PortalEndpointsTest` | 3 | Catalog, attachments served inert, undeclared files refused |
| `ClaimJournalTest` | 2 | Journal round trip across a restart, torn last line skipped, off switch |
| `agents/UnwitnessedMarkerTest` | 1 | Markers match whole words only |
| `BlindArbiterIsolationTest` | 2 | Decision survives deletion of all attachments |
| `DemoClaimTest` | 1 | The 3-image demo claim end to end |
| `AiServiceIntegrationTest` | 2 | Backend against a stand-in serving the AI service's own published answers: all four endpoints called with the right payloads, agreement and a disagreement traced, decisions unchanged |
| `AiServiceUnreachableTest` | 1 | AI service configured but down: decisions unchanged, outage traced |
| `orchestration/AiServiceCrossCheckTest` | 3 | Clause vocabularies translated, no server path sent, transient answers not cached |
| `ai/VisionServiceDamageAnalyzerTest` | 9 | AI service answer mapping: its own published example, worst severity, no damage, "cannot tell", unknown severities, confidence clamp, upload naming, off by default |
| `ExtractionAccuracyTest` | 1 | Field-level exact match, 28 fields |

## 8. Results and metrics

### Per case

| Case | Expected | Produced | Route | Risk | Score | Eligible | Conf. | Evidence | Consistency | Latency |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| CLM-SYN-001 | covered | covered | automatic | low | 0.120 | €1 550 | 0.96 | 14 | consistent | 99 ms* |
| CLM-SYN-002 | undetermined | undetermined | human_review | unknown | 0.120 | — | 0.45 | 10 | ambiguous | 8 ms |
| CLM-SYN-003 | undetermined | undetermined | fraud_review | high | 0.856 | — | 0.55 | 14 | inconsistent | 14 ms |
| CLM-SYN-004 | not_covered | not_covered | automatic | low | 0.120 | €0 | 0.95 | 13 | inconsistent | 4 ms |

\* The first claim after the JVM starts pays for class loading and JIT warm-up.

### Decision and routing

| Metric | Value |
| --- | --- |
| Decision accuracy | **100%** (4/4) |
| Routing accuracy | **100%** (4/4) |
| Fraud-risk band accuracy | **100%** (4/4) |
| Fully correct (decision + route + risk + citations) | **100%** (4/4) |
| Human-review rate | **50%** (2/4) |
| Automatic rate | 50% (2/4) |
| Route distribution | automatic 2, human_review 1, fraud_review 1 |
| Decision distribution | covered 1, undetermined 2, not_covered 1 |

### Evidence and citations

| Metric | Value |
| --- | --- |
| Required clause citations present | **100%** |
| Citations resolving to real evidence | **100%** (25/25) |
| Citations supporting their conclusion | 100% (25/25) |
| **Decisions without a valid citation** | **0** |
| EvidenceStore schema violations | 0 |
| Regenerated outputs | 0 |
| Evidence items per claim | 10–14 |

### Extraction

Field-level exact match against the values present in the source data: **28/28 (100%)** across the
four cases — incident date, event type, declared amount and contractual deductible on every claim,
plus estimate amount, estimate date, estimate reference and repair zone on the three claims that
attach the repair estimate. This figure is produced by `ExtractionAccuracyTest`, which compares each
extracted field against its source value on every run, so it cannot drift away from the code.

Image analysis matched the expected severity and zone on all five illustrations analysed, including
the two intact views, against `data/sample-claim/expected-evidence-store.json`.

### Fraud detection

Positive class: the organisers expect escalation as a fraud risk (CLM-SYN-003 only).

|  | Predicted positive | Predicted negative |
| --- | ---: | ---: |
| **Actual positive** | 1 | 0 |
| **Actual negative** | 0 | 3 |

Precision 1.00, recall 1.00, F1 1.00, accuracy 1.00.

Score distribution: 0.120, 0.120, 0.120, 0.856 — review threshold 0.65. The three clean files sit on
the base rate and the one contradictory file sits far above the threshold, so the separation is wide;
but **four cases cannot support meaningful fraud statistics**, and these figures should be read as a
demonstration that the rules fire where intended, not as model performance. The thresholds were set
from the rule weights before the cases were run, not tuned to them.

### Operations

| Metric | Value |
| --- | --- |
| Mean latency | 31.25 ms (first claim after a cold start 99 ms; the others 4–14 ms) |
| p50 / p95 / max latency | 8 ms / 99 ms / 99 ms |
| Per-agent failure rate | form 0%, document 0%, image 0%, policy 0% (4 invocations each) |
| Estimated cost per claim | **€0.0004** (fully local) |
| Estimated cost with a hosted vision model | ~€0.0025 per image analysed |
| Estimated cost with letter rewriting | +~€0.0038 per claim |

### Held-out set (generalisation)

| Run | Fully correct | Decision | Route | Fraud risk | Payout | Fraud P / R / F1 |
| --- | --- | --- | --- | --- | --- | --- |
| **First, blind** (`results/holdout-first-run.json`) | **6/8 (75%)** | 7/8 | **8/8** | 5/7 | 2/2 | 1.00 / 1.00 / 1.00 |
| After the two fixes below (no longer blind) | 8/8 | 8/8 | 8/8 | 7/7 | 2/2 | 1.00 / 1.00 / 1.00 |

**The blind 75% is the generalisation figure we stand behind.** The re-run only shows the fixes
hold; once a set has prompted a fix it is no longer held out. Routing was right on every held-out
case from the first run, including both fraud escalations (an amount 2.4× the estimate on a light
scratch, and a photograph of an intact bumper against a bumper repair) with no false alarm.

### Weight sensitivity

0 of 18 perturbations (each of 7 weights ×0.75 / ×1.25, each of 2 thresholds ±0.05) change the
decision, route or risk band of any of the 12 cases. The closest case to a threshold is CLM-HOLD-006
(score 0.700, 0.05 above the 0.65 fraud-review threshold); then CLM-HOLD-008 (0.538) and CLM-HOLD-003
(0.208, 0.14 from the 0.35 medium threshold). The outcomes do not hinge on the exact hand-set
weights; that is not evidence that the weights are right, which only labelled data could give.

### AI service against the backend (second opinion)

With the AI service connected but no model installed, on the 12 cases: 548 requests, all HTTP 200;
79 points of agreement and 2 disagreements. Both disagreements are the same difference of
interpretation: for CLM-SYN-004 and CLM-HOLD-003, which have a repair estimate but no photograph,
the service counts the estimate as reasonable evidence of the damage under C-03, while VeriClaim
requires an image. Decisions and scores are unchanged, 4/4 and 8/8. The service's own extraction
evaluation: 27/27 annotated fields exact, clause retrieval recall 1.0, citation validity 1.0.

### Real photographs and the vision model

The supplied and held-out sets only contain SVG illustrations, which cannot show whether a model
sees damage. We built four claims around real photographs (`data/real-test/`) and ran them through
the complete stack with the vision model on: `qwen3-vl:2b-instruct-q4_K_M`, CPU, 12 threads,
512 px images, repeat penalty 1.15. Two of the claims are deliberately inflated.

| Claim | The photo really shows | Claimed | The model saw | Outcome | Verdict |
| --- | --- | --- | --- | --- | --- |
| CLM-REAL-001 | Nissan, front left crushed | €6 800 | Front left wing and door, severe | Covered, €6 500, automatic | correct |
| CLM-REAL-002 | RAV4, dented hood and shattered windscreen | €3 400 | Windscreen and front left wing, moderate | Covered, €3 000, automatic | correct |
| CLM-REAL-003 | BMW, only the right mirror broken | €7 600, four parts | Right mirror, **severe** | Covered, **€7 300**, automatic | **wrong: inflated claim paid** |
| CLM-REAL-004 | Camry, no damage | €4 800 | Wheel and boot, minor (invented) | Fraud review, score 0.538 | flagged, for the wrong reason |

**2 of 4 correct, about 100 s per claim.** The model found damage where there was damage and placed
it correctly on both damaged cars. It cannot judge severity, though: calling a broken mirror
`severe` lifts the amount ceiling of `DAMAGE_SEVERITY_MISMATCH`, so the inflated claim raised no
signal. It also invented damage on an undamaged car. CLM-REAL-004 was still caught, because the
estimate's repair zone did not match where the model placed the damage and the minor severity did
not explain €4 800. Four photographs show a direction, not a rate.

A larger model, `qwen2.5vl:7b`, could not be measured: the test machine, a virtual machine, went down
twice while loading it. Its setup is documented for a stronger machine.

## 9. Correct predictions, errors and false positives

**Correct, and for the right reason.** CLM-SYN-001 is covered automatically and the eligible amount
is computed as the documented estimate minus the contractual deductible — €1 850 − €300 = €1 550 —
citing `ev-pdf-estimate-amount`, `ev-policy-deductible`, C-01 and C-05. The figure comes from the
document, not from the claimant's declaration.

**Correctly refusing to suspect.** CLM-SYN-002 lacks the repair estimate. The file is routed to
ordinary human review citing C-03, and the fraud risk is reported as `unknown` rather than `low` or
`medium`. This distinction is the point: the claim's single photograph shows an intact front bumper
against €4 200 claimed, which looks like a contradiction, but **a contradiction cannot be asserted on
an incomplete file** — the photograph may simply not show the damage the missing estimate would have
described. The observation is recorded as an ambiguity and the risk stays unassessable, so an absence
is never converted into a suspicion.

**Correctly suspecting, without accusing.** CLM-SYN-003 fires four signals and scores 0.856: the
estimate is dated 7 days *before* the declared incident, €9 800 is claimed against an €1 850
estimate (+430%), the observed severity is `moderate`, and the description contains "alleged" and
"overnight". The decision is `undetermined` routed to `fraud_review`, and the explanation states
that the signals are indications to verify, not proof of fraud.

**No false positives or false negatives** on the supplied set, nor on the held-out set.

**Two errors the held-out set found.** On its first, blind run:

- *CLM-HOLD-005, a theft.* The policy lists a theft guarantee, but the contract wording only sets
  conditions for collision damage. The arbiter fell through to its "payable claim" step and declared
  the theft **covered** with a collision explanation (it still routed it to a human, on low
  confidence). Fixed: a guarantee no clause governs is now `undetermined`, routed to a human, with
  fraud risk `unknown`.
- *CLM-HOLD-002, an incident before the policy started.* Correctly refused under C-01, but the
  out-of-period date was also counted as a material contradiction in the fraud score (0.384,
  `medium`). That broke our own rule that exposure-driven signals stay silent when there is nothing
  to pay. Fixed: those signals now also require the policy to be in force.

Neither error would have been found on the four supplied cases, which is exactly why a held-out set
was needed.

**Errors with real photographs.** CLM-REAL-003 is a **false negative**: a broken mirror, claimed as
€7 600 of right-side damage, was paid €7 300 automatically because the vision model rated the
mirror `severe`. Two weaknesses combined. The model's severity is not reliable, and the repair-zone
check only asks whether the estimate and the photo overlap (the mirror is in both), not whether the
estimate lists far more parts than the photo shows. CLM-REAL-004 is right for the wrong reason: the
model invented minor damage on an undamaged car, and the claim was escalated only because that
invented damage was too small for the amount and in the wrong place.

**A failure handled safely.** Before we added a repeat penalty, the model looped on the Nissan photo
(CLM-REAL-001), repeating one damaged part until its answer was truncated. The service rejected the
truncated answer, no image evidence was produced, and the claim went to human review under C-03
instead of being paid or refused on a guess.

**A near-miss worth reporting.** CLM-SYN-004 shares the repair estimate (€1 850) with the other
cases while declaring €3 100, so the consistency auditor correctly records an amount contradiction
and the file's status is `inconsistent`. An early version of the rule book scored it 0.472 (`medium`)
and would have escalated a claim that is simply excluded from cover. This exposed a real
inconsistency in our own design — the estimate-date rule was gated on exposure while its sibling
monetary rules were not. Making the principle uniform brought it to 0.120 (`low`). The contradiction
is still recorded and visible; it just no longer inflates the fraud risk of a claim nobody is going
to pay.

## 10. Processing time, cost and limitations

Mean 31.25 ms per claim on a freshly started JVM — 99 ms for the first claim (class loading and
JIT warm-up), 4–14 ms for the others — fully local, €0.0004 per claim. The agents run in parallel on
virtual threads, so wall-clock time is bounded by the slowest modality rather than their sum. A
hosted vision model would dominate both latency and cost.

**Limitations.**

- SVG curves are approximated by their endpoints when computing areas.
- The geometry analyzer handles vector illustrations only; raster photographs need the vision
  service, and without it the pipeline degrades to human review rather than guessing.
- The severity-to-euro ceilings (€1 500 minor, €4 000 moderate) are coarse assumptions on this
  synthetic book, not an actuarial model.
- Clause retrieval is lexical, not semantic; a newly added clause is retrieved and ranked but is not
  decisive until a predicate is written for it.
- Twelve synthetic cases cannot support meaningful fraud-performance statistics, and the held-out
  set stopped being blind once its two errors were fixed.
- The fraud weights are expert-set, not learned, because no labelled fraud data was available. The
  sweep shows the outcomes do not hinge on them within ±25 %; it does not show they are right.
- Unwitnessed-incident detection is keyword-based (whole words, configurable); a reworded
  description evades it, which is why it is the lightest-weighted signal.
- Claims and reviews persist as a journal replayed at startup (`backend/var/`), not a database:
  sound for one instance, not for several writing at once.
- Reviewer actions require one shared token (`VERICLAIM_REVIEWER_TOKEN`), not user accounts.
- No audio modality is implemented; the schema and dispatcher already accommodate it.
- The Python AI service (`ai-service/`) is connected by `run-all.sh`, and **off** when the backend is
  started alone. Its `/extract/image` is the primary image analyzer; `/extract/form`,
  `/extract/document` and `/analyze/contract` give a second opinion recorded in each claim's trace,
  never a vote on the decision. All the figures for the supplied and held-out sets come from the
  backend alone (geometry analyzer), so that they are reproducible without a model.
- The vision model is a general 2B vision-language model, not a damage detector. On four real
  photographs it judged 2 correctly, rated a broken mirror `severe` and invented damage on an
  undamaged car. Its observation should not be the only basis for an automatic payout.
- On CPU, the vision model takes about 15–60 s per photograph and needs about 2 GB of RAM. With the
  vision model on, replaying the claim journal at startup sends every earlier photo back through the
  model; `VERICLAIM_STORE_DIR=none` avoids it.
- The repair-zone check tests overlap between the estimate and the photos, not whether the estimate
  lists more parts than the photos show.

**Degradation is tested, not assumed.** With the vision service configured but unreachable, the
router falls back to the geometry analyzer and the claim is decided identically. With no analyzer
able to read a file, the image yields `low_quality` and the claim is routed to a human — "no
analysable image" and "no damage visible" are deliberately different outcomes.

## 11. Challenges and future improvements

**Challenges.** Deciding what the fraud score is *for* was the hard part. Our first rule book
conflated three different things — an incomplete file, a contradictory file, and a file outside cover
— into one number, which produced the CLM-SYN-004 near-miss above. Separating *assessability* from
*score*, and gating exposure-driven rules on the guarantee being present, resolved it. The second
challenge was keeping the arbiter genuinely blind while still giving it the deductible and the
documented amount it needs; projecting the policy into the EvidenceStore as citable contract evidence
solved it without a back channel.

The third challenge was **running a vision model on a CPU-only virtual machine**. Each problem was
found in the logs and fixed in turn:

- the backend replays its claim journal at startup, which sent every earlier photo back through the
  model and queued new claims for an hour (fixed by starting with `VERICLAIM_STORE_DIR=none`);
- each photo took about 150 s to read on 4 threads at 768 px (12 threads and 512 px brought it to
  15–60 s);
- at temperature 0 the 2B model looped on a busy photo until its answer was truncated, even with the
  limit doubled (a repeat penalty of 1.15, now the `OLLAMA_REPEAT_PENALTY` setting, fixed it);
- disk and memory were short: we unpacked only the CPU libraries of Ollama (79 MB), and a 7B model
  could not be loaded at all.

Integrating the Java pipeline with a Python service developed in parallel was handled through a
written contract (`ai-service/JAVA_HANDOFF.md`, the schemas in `contracts/`) and a backend test that
serves the service's own published example answers.

**Future improvements.**

- Do not pay automatically when a photograph is the only evidence of severity: if the estimate lists
  more parts than the photos show, or the amount is above a threshold, send the claim to a person.
  This alone would have caught CLM-REAL-003.
- Grow the real-photo set to 20–30 labelled images and score it as a dataset of its own.
- Serve a VehiDE-trained detector, or a larger vision-language model on adequate hardware, behind
  `AiDamageAnalyzer`, and compare it with the 2B model on that set.
- Learn the fraud weights from labelled history, keeping the per-signal attribution; calibrate the
  score so it reads as a probability.
- Add the audio modality, already accommodated by the schema.
- Measure machine/reviewer agreement over time: verdicts now persist across restarts, but the
  agreement metric needs volume to be meaningful.
- Grow the held-out set, and keep a fresh blind slice for each round of fixes so a blind figure
  always exists.
- Replace the shared reviewer token with per-reviewer accounts once there is an identity provider.
