"""Pilot check for Step 3: does the AI read our resumes correctly?

    python -m scripts.check_ai_extraction C:\\pilot_resumes                          # whole folder, up to 2 calls per resume
    python -m scripts.check_ai_extraction C:\\pilot_resumes --one-call               # whole folder, exactly 1 call per resume
    python -m scripts.check_ai_extraction "C:\\pilot_resumes\\<file>.pdf" --one-call  # one resume, exactly 1 call

For every resume: extract text -> ask OpenAI (real-time) -> validate. Writes the
result to extraction_check/<file>.json (the cleaned data + warnings) so it can be
compared with the original resume, and prints a summary with token usage.
No database is used; nothing is saved to the candidate tables.

What to check in each .json:
  * name, email, phone, links correct
  * every job present, with the right title, company and dates; current job marked
  * projects, education (degree level, years, grade) and certifications correct
  * skills complete, spelled as in the resume
  * nothing invented that is not in the resume
  * the warnings make sense
"""

import json
import sys
import time
from pathlib import Path

from app.ingestion.parser import ExtractionError, extract_resume, extraction_to_json
from app.models import ERROR_MESSAGES
from app.ingestion.extractor import extract_text

OUT_DIR = Path("extraction_check")


def main(folder: str, one_call: bool = False) -> int:
    target = Path(folder)
    if target.is_file():  # a single resume: exactly one file is sent to the AI
        files = [target]
    else:
        files = sorted(p for p in target.iterdir() if p.is_file() and not p.name.startswith((".", "~$")))
    if not files:
        print(f"No files in {folder}")
        return 2
    OUT_DIR.mkdir(exist_ok=True)

    totals = {"in": 0, "out": 0, "ok": 0}
    print(f"{'file':38} {'jobs':>4} {'proj':>4} {'edu':>3} {'cert':>4} {'skills':>6} {'warn':>4} {'try':>3} {'secs':>5}  result")
    print("-" * 105)
    for path in files:
        text = extract_text(path.read_bytes())
        name = path.name[:38]
        if not text.ok:
            print(f"{name:38} {'':>36}  TEXT FAILED: {ERROR_MESSAGES.get(text.error_code or '', text.error_code)}")
            continue
        started = time.monotonic()
        try:
            result = extract_resume(text.text, allow_retry=not one_call)
        except ExtractionError as e:
            print(f"{name:38} {'':>36}  AI FAILED: {ERROR_MESSAGES.get(e.code, e.code)} ({str(e)[:160]})")
            continue
        seconds = time.monotonic() - started
        r = result.resume
        totals["in"] += result.input_tokens
        totals["out"] += result.output_tokens
        totals["ok"] += 1
        output = {
            "extraction": extraction_to_json(result),
            "warnings": result.warnings,
            "first_attempt_problems": result.first_attempt_problems,
            "model": result.model,
            "extraction_version": result.version,
            "attempts": result.attempts,
            "tokens": {"input": result.input_tokens, "output": result.output_tokens},
        }
        (OUT_DIR / f"{path.name}.json").write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
        print(
            f"{name:38} {len(r.experiences):>4} {len(r.projects):>4} {len(r.education):>3} {len(r.certifications):>4} "
            f"{len(r.skills):>6} {len(result.warnings):>4} {result.attempts:>3} {seconds:>5.1f}  ok"
        )

    print("-" * 105)
    print(f"{totals['ok']} of {len(files)} resumes extracted. Tokens: {totals['in']:,} in, {totals['out']:,} out.")
    print(f"Results: {OUT_DIR.resolve()}\\<file>.json")
    return 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--one-call"]
    if len(args) != 1:
        print(__doc__)
        sys.exit(2)
    one_call = "--one-call" in sys.argv
    if one_call:
        import os

        os.environ["OPENAI_NETWORK_RETRIES"] = "0"  # no automatic re-send either
    sys.exit(main(args[0], one_call))
