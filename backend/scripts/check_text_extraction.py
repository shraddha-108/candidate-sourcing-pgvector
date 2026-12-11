"""Pilot check for Step 2: does PyMuPDF / python-docx read our resumes correctly?

No database, no AI. Point it at a folder of resumes:

    python -m scripts.check_text_extraction path/to/pilot_resumes

For every file it prints format, pages, characters and warnings, and saves the
extracted text to extraction_check/<file name>.txt so it can be read side by
side with the original. A report.csv with the same numbers is written too.

What to look for in the .txt files:
  * Nothing missing: name, contact line, every job, dates, skills section.
  * Reading order: in two-column resumes the sidebar must not cut into
    job descriptions.
  * Tables: rows come out in order, cells separated by " | ".
  * Symbols: C++, C#, .NET, Node.js, accented names survive.
  * Scanned PDFs are reported as no_text_layer, not as an empty success.
"""

import csv
import sys
from pathlib import Path

from app.models import ERROR_MESSAGES
from app.ingestion.extractor import extract_text

OUT_DIR = Path("extraction_check")


def main(folder: str) -> int:
    src = Path(folder)
    if not src.is_dir():
        print(f"Not a folder: {src}")
        return 2
    files = sorted(p for p in src.iterdir() if p.is_file() and not p.name.startswith((".", "~$")))
    if not files:
        print(f"No files in {src}")
        return 2

    OUT_DIR.mkdir(exist_ok=True)
    rows = []
    print(f"{'file':40} {'format':8} {'pages':>5} {'chars':>7}  result")
    print("-" * 100)
    for path in files:
        result = extract_text(path.read_bytes())
        outcome = "ok" if result.ok else f"FAILED: {ERROR_MESSAGES.get(result.error_code or '', result.error_code)}"
        print(f"{path.name[:40]:40} {result.format:8} {result.page_count or '-':>5} {result.char_count:>7}  {outcome}")
        for w in result.warnings:
            print(f"{'':40} warning: {w}")
        if result.text:
            (OUT_DIR / f"{path.name}.txt").write_text(result.text, encoding="utf-8")
        rows.append(
            {
                "file": path.name,
                "format": result.format,
                "pages": result.page_count or "",
                "chars": result.char_count,
                "error": result.error_code or "",
                "warnings": " | ".join(result.warnings),
            }
        )

    with (OUT_DIR / "report.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    ok = sum(1 for r in rows if not r["error"])
    print("-" * 100)
    print(f"{ok} of {len(rows)} files gave text. Texts and report.csv are in {OUT_DIR.resolve()}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
