"""Ubuntu 24.04/x86_64 fallback when sudo is unavailable; modifies only this workspace."""

import json
import platform
import shlex
import subprocess
import sys
from pathlib import Path

from app.config import SERVICE_ROOT

PACKAGES = [
    "tesseract-ocr",
    "libtesseract5",
    "liblept5",
    "libarchive13t64",
    "libgif7",
    "tesseract-ocr-eng",
    "tesseract-ocr-fra",
    "tesseract-ocr-osd",
]


def main():
    if (
        platform.machine() != "x86_64"
        or 'VERSION_ID="24.04"' not in Path("/etc/os-release").read_text()
    ):
        raise SystemExit(
            "This fallback targets Ubuntu 24.04 x86_64. Use system packages elsewhere."
        )
    downloads = SERVICE_ROOT / ".cache/native-downloads"
    native = SERVICE_ROOT / ".cache/native"
    downloads.mkdir(parents=True, exist_ok=True)
    native.mkdir(parents=True, exist_ok=True)
    subprocess.run(["apt-get", "download", *PACKAGES], cwd=downloads, check=True)
    packages = []
    for archive in sorted(downloads.glob("*.deb")):
        subprocess.run(["dpkg-deb", "-x", str(archive), str(native)], check=True)
        packages.append(
            subprocess.check_output(
                ["dpkg-deb", "-f", str(archive), "Package", "Version"], text=True
            ).strip()
        )
    # A virtualenv-local executable makes pytesseract work after normal venv activation.
    wrapper = Path(sys.executable).parent / "tesseract"
    wrapper.write_text(
        "#!/bin/sh\n"
        + "VERICLAIM_NATIVE="
        + shlex.quote(str(native))
        + "\n"
        + 'export LD_LIBRARY_PATH="$VERICLAIM_NATIVE/usr/lib/x86_64-linux-gnu'
        '${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"\n'
        + 'export TESSDATA_PREFIX="$VERICLAIM_NATIVE/usr/share/tesseract-ocr/5/tessdata"\n'
        + 'exec "$VERICLAIM_NATIVE/usr/bin/tesseract" "$@"\n'
    )
    wrapper.chmod(0o755)
    subprocess.run([str(wrapper), "--version"], check=True)
    subprocess.run([str(wrapper), "--list-langs"], check=True)
    (native / "installation.json").write_text(
        json.dumps(
            {
                "platform": platform.platform(),
                "packages": packages,
                "wrapper": str(wrapper),
                "scope": "workspace only; activate the virtualenv before running the service",
            },
            indent=2,
        )
    )
    print("OCR installed locally. Activate:", SERVICE_ROOT / ".venv/bin/activate")
    # Do not alter system paths, sudo policy, shell profiles, or user's global environment.


if __name__ == "__main__":
    main()
