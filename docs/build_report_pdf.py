"""Render REPORT.md as the submitted PDF, VeriClaim-Report-2-agents.pdf.

Needs the `markdown` package (pip install markdown) and Google Chrome or Chromium.
Member names and emails are not in REPORT.md: to submit, fill them in a local copy and pass it:

    python docs/build_report_pdf.py                       # REPORT.md -> VeriClaim-Report-2-agents.pdf
    python docs/build_report_pdf.py my-report.md out.pdf  # a local copy with the team table filled in
"""

import html
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent.parent
TITLE = "VeriClaim — HackShield E2 Graduate Hackathon, Data & AI Challenge — Squad “2 agents”"

CSS = """
@page { size: A4; margin: 16mm 15mm 16mm 15mm; }
body { font-family: "DejaVu Sans", Arial, sans-serif; font-size: 9.6pt; line-height: 1.42; color: #1a1a1a; }
.running { font-size: 8pt; color: #666; border-bottom: 1px solid #ccc; padding-bottom: 4px; margin-bottom: 14px; }
h1 { font-size: 18pt; margin: 0 0 10px; }
h2 { font-size: 13.5pt; margin: 20px 0 8px; border-bottom: 1px solid #ddd; padding-bottom: 3px; break-after: avoid; }
h3 { font-size: 11pt; margin: 14px 0 6px; break-after: avoid; }
p, li { orphans: 3; widows: 3; }
table { border-collapse: collapse; width: 100%; margin: 8px 0 12px; font-size: 8.6pt; break-inside: auto; }
tr { break-inside: avoid; }
th, td { border: 1px solid #cfcfcf; padding: 3px 5px; text-align: left; vertical-align: top; }
th { background: #f1f3f5; }
code { font-family: "DejaVu Sans Mono", monospace; font-size: 8.4pt; background: #f4f4f4; padding: 0 2px; }
pre { background: #f6f8fa; border: 1px solid #e1e4e8; padding: 7px 9px; font-size: 8.2pt; line-height: 1.3;
      white-space: pre-wrap; break-inside: avoid; }
pre code { background: none; padding: 0; }
blockquote { margin: 8px 0; padding: 4px 10px; border-left: 3px solid #bbb; color: #444; background: #fafafa; }
a { color: #1f4e9c; text-decoration: none; }
"""


def find_chrome():
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        path = shutil.which(name)
        if path:
            return path
    raise SystemExit("Google Chrome or Chromium is required to print the PDF.")


def main():
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "REPORT.md"
    target = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "VeriClaim-Report-2-agents.pdf"
    body = markdown.markdown(
        source.read_text(encoding="utf-8"), extensions=["tables", "fenced_code", "sane_lists"]
    )
    page = (
        f'<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(TITLE)}</title>'
        f"<style>{CSS}</style></head><body>"
        f'<div class="running">{html.escape(TITLE)}</div>{body}</body></html>'
    )
    with tempfile.TemporaryDirectory() as tmp:
        page_path = Path(tmp) / "report.html"
        page_path.write_text(page, encoding="utf-8")
        subprocess.run(
            [
                find_chrome(),
                "--headless",
                "--disable-gpu",
                "--no-pdf-header-footer",
                f"--user-data-dir={tmp}/chrome",
                f"--print-to-pdf={target.resolve()}",
                page_path.as_uri(),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    print(f"Wrote {target}")


if __name__ == "__main__":
    main()
