"""Launch local components without downloading models or changing system services."""

import argparse
import os
import shutil
import sys
from pathlib import Path

from dotenv import dotenv_values

from app.config import SERVICE_ROOT


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("component", choices=["ollama", "api"])
    parser.add_argument("--port", type=int, default=8000, help="FastAPI port")
    args = parser.parse_args()
    env = dict(os.environ)
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    os.chdir(SERVICE_ROOT)
    if args.component == "ollama":
        binary = SERVICE_ROOT / ".cache/ollama/bin/ollama"
        command = str(binary) if binary.is_file() else shutil.which("ollama")
        if not command:
            raise SystemExit("Ollama is not installed; follow LOCAL_MODELS.md.")
        env.update(
            {
                "OLLAMA_HOST": "127.0.0.1:11434",
                "OLLAMA_NO_CLOUD": "1",
                "OLLAMA_MODELS": str(SERVICE_ROOT / ".cache/ollama-models"),
                "OLLAMA_MAX_LOADED_MODELS": "1",
                "OLLAMA_NUM_PARALLEL": "1",
                "OLLAMA_MAX_QUEUE": "4",
                "OLLAMA_CONTEXT_LENGTH": "4096",
            }
        )
        os.execve(command, [command, "serve"], env)
    profile = SERVICE_ROOT / ".env.local"
    if not profile.is_file():
        raise SystemExit("Create .env.local from local-model.env.example first.")
    env.update({key: value for key, value in dotenv_values(profile).items() if value is not None})
    if env.get("AI_PROVIDER") != "ollama":
        raise SystemExit("The local launcher requires AI_PROVIDER=ollama.")
    os.execve(
        sys.executable,
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(args.port),
            "--no-access-log",
        ],
        env,
    )


if __name__ == "__main__":
    main()
