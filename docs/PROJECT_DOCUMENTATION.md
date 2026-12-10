# VeriClaim — Project Documentation

How the system is built, how a claim moves through it, what each part of the code does, and what
we ran into while building it. For installing and running, see the [README](../README.md). For
the measured results and the experimental protocol, see the [report](../REPORT.md).

**Contents**

1. [What the system does](#1-what-the-system-does)
2. [Architecture](#2-architecture)
3. [The life of a claim](#3-the-life-of-a-claim)
4. [The backend, component by component](#4-the-backend-component-by-component)
5. [The AI service](#5-the-ai-service)
6. [How failures are handled](#6-how-failures-are-handled)
7. [Difficulties and how we solved them](#7-difficulties-and-how-we-solved-them)
8. [Testing and evaluation](#8-testing-and-evaluation)
9. [API reference](#9-api-reference)
10. [Configuration reference](#10-configuration-reference)
11. [Limitations and future work](#11-limitations-and-future-work)

---

## 1. What the system does

A claim file goes in: a declaration form, plus attachments such as photos of the damage and a
repair estimate. A decision comes out:

| Field | Values |
| --- | --- |
| `decision` | `covered`, `not_covered`, `undetermined` |
| `route` | `automatic`, `human_review`, `fraud_review` |
| `fraud_score`, `fraud_risk` | 0–1, and `low`, `medium`, `high` or `unknown` |
| `eligible_amount_eur` | The payout after the deductible, when covered |
| `citations` | Every piece of evidence and contract clause the decision relies on |
| `explanation`, `letter` | Why, in plain language, and the letter to the customer |
| `trace` | Every pipeline step, its status, timing and the evidence it produced |

Each requirement of the challenge maps onto a part of the code:

| Requirement | Where it is implemented |
| --- | --- |
| Receive and validate an automobile claim file | `intake/ClaimIntakeValidator` |
| Analyse at least two types of information | Four agents: `FormAgent`, `DocumentAgent` (TXT and PDF), `ImageAgent` (SVG and photos), `PolicyAgent`; plus the AI service's form, document, image and contract endpoints |
| Extract and structure evidence | `evidence/EvidenceStoreAssembler`, validated against the starter kit's `contracts/evidence-store.schema.json` |
| Identify the applicable policy clauses | `contract/ClauseRepository` and `contract/ContractReasoner`; the AI service's BM25 retrieval as a second opinion |
| Explainable fraud-risk score | `fraud/FraudRules` (7 rules) and `fraud/FraudAggregator` (noisy-OR) |
| Covered, not covered or human review | `arbiter/BlindArbiter` |
| Missing documents, contradictions, invalid outputs | `consistency/ConsistencyAuditor`, `evidence/CitationValidator`, the orchestrator's retry and fallback logic ([section 6](#6-how-failures-are-handled)) |
| Demonstration, tests, measurable results | The portal, 73 backend and 99 AI service tests, `evaluation/EvaluationService`, `results/` |

Two principles shaped every design decision:

- **Everything is attributable.** Each fact carries the id of the evidence it came from. A decision
  that cites something that does not exist is withdrawn, never shipped.
- **Code decides, models observe.** The starter kit's `ARCHITECTURE.md` forbids a language model
  from deciding which control steps run. Models may describe a photo or extract a field. Whether a
  claim is paid is decided by ordinary, tested Java.

---

## 2. Architecture

Three processes run on one machine. `run-all.sh` starts them in order.

```text
 Browser ──► Backend + portal (Java 21, Spring Boot, port 8080)
                  │   the decision pipeline, REST API, built React portal
                  │
                  │   HTTP, multipart uploads (optional: VERICLAIM_AI_SERVICE_URL)
                  ▼
             AI service (Python 3.12+, FastAPI, port 8000)
                  │   /extract/form, /extract/document, /extract/image, /analyze/contract
                  │
                  │   HTTP (optional: AI_PROVIDER=ollama)
                  ▼
             Ollama (port 11434) running qwen3-vl:2b-instruct-q4_K_M on CPU
```

Each layer works without the one below it:

- **Without Ollama**, the AI service still extracts forms and documents deterministically, and
  answers `provider_unavailable` for photos.
- **Without the AI service**, the backend analyses the supplied SVG illustrations itself and sends
  photographs to a person.

All the figures in the report come from the backend alone, so anyone can reproduce them without a
model.

### The decision pipeline inside the backend

```text
Claim file
  [1]  intake validation ................................ invalid_input
  [2]  classification + policy lookup
  [3]  four specialist agents, in parallel (virtual threads)
         form-agent | document-agent | image-agent | policy-agent
                                          │
                              DamageAnalyzerRouter: AI service → HTTP adapter → SVG geometry
  [4]  EvidenceStore, JSON-Schema validated, rebuilt once if invalid
  [5]  consistency audit ............. consistent | ambiguous | inconsistent
  [6]  fraud aggregation ............. score + one explained signal per rule that fired
  [7]  contract reasoning ............ applicable clauses C-01 … C-05
  [7b] AI service second opinion ..... recorded in the trace, never a vote
  [8]  BLIND ARBITER (EvidenceStore only) + citation guard ... citation_invalid
  [9]  degradation from agent problems (low_quality, extraction_failed)
  [10] customer letter
```

### Source layout

```text
backend/src/main/java/com/hackshield/vericlaim/
  api/            REST controllers and error handling
  intake/         Claim validation, attachment resolution, path confinement
  agents/         FormAgent, DocumentAgent, ImageAgent, PolicyAgent, IncidentTypeResolver
  ai/             Image analyzers (SVG geometry, AI service, HTTP), the router, the optional LLM client
  evidence/       EvidenceStore assembly, schema validation, citation guard
  facts/          ClaimFacts: a flat view of the EvidenceStore, each value tagged with its evidence id
  consistency/    Contradiction versus ambiguity
  fraud/          The rule book and the noisy-OR aggregator
  contract/       Clause parsing from the policy wording, clause predicates
  arbiter/        BlindArbiter
  orchestration/  ClaimOrchestrator (the fixed pipeline), AiServiceCrossCheck, ClaimService
  letter/         Customer letter (deterministic template, optional LLM rewrite)
  store/          Claim journal, repositories for policies and datasets, human reviews
  metrics/        Live counters: latency, routes, per-agent failures, cost
  evaluation/     The measured evaluation, held-out scoring, sensitivity sweep
  config/         Properties, reviewer-token filter, async executor, OpenAPI

ai-service/app/
  api/            FastAPI routes: health, extraction, contract
  agents/         form_agent, document_agent, vision_agent, contract_agent
  providers/      ollama, gemini, openai_compatible behind one Provider base class
  services/       document parsing, OCR, image preprocessing, evidence building, validators
  rag/            clause loader, indexer, BM25 retriever, optional embeddings, clause reasoner
  schemas/        Pydantic models for evidence, agent results, requests and errors
  prompts/        The vision prompt

frontend/src/
  pages/          Overview, Claims, ClaimDetail, Submit, Review, System
  components/     Layout, cited text with clickable ids, shared UI
  api/            Typed client for the backend's REST API
```

---

## 3. The life of a claim

`ClaimOrchestrator.process()` is the whole pipeline in one method. It is deliberately a fixed
sequence: no model, configuration or claim content can reorder or skip a step. Abridged:

```java
// orchestration/ClaimOrchestrator.java
public ProcessedClaim process(ClaimSubmission submission, Path claimRoot) {
    // ---- Step 1: intake validation
    IntakeReport intake = intakeValidator.validate(submission, claimRoot);
    if (!intake.accepted()) {
        return rejectInvalidInput(submission, claimId, intake, steps, startedNanos);
    }
    // ---- Step 2: classification and policy lookup
    Policy policy = policyRepository.findById(submission.effectivePolicyId())
            .orElseGet(() -> PolicyRepository.fromInlineSummary(submission.policy()));
    // ---- Step 3: specialist agents, in parallel
    List<AgentResult> results = runAgents(context, steps);
    // ---- Step 4: assemble and validate the EvidenceStore
    EvidenceStore store = assembler.assemble(claimId, submission.effectiveDomain(), results);
    SchemaValidationResult schemaResult = schemaValidator.validate(store);
    if (!schemaResult.valid()) { /* drop the offending evidence, rebuild once */ }
    // ---- Step 5: consistency audit
    ClaimFacts facts = factProjector.project(store);
    ConsistencyReport consistency = consistencyAuditor.audit(facts);
    // ---- Step 6: fraud aggregation
    FraudAssessment fraud = fraudAggregator.assess(facts, consistency);
    // ---- Step 7: contract reasoning
    List<ClauseFinding> clauseFindings = contractReasoner.reason(facts, fraud, consistency);
    // ---- Step 7b: second opinion from the Python AI service (trace only)
    TraceStep secondOpinion = aiServiceCrossCheck.run(submission, claimRoot, intake, policy, facts, clauseFindings);
    // ---- Step 8: blind arbitration + citation guard
    ClaimDecision decision = arbiter.decide(store, clauseFindings);
    CitationCheck citationCheck = citationValidator.validate(decision, store, contractReasoner.contract());
    if (!citationCheck.valid()) { /* regenerate once, else force human review */ }
    // ---- Step 9: degradation from agent problems
    decision = applyAgentDegradation(decision, anyLowQuality, anyFailed, results);
    // ---- Step 10: outbound letter
    decision = decision.withLetter(letterGenerator.draft(decision));
    ...
}
```

Every step appends a `TraceStep` with its name, status (`ok`, `degraded`, `failed`), duration,
attempt count and the evidence ids it produced. That trace is the portal's *Pipeline trace* tab.

### Worked example: CLM-SYN-001

The claim declares a lateral collision on 2026-11-17, €1 850, policy `POL-SYN-AUTO-001`, with one
damage illustration and one repair estimate.

| Step | What happens | Result |
| --- | --- | --- |
| Intake | All required fields present; both attachments exist inside the data folder | accepted |
| Agents | Form: date, type, amount. Document: estimate €1 850, dated 2026-11-18, left front wing and door. Image: geometry analyzer measures 11.9% of the body damaged, left door. Policy: collision cover in force, €300 deductible | 14 evidence items |
| Consistency | Date order, amounts and zones agree | `consistent` |
| Fraud | No rule fires; the score is the portfolio base rate | 0.12, `low` |
| Contract | C-01 (cover in force) and C-05 (deductible) apply | |
| Arbiter | Covered; payout = documented estimate − deductible = €1 850 − €300 | `covered`, €1 550, `automatic`, confidence 0.96 |
| Citation guard | All cited ids exist in the EvidenceStore or the contract | valid |

The payout comes from the **repair estimate**, not from the amount the claimant declared.

---

## 4. The backend, component by component

### 4.1 Intake validation

`ClaimIntakeValidator` decides whether a file can be processed at all, and separates **errors**
(stop, `invalid_input`) from **warnings** (carry on, note it).

```java
// intake/ClaimIntakeValidator.java
if (isBlank(claim.claimId()))           errors.add("claim_id manquant : ...");
if (claim.incident().date() == null)    errors.add("Date du sinistre manquante : ...");
if (isBlank(claim.incident().type()))   warnings.add("Type de sinistre absent ... il sera deduit si possible.");
if (claim.declaredAmountEur() < 0)      errors.add("Montant estime negatif : ...");
...
Path candidate = resolve(claimRoot, attachment.path());
if (candidate == null || !Files.isReadable(candidate)) {
    missing.add(attachment);           // a missing file is a warning, not a rejection
    warnings.add("Piece jointe declaree mais introuvable : " + attachment.fileName());
}
```

A declared attachment that is missing does not reject the claim: the decision logic handles it
later (clause C-03, human review). Attachment paths are confined to the data folder, so `../../etc/passwd`
resolves to nothing:

```java
Path resolved = claimRoot.resolve(rawPath).normalize().toAbsolutePath();
Path permittedRoot = claimRoot.normalize().toAbsolutePath().getParent();
if (permittedRoot != null && !resolved.startsWith(permittedRoot)) {
    return null;
}
```

The starter kit's own demo claim omits `incident.type` and refers to a policy absent from
`policies.json`. Rather than editing the kit's files, `IncidentTypeResolver` infers the type from
the description (marked `inferred: true`, at lower confidence), and the policy is built from the
summary embedded in the claim.

### 4.2 The agents and the EvidenceStore

Each agent implements `EvidenceAgent` and turns one kind of input into evidence items:

| Agent | Reads | Produces, for example |
| --- | --- | --- |
| `FormAgent` | The declaration | `ev-form-incident-date`, `ev-form-incident-type`, `ev-form-declared-amount`, `ev-form-attachment-inventory` |
| `DocumentAgent` | Repair estimates: TXT, and PDF through Apache PDFBox | `ev-pdf-estimate-amount`, `ev-pdf-estimate-date`, `ev-pdf-estimate-zone` |
| `ImageAgent` | Damage images, through `DamageAnalyzerRouter` | `ev-image-<file>-damage` with zone, severity and analyzer |
| `PolicyAgent` | The policy record | `ev-policy-coverage-status`, `ev-policy-deductible`, `ev-policy-period` |

The agents run concurrently on virtual threads, each with its own retry budget. An agent that
throws is recorded as `FAILED` and cannot take the claim down:

```java
// orchestration/ClaimOrchestrator.java
private AgentResult runWithRetries(EvidenceAgent agent, AgentContext context) {
    int maxAttempts = 1 + Math.max(0, properties.getDecision().getAgentRetries());
    for (int attempt = 1; attempt <= maxAttempts; attempt++) {
        try {
            AgentResult result = agent.run(context);
            if (result.status() != AgentResult.Status.FAILED) return result;
        } catch (RuntimeException e) {
            // An agent that throws is a bug, not a claim problem; it must not take the run down.
            last = new AgentResult(agent.name(), agent.modality(), List.of(), AgentResult.Status.FAILED, ...);
        }
    }
    return last;
}
```

`EvidenceStoreAssembler` merges the results, resolves id collisions instead of silently
overwriting, and `EvidenceStoreSchemaValidator` checks the store against the starter kit's JSON
Schema (`networknt/json-schema-validator`). An invalid store is never passed on: the offending
items are dropped and the store is rebuilt once; if it is still invalid, the claim goes to a person.

### 4.3 Image analysis

`DamageAnalyzerRouter` tries analyzers in order and falls through on failure:

```java
// ai/DamageAnalyzerRouter.java
if (visionService.supports(image)) {          // 1. the AI service (photos and SVG)
    try { return visionService.analyze(image); }
    catch (DamageAnalysisException e) { visionFailure = e; /* log, try the next */ }
}
if (remote.supports(image)) { ... }           // 2. an older plain HTTP adapter, if configured
if (local.supports(image)) {                  // 3. the SVG geometry analyzer
    return local.analyze(image);
}
throw ...;                                    // nothing could read it: low_quality, human review
```

**The SVG geometry analyzer** (`SvgGeometryDamageAnalyzer`) measures the supplied illustrations
rather than trusting their file names. It parses each SVG path into a polygon, takes the largest
non-background polygon as the vehicle body, finds damage overlays by their red-dominant fill
(`r > 150 && r > 1.6g && r > 1.6b`, which rejects warm body colours), and computes the damaged
fraction of the body with the shoelace formula. Bands: `none` at 0, `minor` below 3%, `moderate`
below 15%, `severe` above. On `damage-left-side.svg` it measures 0.1189, so `moderate` damage to the
left front door, which matches the starter kit's expected EvidenceStore. A test renames a damaged
illustration `totally-intact-vehicle.svg` and checks that it is still reported as damaged.

**The AI service analyzer** (`VisionServiceDamageAnalyzer`) uploads the file to `/extract/image`
and maps the model's observation onto the same fields:

| AI service answer | Becomes |
| --- | --- |
| `damage_detected = false` | severity `none` |
| `damage_detected = true` | the worst known part severity; the zone is the part names and side |
| `null`, poor image quality, or every severity `unknown` | not an answer: the next analyzer is tried, otherwise human review |
| `provider_unavailable`, timeout, `model_output_truncated` | same as above |
| `model_reported_confidence` | the evidence confidence, recorded as the model's own uncalibrated figure |

Because the mapping produces the same evidence shape as the geometry analyzer, nothing downstream
can tell which analyzer ran. That is intentional: the arbiter's behaviour is tested once.

### 4.4 Facts and consistency

`FactProjector` flattens the EvidenceStore into `ClaimFacts`: typed values (incident date, declared
amount, documented amount, worst severity, deductible …), each carrying the `evidence_id` it came
from. Every component after this point, including the arbiter, works from `ClaimFacts`, so every
conclusion can name its source.

`ConsistencyAuditor` distinguishes two kinds of problem, and the difference matters:

- **Contradiction** (`inconsistent`): two pieces of evidence that cannot both be true. For example, the
  estimate is dated before the incident, the declared amount is far above the estimate, or the
  estimate's repair zone does not match the damage in the photos.
- **Ambiguity** (`ambiguous`): something does not add up, but the file is incomplete, so no
  contradiction can be asserted. CLM-SYN-002 claims €4 200 with a photo of an intact bumper and no
  estimate. The photo may simply not show the damage the missing estimate would have described.

### 4.5 Fraud scoring

Seven expert-set rules, each a small class with an id, a weight, a description and an `evaluate`
method that returns a signal citing its evidence:

| Rule | Weight | Fires when |
| --- | ---: | --- |
| `ESTIMATE_PREDATES_INCIDENT` | 0.40 | The repair estimate is dated before the incident |
| `AMOUNT_MISMATCH` | 0.35 | The declared amount exceeds the estimate beyond a 20% tolerance |
| `MATERIAL_CONTRADICTION` | 0.30 | The consistency audit found a contradiction |
| `DAMAGE_SEVERITY_MISMATCH` | 0.25 | The amount is more than the observed severity explains (minor ≤ €1 500, moderate ≤ €4 000) |
| `UNWITNESSED_INCIDENT` | 0.20 | The description marks an unwitnessed or after-the-fact event ("alleged", "overnight" …) |
| `RECENT_POLICY` | 0.15 | The incident falls within 60 days of the policy start |
| `UNVERIFIABLE_DAMAGE` | 0.10 | A collision claim with no analysable image |

The signals combine by **noisy-OR**, `score = 1 − (1 − base) × Π(1 − wᵢ)`:

```java
// fraud/FraudAggregator.java
double base = properties.getFraud().getBaseRate();        // 0.12, the portfolio prior
double complement = 1.0 - base;
for (FraudSignalDetail signal : fired) {
    complement *= (1.0 - clamp(signal.weight()));
}
double score = round(clamp(1.0 - complement));
boolean assessable = isAssessable(facts);
FraudRisk risk = assessable ? band(score) : FraudRisk.UNKNOWN;
```

Why noisy-OR rather than a sum: it stays between 0 and 1 without an arbitrary clamp, each
additional weak signal adds less than the one before, and a clean file scores the base rate rather
than zero, so no score reads as a certainty. Bands: `medium` from 0.35, `high` from 0.65.

Two rules of the rule book matter as much as the weights:

1. **No rule fires because a document is missing.** Clause C-03 says missing evidence requires review
   and is not proof of fraud, so a file missing a required piece reports `fraud_risk: unknown`
   whatever the arithmetic says.
2. **Rules about money only fire when there is something to pay.** On a claim excluded from cover,
   an amount anomaly is recorded by the auditor but does not raise the fraud score.

For example, `DAMAGE_SEVERITY_MISMATCH` compares the declared amount with a ceiling for the observed
severity:

```java
// fraud/FraudRules.java
if (!exposureExists(facts) || !facts.hasRequiredEvidenceForPayout()) return Optional.empty();
int ceiling = switch (severity) {
    case NONE -> 0;
    case MINOR -> properties.getFraud().getMinorCeilingEur();       // 1 500
    case MODERATE -> properties.getFraud().getModerateCeilingEur(); // 4 000
    case SEVERE, UNKNOWN -> Integer.MAX_VALUE;
};
if (declared <= ceiling) return Optional.empty();
```

This excerpt also explains a weakness we measured with real photos. When the vision model calls a
broken mirror `severe`, the ceiling is unlimited and an inflated €7 600 claim passes
([section 8.4](#84-real-photographs-and-the-vision-model)).

### 4.6 Contract reasoning

`ClauseRepository` parses the five clauses (C-01 … C-05) from the policy wording in
`data/synthetic-dataset/contracts/auto-policy-synthetic.md`, so the contract on disk stays the source
of truth. `ContractReasoner` ranks the clauses against the facts with an IDF-weighted word overlap,
which is used for display and explanation. Applicability itself is decided by an explicit predicate
per clause: for example C-01 applies when collision cover is subscribed and the incident falls
within the policy period. A score ranks clauses; only a predicate makes one decisive.

### 4.7 The blind arbiter

`BlindArbiter.decide(EvidenceStore, List<ClauseFinding>)` takes no path, file or submission, so it
cannot look at anything but the evidence. The order of its checks is itself a design decision:

```java
// arbiter/BlindArbiter.java (abridged)
// 1. Can anything be decided at all?  No contract, date or event type: undetermined, human review.
if (!facts.policyFound() || !facts.incidentDate().isPresent() || !facts.requiredGuarantee().isPresent()) ...
// 2. Decisive exclusion. A refused claim carries no payout risk, so it is settled here.
if (!guaranteePresent) ... NOT_COVERED, cites C-02
if (!policyActive)     ... NOT_COVERED, cites C-01
// 2b. A guarantee the contract wording does not govern (theft, glass): a human decides.
if (!facts.isCollision()) ... UNDETERMINED, HUMAN_REVIEW
// 3. Incomplete file: ordinary human review, explicitly not a fraud accusation (C-03).
if (facts.isCollision() && !missingEvidence.isEmpty()) ... UNDETERMINED, HUMAN_REVIEW, risk UNKNOWN
// 4. Fraud review on a complete but contradictory file (C-04).
if (highRisk || contradiction) ... UNDETERMINED, FRAUD_REVIEW
// 5. Payable claim: documented amount minus deductible (C-01, C-05).
Integer eligible = documented == null ? null : Math.max(0, documented - deductible);
```

A claim outside cover is refused before any fraud work, because there is nothing to defraud. An
incomplete file goes to ordinary review before fraud is considered, so an absence never turns into
a suspicion. Below a confidence of 0.70, even a payable claim is sent to a person.

`BlindArbiterIsolationTest` proves the arbiter is blind: it processes a claim from a temporary copy
of the data, **deletes every attachment**, recomputes the decision from the retained EvidenceStore,
and asserts that the verdict, amount, confidence and citations are identical.

### 4.8 The citation guard

After arbitration, `CitationValidator` checks every citation against the EvidenceStore and the
contract:

```java
// evidence/CitationValidator.java
for (String citation : decision.citations()) {
    boolean isEvidence = evidenceIndex.containsKey(citation);
    boolean isClause = clauseIds.contains(citation);
    if (!isEvidence && !isClause) { unknown.add(citation); continue; }
    if (isEvidence && !supportsConclusion(citation, decision, store)) unsupported.add(citation);
}
boolean valid = unknown.isEmpty() && !decision.citations().isEmpty();
```

If any citation does not resolve, the decision is regenerated once. If it still does not, the
verdict is withdrawn and the claim is routed to a person with `citation_invalid`. This runs on every
claim in production code, not only in tests.

### 4.9 Letter, persistence, metrics and evaluation

- **`LetterGenerator`** drafts the customer letter from a deterministic template. An optional
  OpenAI-compatible LLM (`VERICLAIM_LLM_URL`) may only rewrite that draft; it never sees the rules,
  chooses a route or produces a citation.
- **`ClaimJournal`** appends each processed claim and each human review to `backend/var/*.jsonl`, and
  `JournalReplay` re-runs them at startup so the portal survives a restart. `VERICLAIM_STORE_DIR=none`
  keeps everything in memory.
- **`MetricsService`** counts latency (mean, p50, p95), routes, per-agent failures, schema
  violations, regenerations, citations and estimated cost. These feed the portal's System page.
- **`EvaluationService`** runs the measured evaluation: the 4 supplied cases scored against the
  organisers' `expected-results.json` read at runtime, the 8 held-out cases scored separately, and a
  sensitivity sweep. With `write_artefacts=true` it writes `results/`.
- **`ReviewerTokenFilter`** requires the `X-Reviewer-Token` header for writing actions: recording a
  review, resetting metrics and writing artefacts. Reading and running claims stay open.

### 4.10 The AI service second opinion

When `VERICLAIM_AI_SERVICE_URL` is set, `AiServiceCrossCheck` sends the claim to the AI service's
form, document and contract endpoints and compares the answers with the backend's own agents. It
records agreements and disagreements as the `ai-service-crosscheck` trace step. **It never changes
a decision**: a second extractor that disagrees is a reason for a person to look, not a vote. Only
the image endpoint is used as a primary source, through the analyzer router. Answers are cached by a
hash of what was sent, so the evaluation's 18-run sensitivity sweep calls a model once per distinct
image instead of hundreds of times.

### 4.11 The portal

A React 18 + TypeScript single-page app built with Vite and no UI library. `npm run build` writes the
bundle into `backend/src/main/resources/static/`, which is committed, so the jar serves the portal
and evaluators need no Node. `CitedText` turns every evidence or clause id in an explanation into a
link to that item. Attachments are served inert: sandboxed with a content security policy and
`nosniff`, and only files the claim itself declared.

---

## 5. The AI service

A stateless FastAPI service (`ai-service/`) that **extracts evidence only**. It never scores fraud or
decides cover. Its answers use the same Evidence and AgentResult shapes as the backend
(`contracts/agent-result.schema.json`), validated with Pydantic.

| Endpoint | Does | Needs a model? |
| --- | --- | --- |
| `GET /health` | Lists capabilities and configuration | No |
| `POST /extract/form` | Declaration form to evidence; both supplied layouts | No |
| `POST /extract/document` | Estimates and invoices: TXT, digital PDF, scans through Tesseract OCR; amounts, dates, parts | No (OCR for scans) |
| `POST /extract/image` | Image metadata and hashes, then a structured damage observation from a vision-language model | Yes, for the observation |
| `POST /analyze/contract` | BM25 clause retrieval and citation-checked clause assessments | No |

### 5.1 Providers

`providers/base.py` defines one `Provider.generate()` that every backend (Ollama, Gemini,
OpenAI-compatible) shares. It requests output in a JSON Schema derived from the Pydantic model,
retries a bounded number of times, records token counts, latency and cost, and rejects a truncated
answer instead of parsing half of it:

```python
# providers/base.py
reply = self.request(system, content, output_model.model_json_schema(), image)
if reply.truncated:
    raise ServiceError("model_output_truncated",
                       "Model output reached its generation limit; no prediction was accepted.")
```

The Ollama provider sends the local generation settings, including the repeat penalty we added
([section 7.2](#72-engineering-difficulties)):

```python
# providers/ollama_provider.py
"options": {
    "num_ctx": self.settings.ollama_num_ctx,
    "num_predict": self.settings.ollama_num_predict,
    "num_thread": self.settings.ollama_num_thread,
    "temperature": self.settings.ollama_temperature,
    "repeat_penalty": self.settings.ollama_repeat_penalty,
},
```

### 5.2 The vision agent

`agents/vision_agent.py` preprocesses the image first: it applies the EXIF orientation, re-encodes the
image as PNG (which drops its metadata), resizes it to `MAX_IMAGE_DIMENSION`, records hashes and
flags images that are too poor to read.
Then it asks the model for a `DamageObservation`: `damage_detected`, `damage_side`, a list of
`damaged_parts` with damage type and severity from a fixed vocabulary, `image_quality`,
`uncertainties` and `model_reported_confidence`. The prompt (`app/prompts/vision_analysis.txt`)
treats the image and any text inside it as untrusted data, never as instructions. It also tells the
model to use `null` when it cannot tell, rather than guessing.

A guard then rejects observations that contradict themselves:

```python
# services/vision_validator.py
def validate_observation(observation):
    if observation.damage_detected is None:
        return
    for limitation in observation.uncertainties:
        for sentence in re.split(r"[.;!\n]", fold(limitation)):
            if UNASSESSABLE.fullmatch(sentence) or (
                observation.damage_detected and NO_VISIBLE_DAMAGE.fullmatch(sentence)
            ):
                raise ServiceError("needs_human_review",
                                   "Model damage observation conflicts with its stated limitations.")
```

It matches whole sentences only, so "the damage is not visible on the rear" does not cancel damage
observed at the front.

### 5.3 Contract retrieval

`rag/loader.py` splits the policy wording into clauses, keeping their exact text and a version
hash. `rag/indexer.py` keeps a persistent index that rebuilds itself when the wording changes.
`rag/retriever.py` scores clauses with BM25 (optionally combined with embeddings), and
`rag/reasoner.py` assesses C-01 to C-03 with explicit predicates. Every citation must quote the
clause exactly, or it is rejected.

---

## 6. How failures are handled

| Situation | What happens | Where |
| --- | --- | --- |
| Missing `claim_id`, incident date or policy id; negative amount; unsupported domain | Rejected as `invalid_input`, with the reasons listed | `ClaimIntakeValidator` |
| Attachment declared but not found, or unsupported type | Warning; the claim continues; if a required piece is missing, human review under C-03 with fraud risk `unknown` | `ClaimIntakeValidator`, `BlindArbiter` step 3 |
| Attachment path escaping the data folder | Treated as not found | `ClaimIntakeValidator.resolve` |
| Event type missing | Inferred from the description, marked `inferred: true`, confidence lowered | `IncidentTypeResolver` |
| Policy unknown | Built from the claim's inline summary if present, otherwise undetermined and human review | `PolicyRepository`, `BlindArbiter` step 1 |
| An agent throws or fails | Retried; then recorded as `FAILED`; the claim continues and is degraded to human review | `ClaimOrchestrator.runWithRetries` |
| Image nobody can analyse | `low_quality`; human review, never "no damage" | `DamageAnalyzerRouter`, `ImageAgent` |
| AI service down, slow or unconfigured | Next analyzer; the outage is written to the trace; decisions unchanged | `DamageAnalyzerRouter`, `AiServiceCrossCheck` |
| Vision model answer truncated, self-contradictory or "cannot tell" | Not accepted as an answer; next analyzer or human review | `providers/base.py`, `vision_validator.py`, `VisionServiceDamageAnalyzer` |
| EvidenceStore violates the JSON Schema | Offending items dropped, rebuilt once, otherwise human review | `ClaimOrchestrator` step 4 |
| Contradictory evidence | `inconsistent`; `MATERIAL_CONTRADICTION` fires; fraud review under C-04 | `ConsistencyAuditor`, `BlindArbiter` step 4 |
| Incomplete evidence that looks contradictory | `ambiguous`, not `inconsistent`; human review, risk `unknown` | `ConsistencyAuditor` |
| Decision cites something that does not exist | Regenerated once, otherwise the verdict is withdrawn: `citation_invalid`, human review | `CitationValidator` |
| Low confidence on a payable claim | Human review | `BlindArbiter` step 5 |

The guiding rule is that **"I could not tell" is never turned into "there is nothing"**. An image
that could not be analysed is not an undamaged car, and a missing estimate is not a sign of fraud.

---

## 7. Difficulties and how we solved them

### 7.1 Design difficulties

**What is the fraud score for?** Our first rule book mixed three different situations into one
number: an incomplete file, a contradictory file and a file outside cover. CLM-SYN-004, a mechanical
breakdown on a liability-only policy, scored 0.472 (`medium`) because its declared amount differs from
the estimate. It would have been escalated for fraud although nobody was ever going to pay it. We
separated *assessability* from the *score*, so an incomplete file reports `unknown`. We also gated
every money-related rule on there being cover, which brought CLM-SYN-004 back to the base rate. The
contradiction is still recorded and visible; it just no longer inflates the risk of a refused claim.

**Keeping the arbiter blind while giving it what it needs.** The arbiter must see the deductible and
the documented amount, but not the files. We projected the policy into the EvidenceStore as citable
evidence (`ev-policy-deductible`, `ev-policy-coverage-status`), so the arbiter can cite them without a
back channel to the files.

**A held-out set that caught real bugs.** Four supplied cases cannot show that rules generalise, so
we wrote eight more from the contract wording and committed their expected results **before** the
first run. The blind run scored 6/8 fully correct and exposed two bugs we would never have seen on
the supplied cases:
- a theft claim was declared *covered* under the collision clause, although the wording sets no
  conditions for theft;
- an incident before the policy start fed the fraud score as a contradiction.

Both are fixed and guarded by tests. We report the blind 75% as the honest figure.

**The starter kit's demo file did not match its own dataset.** `sample-claim/claim.json` omits the
event type and references a policy that `policies.json` does not contain. Instead of editing the
kit's files, we added a documented inference for the type and a fallback that builds the policy from
the claim's own summary.

**Choosing not to train on VehiDE.** With two days, we judged a complete, measured and traceable
chain worth more than a partly integrated detector. We built the analyzer seam so that a trained
detector can be dropped in without changing anything downstream.

### 7.2 Engineering difficulties

**Integrating two codebases written in parallel.** The backend (Java) and the AI service (Python)
were developed side by side and merged late. The answer was a written contract, `JAVA_HANDOFF.md`
plus the JSON schemas and examples in `contracts/`, and a backend test that serves the AI service's
own published example answers. Measured against the real service on the 12 cases: 548 requests, all
HTTP 200, 79 agreements and 2 disagreements. Both disagreements are one genuine difference of
interpretation: the service accepts a repair estimate without a photo as enough evidence under
C-03, while the backend requires a photo. We kept the backend's reading and record the difference.

**Running a vision model on a CPU-only virtual machine.** Switching the vision model on surfaced a
chain of problems, each found in the logs:

| Problem | Symptom | Cause | Fix |
| --- | --- | --- | --- |
| Startup flood | Claims took an hour; model requests timed out after 5 minutes | The backend replays its claim journal at startup, so with vision on, every earlier photo went back through the model, queued behind one-at-a-time inference | `VERICLAIM_STORE_DIR=none` when testing the vision model; documented in the README |
| Slow image reading | About 150 s per photo before the model wrote anything | A 768 px photo is about 1 070 input tokens, read at 7 tokens/s on 4 threads | `OLLAMA_NUM_THREAD=12` and `MAX_IMAGE_DIMENSION=512`: about 15–60 s per photo |
| Looping model | `model_output_truncated` on the heavily damaged Nissan photo, even with the answer limit doubled to 1 536 tokens | At temperature 0 the 2B model repeated `front_left_fender` until the limit | `repeat_penalty=1.15` (new `OLLAMA_REPEAT_PENALTY` setting): a correct answer in 14 s |
| Memory | The VM froze at 279 MB free with swap full | Backend, AI service, model and desktop together on 10 GB | More RAM for the VM; one model loaded at a time |
| Disk | A 6 GB model would not fit | 2.4 GB free | Unpacked only the CPU libraries from the Ollama release (79 MB instead of about 4 GB with GPU libraries) |
| Larger model | The VM went down twice while loading `qwen2.5vl:7b` | Not enough memory for a 7B model plus the stack | Stayed with the 2B model; the 7B setup is documented for a stronger machine |
| Model name hard-coded | Switching models turned vision off | `run-all.sh` checked for one fixed model name | `run-all.sh` now reads `VISION_MODEL` from `ai-service/.env.local` |

Installing Ollama without root, as we did on the VM:

```bash
mkdir -p ai-service/.cache/ollama
curl -fL https://github.com/ollama/ollama/releases/download/v0.40.18/ollama-linux-amd64.tar.zst \
  | zstd -dc | tar -x -C ai-service/.cache/ollama \
      --exclude='lib/ollama/cuda*' --exclude='lib/ollama/rocm*' \
      --exclude='lib/ollama/vulkan*' --exclude='lib/ollama/mlx*'
```

`run-all.sh` and `scripts/run_local.py` find this binary automatically. They bind it to localhost,
store models under `ai-service/.cache/ollama-models`, and load at most one model.

**Testing a vision model without real photos.** The supplied datasets only contain SVG drawings,
which cannot tell whether a model sees damage. VehiDE is 2.35 GB and did not fit on the VM. We built
`data/real-test/`: four claims around openly licensed Wikimedia Commons photographs, with the photos
downloaded by a script rather than committed. Two of the claims are deliberately inflated.

---

## 8. Testing and evaluation

### 8.1 Test suites

```bash
cd backend && mvn test                       # 73 tests
cd ai-service && .venv/bin/python -m pytest  # 94 passed, 5 skipped without Tesseract
```

| Backend suite | Tests | Covers |
| --- | ---: | --- |
| `SyntheticCasesTest` | 8 | The four supplied cases, citations, routing, fraud performance |
| `HoldoutAndSensitivityTest` | 4 | Held-out set scored apart, theft to a person, out-of-period not a fraud signal, silent sweep |
| `PerturbationTest` | 7 | Missing file, invalid input, unsupported type, unreadable image, photo with no vision model, unknown policy, out-of-period |
| `ExtractionAndCitationTest` | 14 | Amount formats, id rules, the citation guard, type inference |
| `ExtractionAccuracyTest` | 1 | Field-level exact match on 28 fields |
| `ai/SvgGeometryDamageAnalyzerTest` | 6 | Damage ratio, colour discrimination, area maths, not fooled by file names |
| `ai/VisionServiceDamageAnalyzerTest` | 9 | Mapping the AI service's answers: worst severity, no damage, "cannot tell", unknown severities, confidence, off by default |
| `BlindArbiterIsolationTest` | 2 | The decision survives deleting every attachment |
| `AiServiceIntegrationTest` | 2 | Backend against a stand-in serving the AI service's published answers |
| `AiServiceUnreachableTest` | 1 | AI service configured but down: decisions unchanged, outage traced |
| `orchestration/AiServiceCrossCheckTest` | 3 | Clause vocabulary translation, no server path sent, transient answers not cached |
| `ApiSmokeTest` | 9 | Every endpoint, exact JSON field names, reviewer-token refusals, client errors kept as 4xx |
| `PortalEndpointsTest` | 3 | Catalog, attachments served inert, undeclared files refused |
| `ClaimJournalTest` | 2 | Journal survives a restart, torn last line skipped, off switch |
| `DemoClaimTest` | 1 | The three-image demo claim end to end |
| `agents/UnwitnessedMarkerTest` | 1 | Markers match whole words only |

The AI service's tests cover form and document parsing (including generated PDFs and OCR on scans),
image preprocessing, each provider's transport against mocked HTTP, the vision guards, clause
retrieval and citation checks, and the shared schemas.

### 8.2 Measured results

All produced by `POST /api/evaluation/run`, with the backend alone (`--no-ai`), and committed in
`results/evaluation-report.json`.

| | Supplied cases (4) | Held-out cases (8) |
| --- | --- | --- |
| Fully correct (decision, route, risk, citations) | 4/4 | 6/8 on the first, blind run; 8/8 after the fixes |
| Routing accuracy | 100% | 100% from the first run |
| Citations resolving to real evidence | 100% (25/25) | 100% |
| Decisions without a valid citation | 0 | 0 |
| Human-review rate (human or fraud review) | 50% | 50% |
| Fraud precision / recall / F1 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |

Field-level extraction is 28/28 exact on the supplied cases. Mean latency is 31 ms per claim
(99 ms for the first claim after start-up, 4–14 ms after that). The cost is about €0.0004 per claim,
fully local.

**Sensitivity.** The fraud weights are set by hand, not learned (there is no labelled data). The
evaluation re-runs all 12 cases with each weight ×0.75 and ×1.25 and each threshold ±0.05, one at a
time: 0 of 18 changes move any decision, route or risk band.

### 8.3 The AI service's own evaluation

`python -m scripts.evaluate_agents` scores the AI service's extraction on the supplied claims and
the demo: 27/27 annotated fields exact (amounts, dates, vehicle parts), clause retrieval recall 1.0,
citation validity 1.0, no schema errors. Without a model, all 6 image attempts abstain, which is the
expected and safe behaviour.

### 8.4 Real photographs and the vision model

Four claims in `data/real-test/` around real photos, run through the full stack with
`qwen3-vl:2b-instruct-q4_K_M` on CPU (12 threads, 512 px images, repeat penalty 1.15). Each claim took
about 100 s.

| Claim | The photo really shows | Claimed | The model saw | Outcome | |
| --- | --- | --- | --- | --- | --- |
| REAL-001 Nissan | Front left crushed | €6 800 | Front left wing and door, severe | Covered, €6 500 | correct |
| REAL-002 RAV4 | Dented hood, shattered windscreen | €3 400 | Windscreen and front left wing, moderate | Covered, €3 000 | correct |
| REAL-003 BMW | Only the right mirror broken | €7 600 for four parts | Right mirror, **severe** | Covered, **€7 300** | wrong |
| REAL-004 Camry | No damage | €4 800 | Wheel and boot, minor (invented) | Fraud review | flagged for the wrong reason |

What this shows:

- **The pipeline works with a real model.** Photos reach the model, observations become evidence,
  and a failed observation becomes a human review. Before the repeat penalty, REAL-001 failed
  exactly that way, safely.
- **The cross-checks are worth more than the model.** REAL-004 was caught because the estimate's
  repair zone did not match where the model placed the damage.
- **A 2B model cannot judge severity.** It called a broken mirror `severe`, which disables the
  severity-versus-amount check (section 4.5), and an inflated claim was paid automatically. It also
  invented damage on an undamaged car.
- **Four photos show a direction, not a rate.** A trustworthy figure needs 20–30 labelled photos.

Our conclusion for the prototype: the vision model's observation is useful evidence, but it should
not be the only basis for an automatic payout.

---

## 9. API reference

Backend, port 8080. JSON is `snake_case` throughout. Swagger UI: `/swagger-ui.html`.

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/claims` | Submit a claim file and run the pipeline |
| `GET` | `/api/claims` | List processed claims |
| `GET` | `/api/claims/{id}` | Full record: intake, evidence, decision, trace |
| `GET` | `/api/claims/{id}/decision` | The decision only |
| `GET` | `/api/claims/{id}/evidence-store` | The EvidenceStore, the arbiter's only input |
| `GET` | `/api/claims/{id}/trace` | Step-by-step trace with timings |
| `GET` | `/api/claims/{id}/attachments/{n}` | Attachment `n`, served inert |
| `POST` | `/api/claims/synthetic/{id}/run` | Run one supplied case |
| `POST` | `/api/claims/synthetic/run-all` | Run all four supplied cases |
| `POST` | `/api/claims/sample/run` | Run the starter kit's demo claim |
| `GET` | `/api/review/queue` | Human-review queue, highest fraud score first |
| `POST` | `/api/review/{id}` | Record a reviewer's verdict **(reviewer token)** |
| `GET` | `/api/review/agreement` | Machine/reviewer agreement rate |
| `GET` | `/api/metrics` | Latency, routing, per-agent failures, citations, cost |
| `POST` | `/api/metrics/reset` | Reset the live counters **(reviewer token)** |
| `GET` | `/api/fraud/rules` | The fraud rule book with weights |
| `GET` | `/api/contract/clauses` | The clauses parsed from the policy wording |
| `GET` | `/api/system` | Active agents, analyzer, schema and contract in use |
| `POST` | `/api/evaluation/run` | The measured evaluation; writes `results/` unless `write_artefacts=false` (writing needs the reviewer token) |
| `GET` | `/api/catalog/policies` | The synthetic policies |
| `GET` | `/api/catalog/cases` | The four supplied cases with expected results |
| `GET` | `/api/catalog/attachments` | Sample attachments a what-if claim may reference |

A claim body, as in `data/real-test/claims.json`. Attachment paths are relative to
`data/synthetic-dataset/` and may not leave `data/`:

```json
{
  "claim_id": "CLM-REAL-002",
  "policy_id": "POL-HOLD-001",
  "declared_at": "2026-11-24T08:30:00Z",
  "incident": { "date": "2026-11-23", "type": "collision",
                "description": "Hit a deer on a rural road at dusk; hood dented and windscreen shattered." },
  "estimated_amount_eur": 3400,
  "attachments": ["../real-test/deer-front-rav4.jpg", "../real-test/DEV-REAL-002.txt"],
  "reported_by": "policyholder"
}
```

The AI service's endpoints are described in [section 5](#5-the-ai-service), with interactive docs at
http://localhost:8000/docs and the OpenAPI file in `contracts/ai-service-openapi.json`.

---

## 10. Configuration reference

### Backend

Defaults live in `backend/src/main/resources/application.yml` under `vericlaim`, so the report can
state the exact configuration a measurement was taken under.

| Property (environment variable) | Default | Meaning |
| --- | --- | --- |
| `fraud.base-rate` | `0.12` | Portfolio prior; a clean file scores this, never zero |
| `fraud.medium-threshold` / `high-threshold` | `0.35` / `0.65` | Risk bands; `high` goes to fraud review |
| `fraud.amount-mismatch-tolerance` | `0.20` | Declared-versus-documented gap that counts |
| `fraud.minor-ceiling-eur` / `moderate-ceiling-eur` | `1500` / `4000` | Amount a minor or moderate damage explains |
| `fraud.weights.<RULE_ID>` | see the yml | Weight of each rule |
| `fraud.unwitnessed-markers` | see the yml | Whole-word markers of an unwitnessed incident |
| `decision.min-automatic-confidence` | `0.70` | Below this, a person decides |
| `decision.agent-retries` | `1` | Retries per failing agent |
| `decision.max-regenerations` | `1` | Attempts at a valid, fully cited decision |
| `ai.vision-service-url` (`VERICLAIM_AI_SERVICE_URL`) | blank | The AI service; blank keeps everything local |
| `ai.vision-service-timeout-ms` (`VERICLAIM_AI_SERVICE_TIMEOUT_MS`) | `330000` | Per request; the local model may take minutes |
| `ai.damage-analyzer-url` (`VERICLAIM_DAMAGE_ANALYZER_URL`) | blank | The older plain HTTP image analyzer |
| `ai.llm-url`, `ai.llm-model` (`VERICLAIM_LLM_URL`, `VERICLAIM_LLM_MODEL`) | blank | Optional letter rewriting; the key comes from `LLM_API_KEY` |
| `store.dir` (`VERICLAIM_STORE_DIR`) | `var` | Claim and review journal; `none` = memory only |
| `security.reviewer-token` (`VERICLAIM_REVIEWER_TOKEN`) | blank: random, logged once | Token for writing actions |
| `SERVER_PORT` | `8080` | HTTP port |

### AI service

Read from the environment or `ai-service/.env`; the local model profile is
`ai-service/.env.local` (copy `local-model.env.example`).

| Variable | Local profile | Meaning |
| --- | --- | --- |
| `AI_PROVIDER` | `ollama` | `none`, `ollama`, `gemini` or `openai` |
| `LLM_MODEL`, `VISION_MODEL` | `qwen3-vl:2b-instruct-q4_K_M` | One multimodal model for both, to load only one |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | |
| `OLLAMA_NUM_THREAD` | `4` (we used 12) | CPU threads per request |
| `OLLAMA_NUM_CTX` / `OLLAMA_NUM_PREDICT` | `4096` / `768` | Context and answer limit |
| `OLLAMA_TEMPERATURE` | `0` | Deterministic sampling |
| `OLLAMA_REPEAT_PENALTY` | `1.15` | Stops the small model looping |
| `MAX_IMAGE_DIMENSION` | `768` (we used 512) | Longest image side sent to the model |
| `REQUEST_TIMEOUT_SECONDS` | `300` | Per model call |
| `MAX_RETRIES` | `0` | Model retries |
| `LLM_API_KEY`, `GEMINI_API_KEY` | unset | Only for hosted providers; never logged |

---

## 11. Limitations and future work

**Limitations**

- The vision model is a general 2B vision-language model, not a damage detector. It cannot judge
  severity reliably and sometimes invents damage. Its accuracy has been measured on four photos only.
- The severity-to-amount ceilings (€1 500 minor, €4 000 moderate) are coarse assumptions, and a
  `severe` observation disables the check entirely.
- The repair-zone check asks whether the estimate and the photo overlap, not whether the estimate
  lists more parts than the photo shows.
- Twelve synthetic cases cannot support real fraud statistics, and the held-out set stopped being
  blind once it found two bugs.
- The fraud weights are expert-set. The sensitivity sweep shows the outcomes do not hinge on them,
  which is not the same as showing they are right.
- Clause retrieval is lexical; a new clause is ranked but not decisive until a predicate is written
  for it.
- Unwitnessed-incident detection is keyword-based, which is why it carries the lowest weight.
- Persistence is a journal replayed at startup, fine for one instance but not for several.
- One shared reviewer token, not user accounts.
- The SVG analyzer approximates curves by their endpoints.

**Future work, in order of value**

1. Do not pay automatically when a photo is the only evidence of severity: if the estimate lists more
   parts than the photo shows, or the amount is above a threshold, send the claim to a person. This
   alone would have caught REAL-003.
2. Compare part counts between the estimate and the photos, not just overlap.
3. Grow the real-photo set to 20–30 labelled images, and add it to the evaluation as its own dataset.
4. Serve a damage detector trained on VehiDE behind the same analyzer seam, or a larger
   vision-language model on adequate hardware, and compare it with the 2B model on that set.
5. Learn the fraud weights from labelled history and calibrate the score as a probability.
6. Per-reviewer accounts, and machine/reviewer agreement tracked over time.
