"""Local delivery checks. Explicit no-provider mode; runs no paid model or network tests."""

import os
import subprocess
import sys
import time

import httpx

from app.config import SERVICE_ROOT


def main():
    env = {
        **os.environ,
        "AI_PROVIDER": "none",
        "LLM_MODEL": "",
        "VISION_MODEL": "",
        "EMBEDDING_MODEL": "",
        "PATH": os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", ""),
    }

    def run(*args):
        subprocess.run([sys.executable, *args], cwd=SERVICE_ROOT, env=env, check=True)

    run("-m", "pytest", "-q", "--cov=app", "--cov-report=term-missing")
    run("-m", "ruff", "check", "app", "tests", "evaluation", "scripts")
    run("-m", "ruff", "format", "--check", "app", "tests", "evaluation", "scripts")
    run("-m", "scripts.build_contract_index")
    run("-m", "scripts.export_contracts")
    run("-m", "scripts.validate_contracts")
    run("-m", "scripts.evaluate_agents")
    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8765",
            "--no-access-log",
        ],
        cwd=SERVICE_ROOT,
        env=env,
    )
    try:
        with httpx.Client(timeout=1, trust_env=False) as client:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("Uvicorn exited before readiness")
                try:
                    if client.get("http://127.0.0.1:8765/health").is_success:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.1)
            else:
                raise RuntimeError("Uvicorn readiness timeout")
        run("-m", "scripts.smoke_test", "--base-url", "http://127.0.0.1:8765")
    finally:
        server.terminate()
        server.wait(timeout=10)
    print("All delivery checks completed successfully.")


if __name__ == "__main__":
    main()
