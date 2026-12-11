"""Testing aid: lets the worker save candidates WITHOUT calling the AI again.

    python -m scripts.reuse_pilot_extractions
    python -m app.ingestion.worker --once

For every uploaded file that is still waiting (queued / text_ready) and has a pilot
result extraction_check/<same file name>.json (made earlier by check_ai_extraction), this:
  * extracts the text (free, local) and stores it, as the worker would
  * stores the pilot JSON as the file's extraction and marks the file 'extracted'
The worker then only runs the saving step: 0 OpenAI calls.
Files without a pilot JSON are left alone (the worker would call the AI for them).
"""

import json
from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import open_session
from app.core.file_storage import get_storage
from app.models import ERROR_MESSAGES
from app.ingestion.extractor import extract_text
from app.models import ResumeFile

PILOT_DIR = Path("extraction_check")


def main() -> None:
    tenant = get_settings().default_tenant_id
    storage = get_storage()
    reused = skipped = 0
    with open_session(tenant) as db:
        files = db.scalars(
            select(ResumeFile).where(ResumeFile.tenant_id == tenant, ResumeFile.status.in_(("queued", "text_ready")))
        ).all()
        for f in files:
            pilot = PILOT_DIR / f"{f.original_filename}.json"
            if not pilot.is_file():
                skipped += 1
                continue
            result = extract_text(storage.load(f.storage_key))
            if not result.ok:
                print(f"  {f.original_filename}: text failed ({ERROR_MESSAGES.get(result.error_code or '', result.error_code)})")
                continue
            saved = json.loads(pilot.read_text(encoding="utf-8"))
            f.raw_text, f.page_count = result.text, result.page_count
            f.warnings = [*result.warnings, *saved.get("warnings", [])]
            f.extraction = saved["extraction"]
            f.extraction_model, f.extraction_version = saved["model"], saved["extraction_version"]
            f.status = "extracted"
            reused += 1
            print(f"  {f.original_filename}: pilot result reused")
        db.commit()
    print(f"{reused} file(s) ready to save without AI calls; {skipped} without a pilot result left for the worker.")


if __name__ == "__main__":
    main()
