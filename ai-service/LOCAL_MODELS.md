# Local CPU model setup

The service already supports Ollama through its provider abstraction. The local profile uses the same
quantized multimodal model for text generation and image observations, avoiding two loaded models.
The model remains a general vision-language model, not a vehicle-damage classifier trained on VehiDE.

Inspected environment: Ubuntu 24.04 x86_64, Intel Core 5 120U, 12 logical CPU threads, 7.6 GiB RAM,
about 5 GiB initially available. No NVIDIA runtime was detected. CPU inference speed and actual visual
accuracy are recorded in [LOCAL_MODEL_TEST_REPORT.md](LOCAL_MODEL_TEST_REPORT.md); a small parameter
count does not guarantee reliable damage observations. During live testing, available memory fell below
1 GiB and swap was used. Run model requests sequentially and close unnecessary applications yourself.

## Installation performed

Python runtime, test, image-processing, PDF and optional Gemini SDK dependencies are present in
`.venv`; `pip check` reports no broken requirements. Tesseract 5.3.4, Leptonica, archive/GIF libraries,
and English/French/orientation language data were installed into `.cache/native` from Ubuntu packages.
System sudo requires a password, so no system packages or sudo policy were changed.

A wrapper at `.venv/bin/tesseract` configures the local library and language paths. Activate the virtualenv
before starting the service or running tests. To repeat this Ubuntu-specific fallback installation:

```bash
cd ai-service
source .venv/bin/activate
python -m scripts.install_local_ocr
tesseract --version
tesseract --list-langs
pytest tests/unit/test_native_ocr.py -q
```

The fallback needs network access to Ubuntu repositories and existing base system libraries. Its exact
package versions are recorded in ignored `.cache/native/installation.json`. If system Tesseract is
installed normally, the fallback is unnecessary. Docker remains optional and is not installed.

## Model choice and download

Recommended starting candidate: **`qwen3-vl:2b-instruct-q4_K_M`**, a roughly **1.9 GB** quantized model
supporting both text and image inputs. Use the explicit instruct tag; the family default can select a
thinking model or a larger model. Its download size is not its total runtime RAM requirement.

Sources checked for this setup:

- [Ollama Qwen3-VL model tags and sizes](https://ollama.com/library/qwen3-vl/tags)
- [Qwen3-VL instruct variant and minimum runtime](https://ollama.com/library/qwen3-vl:2b-instruct)
- [Ollama Linux installation](https://docs.ollama.com/linux)
- [Ollama memory/concurrency and local-only configuration](https://docs.ollama.com/faq)
- [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs)

Ollama's model page specifies version 0.12.7 or newer. Use a current official runtime supporting this
model. Installation and model downloads are separate from running the service; no endpoint auto-pulls
weights. The user has installed Ollama and this model; no additional download is needed on this machine.

If Ollama is already working, keep that server running and skip the server and download steps below.
Do not start a second server or switch model directories. Verify with `ollama list`.
On a fresh setup without a running server, start a local-only server in terminal 1:

```bash
cd ai-service
source .venv/bin/activate
python -m scripts.run_local ollama
```

The launcher uses a system `ollama` executable or `.cache/ollama/bin/ollama`, binds to localhost,
disables cloud features, stores models under `.cache/ollama-models`, loads at most one model,
processes one model request at a time and bounds the server queue. It never modifies system services.

In another terminal, explicitly download the approved model:

```bash
ollama pull qwen3-vl:2b-instruct-q4_K_M
ollama list
```

If Ollama is workspace-local, use `.cache/ollama/bin/ollama` in place of `ollama`. The CLI connects to
the running localhost server; the server controls the model storage directory. Do not install a second
server against another model directory inadvertently.

## Connect FastAPI

A local `.env.local` was prepared from `local-model.env.example`, without replacing any `.env`.
For a fresh checkout:

```bash
cp local-model.env.example .env.local
```

Key profile values:

```env
AI_PROVIDER=ollama
OLLAMA_BASE_URL=http://127.0.0.1:11434
LLM_MODEL=qwen3-vl:2b-instruct-q4_K_M
VISION_MODEL=qwen3-vl:2b-instruct-q4_K_M
OLLAMA_NUM_CTX=4096
OLLAMA_NUM_PREDICT=768
OLLAMA_NUM_THREAD=4
OLLAMA_TEMPERATURE=0
OLLAMA_REPEAT_PENALTY=1.15
OLLAMA_KEEP_ALIVE=5m
REQUEST_TIMEOUT_SECONDS=300
MAX_RETRIES=0
MAX_IMAGE_DIMENSION=768
EMBEDDING_MODEL=
```

Start FastAPI in terminal 2:

```bash
cd ai-service
source .venv/bin/activate
python -m scripts.run_local api
```

This launcher explicitly reads `.env.local`. Plain `uvicorn app.main:app` reads `.env`, so it will not
automatically use the separate local profile. The default service remains `AI_PROVIDER=none`.

Java calls the same endpoints and consumes the same AgentResult/Evidence schema regardless of provider.
Only Python configuration changes. Text/document fallback calls use `LLM_MODEL`; independent image
observations use `VISION_MODEL`. Form extraction, OCR and the supplied contract predicates stay
local and deterministic. Embeddings are optional; all clauses are still retrieved without them.

`OLLAMA_REPEAT_PENALTY` keeps the 2B model from repeating one damaged part until `OLLAMA_NUM_PREDICT`
truncates its answer, which happened at temperature 0 on a heavily damaged photo. On a slow CPU,
raise `OLLAMA_NUM_THREAD` and lower `MAX_IMAGE_DIMENSION` (512 roughly halves the image tokens).

The 4,096-token context is a memory budget, not capacity for arbitrary large documents. Small local
models need short inputs; use bounded document excerpts for experiments and do not treat truncated or
unsupported answers as reliable evidence. Temperature zero reduces sampling variability, not model error.

## Image classification / observations

```bash
curl -X POST http://127.0.0.1:8000/extract/image \
  -F claim_id=CLM-LOCAL-001 -F attachment_id=att-001 \
  -F file=@../data/sample-claim/damage-left-side.svg
```

A successful actual model call adds `vehicle_damage` beside `image_metadata`. Check `status`, `errors`,
`damage_detected`, normalized parts and uncertainties. `damage_detected=null` means indeterminate,
not no damage. This is structured visual observation; no trained detector or bounding boxes are implied.
`/health` reports configuration, not a live model probe; it can say configured even if weights are absent.
Explicit contradictory model statements and truncated responses produce partial results with metadata.
The contradiction guard catches a narrow set of global English/French statements, not every possible
semantic inconsistency. Human review remains necessary; do not treat model confidence as calibrated.

## Answering questions locally

A separate, read-only **contract QA demonstration** is provided:

```bash
python -m scripts.ask_local "How is the deductible applied?"
```

It retrieves the supplied synthetic clauses, sends them to the local model, and validates that every
returned citation refers to an existing clause and an exact quote. It refuses non-Ollama configuration.
It does not create evidence, change claims, decide coverage or replace Java arbitration. Quotation
existence is checked; semantic correctness still needs review. It is a CLI demonstration, not a new
production chatbot endpoint. Direct free-form local chat is also possible with `ollama run MODEL`,
but those answers must never automatically become authoritative EvidenceStore facts.

## Verification and evaluation

```bash
python -m scripts.verify
python -m scripts.test_local_provider
python -m scripts.evaluate_agents --real-model --env-file .env.local --output evaluation/results-local
```

`verify` deliberately disables providers for reproducible automated tests; native OCR tests run if the
virtualenv is activated. Real-model evaluation is explicit, slower, and separate. It uses only the
organizer's synthetic data and records failures, token usage, time, costs and observed mistakes. A
successful JSON response does not establish visual accuracy, especially for synthetic illustrations.
`test_local_provider` performs three citation-checked contract QA checks (English, French, and an
unanswerable numeric question) plus two bilingual document model-fallback checks. It saves outputs
even when a check fails and exits nonzero on a failed check. Run live commands sequentially.
The image evaluator reports all six labeled attempts, abstentions, coverage and the three unique image
sources. Precision/recall on answered predictions alone must always be read alongside coverage.

No API keys or paid provider calls are needed for Ollama. The reported API cost is zero; CPU time,
electricity and memory use are not zero. Keep models/cache directories out of Git. Do not enable
multiple loaded models or parallel inference on this machine until memory use has been measured.
