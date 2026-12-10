#!/usr/bin/env bash
# Starts the whole VeriClaim platform on one machine (Linux / WSL / macOS):
#   1. Ollama + the vision model, if installed       (optional, port 11434)
#   2. the Python AI service, ai-service/             (port AI_PORT, default 8000)
#   3. the Java backend, which also serves the portal (port BACKEND_PORT, default 8080)
# and connects the backend to the AI service. Ctrl+C stops everything it started.
#
# Usage:   ./run-all.sh                 everything, vision model included if Ollama has it
#          ./run-all.sh --no-vision     AI service without the vision model
#          ./run-all.sh --no-ai         backend alone, AI off (the measured configuration)
# Settings (environment variables, all optional):
#   AI_PORT=8000  BACKEND_PORT=8080  VERICLAIM_REVIEWER_TOKEN=demo-token-123
#   AI_HOST=127.0.0.1   use 0.0.0.0 to let a backend on another machine reach the AI service
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AI_DIR="$ROOT/ai-service"
LOGS="$ROOT/logs"
AI_PORT="${AI_PORT:-8000}"
AI_HOST="${AI_HOST:-127.0.0.1}"
BACKEND_PORT="${BACKEND_PORT:-8080}"
TOKEN="${VERICLAIM_REVIEWER_TOKEN:-demo-token-123}"
MODEL="qwen3-vl:2b-instruct-q4_K_M"
# The local profile names the vision model actually in use; follow it so a model switch needs one edit.
if [[ -f "$AI_DIR/.env.local" ]]; then
  LOCAL_MODEL="$(sed -n 's/^VISION_MODEL=//p' "$AI_DIR/.env.local" | tail -n 1)"
  [[ -n "$LOCAL_MODEL" ]] && MODEL="$LOCAL_MODEL"
fi
OLLAMA_URL="http://127.0.0.1:11434"

USE_AI=1
USE_VISION=1
for arg in "$@"; do
  case "$arg" in
    --no-ai) USE_AI=0; USE_VISION=0 ;;
    --no-vision) USE_VISION=0 ;;
    -h|--help) sed -n 2,13p "$0"; exit 0 ;;
    *) echo "Unknown option: $arg (try --help)"; exit 2 ;;
  esac
done

say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[!]\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m[x]\033[0m %s\n' "$*"; exit 1; }

PIDS=()
cleanup() {
  trap - EXIT INT TERM
  if ((${#PIDS[@]})); then
    say "Stopping everything this script started..."
    for pid in "${PIDS[@]}"; do kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null; done
    wait 2>/dev/null
    # The JVM takes a few seconds to exit: wait until the ports are free, so a restart works at once.
    for ((i = 0; i < 20; i++)); do
      port_in_use "$BACKEND_PORT" || { ((USE_AI)) && port_in_use "$AI_PORT"; } || break
      sleep 1
    done
    say "Stopped."
  fi
}
trap cleanup EXIT INT TERM

port_in_use() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

wait_for() { # url seconds name logfile
  local url=$1 secs=$2 name=$3 log=$4
  for ((i = 0; i < secs; i++)); do
    curl -sf "$url" >/dev/null 2>&1 && return 0
    sleep 1
  done
  warn "$name did not answer at $url after ${secs}s. Last lines of $log:"
  tail -n 25 "$log"
  return 1
}

start_bg() { # logfile command... (own process group, so Ctrl+C stops its children too)
  local log=$1; shift
  if command -v setsid >/dev/null; then setsid "$@" >"$log" 2>&1 &
  else "$@" >"$log" 2>&1 & fi
  PIDS+=($!)
}

command -v curl >/dev/null || die "curl is required (sudo apt install curl)."
mkdir -p "$LOGS"

# ---- 0. ports -------------------------------------------------------------------------------
port_in_use "$BACKEND_PORT" && die "Port $BACKEND_PORT is already in use (an old backend?). Stop it, e.g. 'sudo fuser -k $BACKEND_PORT/tcp', or run with BACKEND_PORT=8081."
if ((USE_AI)) && port_in_use "$AI_PORT"; then
  die "Port $AI_PORT is already in use (an old AI service?). Stop it, e.g. 'sudo fuser -k $AI_PORT/tcp', or run with AI_PORT=9090."
fi

# ---- 1. Python AI service --------------------------------------------------------------------
if ((USE_AI)); then
  PY=""
  for candidate in python3.13 python3.12 python3; do
    if command -v "$candidate" >/dev/null &&
       "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)' 2>/dev/null; then
      PY=$candidate; break
    fi
  done
  [[ -n "$PY" ]] || die "The AI service needs Python 3.12 or newer (sudo apt install python3.12 python3.12-venv), or run with --no-ai."

  if [[ ! -x "$AI_DIR/.venv/bin/python" ]]; then
    say "First run: creating ai-service/.venv and installing its dependencies (a few minutes)..."
    "$PY" -m venv "$AI_DIR/.venv" || die "Could not create the virtualenv. On Ubuntu: sudo apt install python3-venv (or python3.12-venv)."
    "$AI_DIR/.venv/bin/python" -m pip install -q --upgrade pip
    "$AI_DIR/.venv/bin/python" -m pip install -q -r "$AI_DIR/requirements.lock" || die "pip install failed; see the error above."
  fi
  "$AI_DIR/.venv/bin/python" -c 'import fastapi, uvicorn' 2>/dev/null ||
    "$AI_DIR/.venv/bin/python" -m pip install -q -r "$AI_DIR/requirements.lock" ||
    die "The AI service's dependencies are missing and could not be installed."

  # ---- 1a. Ollama + vision model (optional) ------------------------------------------------
  if ((USE_VISION)); then
    if ! curl -sf "$OLLAMA_URL/api/version" >/dev/null 2>&1; then
      if command -v ollama >/dev/null || [[ -x "$AI_DIR/.cache/ollama/bin/ollama" ]]; then
        say "Starting Ollama..."
        cd "$AI_DIR" && start_bg "$LOGS/ollama.log" "$AI_DIR/.venv/bin/python" -m scripts.run_local ollama
        cd "$ROOT" || exit 1
        wait_for "$OLLAMA_URL/api/version" 30 "Ollama" "$LOGS/ollama.log" || USE_VISION=0
      else
        warn "Ollama is not installed: images will use the built-in geometry analyzer."
        warn "To enable the vision model: see ai-service/LOCAL_MODELS.md, then 'ollama pull $MODEL'."
        USE_VISION=0
      fi
    fi
    if ((USE_VISION)) && ! curl -sf "$OLLAMA_URL/api/tags" | grep -q "\"$MODEL\""; then
      warn "Ollama is running but the model $MODEL is not installed: 'ollama pull $MODEL'."
      warn "Continuing without the vision model."
      USE_VISION=0
    fi
  fi

  say "Starting the AI service on $AI_HOST:$AI_PORT (vision model: $( ((USE_VISION)) && echo on || echo off))..."
  (
    cd "$AI_DIR" || exit 1
    if ((USE_VISION)); then
      [[ -f .env.local ]] || cp local-model.env.example .env.local
      set -a; . ./.env.local; set +a
    fi
    exec "$AI_DIR/.venv/bin/python" -m uvicorn app.main:app --host "$AI_HOST" --port "$AI_PORT"
  ) >"$LOGS/ai-service.log" 2>&1 &
  PIDS+=($!)
  wait_for "http://127.0.0.1:$AI_PORT/health" 60 "The AI service" "$LOGS/ai-service.log" ||
    die "The AI service did not start. Fix the error above, or run with --no-ai."
fi

# ---- 2. Java backend + portal ----------------------------------------------------------------
command -v java >/dev/null || die "Java 21 is required (sudo apt install openjdk-21-jdk)."
command -v mvn >/dev/null || die "Maven is required (sudo apt install maven)."
say "Starting the backend and portal on port $BACKEND_PORT (the first run downloads dependencies)..."
export VERICLAIM_REVIEWER_TOKEN="$TOKEN" SERVER_PORT="$BACKEND_PORT"
if ((USE_AI)); then export VERICLAIM_AI_SERVICE_URL="http://127.0.0.1:$AI_PORT"; else unset VERICLAIM_AI_SERVICE_URL VERICLAIM_VISION_SERVICE_URL; fi
cd "$ROOT/backend" && start_bg "$LOGS/backend.log" mvn -q spring-boot:run
cd "$ROOT" || exit 1
wait_for "http://127.0.0.1:$BACKEND_PORT/api/system" 240 "The backend" "$LOGS/backend.log" ||
  die "The backend did not start. See $LOGS/backend.log."

# ---- 3. summary ------------------------------------------------------------------------------
echo
say "Everything is running."
echo "    Portal:          http://localhost:$BACKEND_PORT"
echo "    Reviewer token:  $TOKEN"
if ((USE_AI)); then
  echo "    AI service:      http://localhost:$AI_PORT/health   (API docs: /docs)"
  echo "    Vision model:    $( ((USE_VISION)) && echo "on ($MODEL, 8-70 s per image on CPU)" || echo "off (images use the geometry analyzer)")"
  echo "    Check:           portal > System > Configuration shows 'damage-analyzer=ai-service ...';"
  echo "                     open a claim > Pipeline trace shows the 'ai-service-crosscheck' step."
else
  echo "    AI:              off (--no-ai)"
fi
echo "    Logs:            $LOGS/"
echo "    Stop:            Ctrl+C"
echo
wait
