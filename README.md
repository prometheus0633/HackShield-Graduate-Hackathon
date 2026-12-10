# VeriClaim — HackShield E2 Data & AI Challenge

**Squad "2 agents".** VeriClaim takes an automobile insurance claim file and returns a decision a person
can audit: **covered**, **not covered**, or **sent for human review**. Each decision comes with the
evidence it rests on, the contract clauses it applies, an explainable fraud-risk score and a
step-by-step trace.

- **Backend** (Java 21, Spring Boot): validates the claim, runs four specialist agents (form,
  repair document, damage images, policy), builds a schema-validated EvidenceStore, scores fraud,
  reasons over the contract and lets a *blind arbiter* decide from the evidence alone.
- **Portal** (React + TypeScript): claims, decisions, evidence, fraud signals, review queue and live
  metrics. It is served by the backend, so you do not need Node to use it.
- **AI service** (Python, FastAPI): extracts evidence from forms, documents (with OCR) and photos
  (a local vision-language model through Ollama), and gives the backend a second opinion on the
  contract.

The decision pipeline runs **fully offline with no API key**: every figure in the report can be
reproduced on a laptop.

| Document | What it covers |
| --- | --- |
| This README | Installing, running, using and testing the project, step by step |
| [docs/PROJECT_DOCUMENTATION.md](docs/PROJECT_DOCUMENTATION.md) | How the code works, with excerpts; the API; configuration; difficulties we hit |
| [REPORT.md](REPORT.md) and [VeriClaim-Report-2-agents.pdf](VeriClaim-Report-2-agents.pdf) | The submitted report: protocol, measured results, errors, limitations |
| [ai-service/README.md](ai-service/README.md) | The Python service in depth |
| [data/real-test/README.md](data/real-test/README.md) | The real-photo test of the vision model |

---

## Step 1. Install the prerequisites

| Tool | Version | Needed for | Check |
| --- | --- | --- | --- |
| JDK | 21 | Backend (required) | `java -version` |
| Maven | 3.9+ | Backend (required) | `mvn -v` |
| Python | 3.12+ with `venv` | AI service (optional) | `python3 --version` |
| Ollama | 0.12.7+ | Vision model (optional) | `ollama --version` |
| Node.js | 18+ | Only to rebuild the portal | `node -v` |
| curl | any | `run-all.sh` | `curl --version` |

On Ubuntu or Debian:

```bash
sudo apt install openjdk-21-jdk maven python3 python3-venv curl
```

The vision model is optional. Without it, damage illustrations (SVG) are still analysed by the
backend's own geometry analyzer, and photographs are sent to a person instead of being guessed at.
To install it, see [Step 6](#step-6-optional-turn-on-the-vision-model).

**Hardware.** The backend alone runs on anything. With the vision model on CPU, plan for at least
8 GB of RAM (the model takes about 2 GB) and 3 GB of free disk.

## Step 2. Get the code

```bash
git clone https://github.com/prometheus0633/HackShield-Graduate-Hackathon.git
cd HackShield-Graduate-Hackathon
git checkout BRANCH_SQUAD_2_agents
```

## Step 3. Start everything

```bash
./run-all.sh
```

This one command (Linux, WSL or macOS):

1. creates the AI service's Python environment on the first run (a few minutes);
2. starts Ollama and the vision model **if they are installed**, otherwise says so and carries on;
3. starts the AI service on port 8000;
4. starts the backend and the portal on port 8080, already connected to the AI service;
5. prints the portal address and the reviewer token.

When you see `Everything is running.`, open **http://localhost:8080**. Press **Ctrl+C** in the same
terminal to stop everything. Logs go to `logs/`.

| Variant | Command |
| --- | --- |
| Backend and portal only, AI off (the configuration the report's figures come from) | `./run-all.sh --no-ai` |
| AI service without the vision model | `./run-all.sh --no-vision` |
| Do not replay previously processed claims at startup (recommended with the vision model, see [Troubleshooting](#troubleshooting)) | `VERICLAIM_STORE_DIR=none ./run-all.sh` |
| Other ports | `AI_PORT=9090 BACKEND_PORT=8081 ./run-all.sh` |
| Your own reviewer token (default `demo-token-123`) | `VERICLAIM_REVIEWER_TOKEN=... ./run-all.sh` |

<details>
<summary>Starting the backend by hand instead</summary>

```bash
cd backend
mvn spring-boot:run
```

Or as a jar:

```bash
cd backend
mvn -DskipTests package
java -jar target/vericlaim-backend-1.0.0.jar
```

If `VERICLAIM_REVIEWER_TOKEN` is not set, a random token is generated and printed once in the log.
To connect it to an AI service you started yourself, set `VERICLAIM_AI_SERVICE_URL=http://localhost:8000`
first.
</details>

## Step 4. Use the portal

Open http://localhost:8080.

1. **Overview.** Runs the measured evaluation as the page loads: decision, routing and fraud accuracy
   on the 4 supplied cases and the 8 held-out cases, the fraud confusion matrix, and expected versus
   actual for each case.
2. **Claims.** Click **Run the 4 test cases** or **Run demo claim**, then open a claim.
3. **Claim detail.** At the top: the verdict, the payout, a fraud gauge, the confidence and the
   explanation. Every cited id is clickable. The tabs show:
   - **Evidence**: everything the decision was allowed to see, one item per fact, with its
     source and confidence;
   - **Fraud signals**: which rules fired and how much each one moved the score;
   - **Contract clauses**: which clauses apply and why;
   - **Consistency**: contradictions versus mere ambiguities;
   - **Pipeline trace**: every step with its timing, including the AI service's second opinion
     (`ai-service-crosscheck`);
   - **Attachments**: the files themselves, shown inert;
   - **Customer letter** and **Evidence store JSON**.
4. **New claim.** Fill in the form, or click a what-if scenario (inflated amount, missing
   estimate, mechanical breakdown, incident before the policy start, liability-only policy, no
   attachments) and submit it. Each one shows a different branch of the decision logic.
5. **Review queue.** Claims the system would not decide alone. Record a human verdict, using the
   reviewer token from Step 3, and see the agreement rate between the machine and the reviewers.
6. **System.** Live metrics, per-agent failure rates, the fraud rule book, the contract clauses and
   the active configuration. It also shows which image analyzer is in use, for example
   `damage-analyzer=vision-service(...)`.

The same features are available over HTTP. Swagger UI is at
http://localhost:8080/swagger-ui.html, and the endpoints are listed in
[docs/PROJECT_DOCUMENTATION.md](docs/PROJECT_DOCUMENTATION.md#9-api-reference).

## Step 5. Run the tests and reproduce the results

**Backend** (73 tests, including the four supplied cases, the eight held-out cases and the
missing-document, invalid-input and AI-service-down scenarios):

```bash
cd backend
mvn test
```

**AI service** (94 tests, plus 5 more when Tesseract OCR is installed):

```bash
cd ai-service
.venv/bin/python -m pip install -r requirements-dev.lock
.venv/bin/python -m pytest -q
```

**Measured results.** With the backend running, this re-runs the evaluation and writes the decisions,
EvidenceStores, letters and `evaluation-report.json` into `results/`:

```bash
curl -X POST "http://localhost:8080/api/evaluation/run?write_artefacts=true" \
     -H "X-Reviewer-Token: demo-token-123"
```

Use `?write_artefacts=false` to only look at the numbers. The committed `results/` were produced with
`./run-all.sh --no-ai`.

**Field-level extraction accuracy of the AI service:**

```bash
cd ai-service
.venv/bin/python -m scripts.evaluate_agents --output /tmp/agent-eval
```

## Step 6 (optional). Turn on the vision model

1. Install Ollama from https://ollama.com (with root access: `curl -fsSL https://ollama.com/install.sh | sh`).
   `run-all.sh` also finds an Ollama unpacked without root under `ai-service/.cache/ollama/`; see
   [docs/PROJECT_DOCUMENTATION.md](docs/PROJECT_DOCUMENTATION.md#7-difficulties-and-how-we-solved-them).
2. Download the model (1.9 GB):

   ```bash
   ollama pull qwen3-vl:2b-instruct-q4_K_M
   ```

3. Create the local model settings (git ignores this file):

   ```bash
   cp ai-service/local-model.env.example ai-service/.env.local
   ```

   Set `OLLAMA_NUM_THREAD` to about the number of CPU cores you can spare. On a slow CPU, lower
   `MAX_IMAGE_DIMENSION` to `512`: fewer image tokens, much faster answers.
4. Start the stack: `VERICLAIM_STORE_DIR=none ./run-all.sh`. The summary should say
   `Vision model: on (qwen3-vl:2b-instruct-q4_K_M ...)`.

Each photo then takes 15–60 s on a recent CPU. To use another model, change `LLM_MODEL` and
`VISION_MODEL` in `ai-service/.env.local`, and `run-all.sh` follows.

## Step 7 (optional). Test the vision model on real photos

The supplied datasets only contain drawings, so we built four claims around real photographs.
Two of them are deliberately inflated:

```bash
./data/real-test/fetch-photos.sh
```

Then follow [data/real-test/README.md](data/real-test/README.md). With the 2B model, 2 of the 4 were
judged correctly. The model sees damage on clearly damaged cars, but it called a broken mirror
"severe" and saw minor damage on an undamaged car. Our conclusion: its observations are a second
opinion, not something to pay out on.

---

## Results at a glance

Backend alone, `./run-all.sh --no-ai`. Full figures: [REPORT.md](REPORT.md) and
[results/evaluation-report.json](results/evaluation-report.json).

| Case | Expected | Produced | Route | Fraud risk |
| --- | --- | --- | --- | --- |
| CLM-SYN-001 | covered | **covered**, €1 550 | automatic | low (0.12) |
| CLM-SYN-002 | undetermined | **undetermined** | human_review | unknown |
| CLM-SYN-003 | undetermined | **undetermined** | fraud_review | high (0.856) |
| CLM-SYN-004 | not_covered | **not_covered** | automatic | low (0.12) |

| Metric | Supplied cases (4) | Held-out cases (8) |
| --- | --- | --- |
| Decision accuracy | 100% | 87.5% on the first, blind run, then 100% after the two bugs it found were fixed |
| Routing accuracy | 100% | 100% |
| Decisions citing evidence that does not exist | 0 | 0 |
| Human-review rate (human or fraud review) | 50% | 50% |
| Fraud precision / recall | 1.00 / 1.00 | 1.00 / 1.00 |
| Processing time | 31 ms per claim on average, AI off | |
| Estimated cost | €0.0004 per claim, fully local | |

These are small synthetic sets, so they show that the logic does what the contract says, not that it
generalises. The report discusses this in detail.

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `Port 8080 is already in use` | An earlier backend is still running. Stop it, or use `BACKEND_PORT=8081`. Same for 8000 and `AI_PORT`. |
| Claims take minutes and the AI service log shows timeouts after a restart | Processed claims are journaled in `backend/var/` and replayed at startup, so with vision on every earlier photo goes back through the model. Start with `VERICLAIM_STORE_DIR=none`. The journal itself is not touched. |
| Each photo takes several minutes | The model is using too few threads or too large an image. Raise `OLLAMA_NUM_THREAD` and lower `MAX_IMAGE_DIMENSION` in `ai-service/.env.local`. |
| With the vision model on, the Overview page or **Run the 4 test cases** takes several minutes the first time | The supplied drawings go through the model too, one image at a time. Answers are cached, so it is fast afterwards. For instant results, use `./run-all.sh --no-vision`. |
| `model_output_truncated` in `logs/ai-service.log` | The model looped until it hit its answer limit. Keep `OLLAMA_REPEAT_PENALTY=1.15`; raising `OLLAMA_NUM_PREDICT` does not help. |
| The machine freezes or reboots while the model loads | Not enough RAM. A 7B model needs about 6 GB free; the 2B model about 2 GB. |
| `Vision model: off` although Ollama is installed | The model named in `ai-service/.env.local` is not pulled. Run `ollama list`. |
| The portal shows old claims | That is the journal. `VERICLAIM_STORE_DIR=none` starts empty. |

## Repository layout

```text
run-all.sh                  Starts Ollama, the AI service and the backend together
backend/                    Spring Boot 3.4 / Java 21: the decision pipeline and REST API
  src/main/java/.../        intake, agents, ai, evidence, facts, consistency, fraud, contract,
                            arbiter, orchestration, letter, metrics, evaluation, store, api
  src/main/resources/static Built portal, committed so the jar is self-contained
  src/test/java/            73 tests
frontend/                   React 18 + TypeScript + Vite portal (source)
ai-service/                 Python FastAPI evidence-extraction service, 99 tests
data/synthetic-dataset/     Starter kit: the 4 supplied cases, policies and the contract
data/sample-claim/          Starter kit: demo claim with 3 images and a repair estimate
data/holdout-dataset/       Ours: 8 held-out claims, expectations committed before the first run
data/real-test/             Ours: 4 claims around real photos (photos downloaded, not committed)
data/vehide/                Starter kit: VehiDE download instructions (dataset not used)
contracts/                  EvidenceStore schema (starter kit) and the AI service's API contracts
results/                    Generated: decisions, EvidenceStores, letters, evaluation report
docs/                       Project documentation and the original starter-kit README
```

The starter kit's specification files (`BRIEF.md`, `ARCHITECTURE.md`, `EVALUATION.md`,
`DATASETS.md`, `RESULTS_EXPECTATIONS.md`, `SUBMISSION.md`, `EVALUATOR_GUIDE.md`, `COLLABORATION.md`,
`contracts/evidence-store.schema.json` and the supplied data) are unmodified. The original README is
in [docs/STARTER-KIT-README.md](docs/STARTER-KIT-README.md).

## Security and data

- No password, API key or personal data is committed. The reviewer token, any API key and the local
  model settings come from the environment or from git-ignored files (`.env`, `ai-service/.env.local`).
- `demo-token-123` is a demonstration default for local use only. Set your own with
  `VERICLAIM_REVIEWER_TOKEN`.
- The VehiDE dataset and the real test photos are not committed. Their download instructions and
  licences are in `data/vehide/README.md` and `data/real-test/README.md`.
