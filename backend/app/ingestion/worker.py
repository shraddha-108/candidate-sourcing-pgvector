"""Background worker: takes uploaded resumes from 'queued' to 'saved'.

    python -m app.ingestion.worker          # runs until stopped (Ctrl+C)
    python -m app.ingestion.worker --once   # processes what is waiting, then exits

The job queue is the resume_files table itself (no SQS): the worker claims a few
waiting files at a time with FOR UPDATE SKIP LOCKED (several workers never take the
same file) and sets locked_until. Each step commits on its own, so after a crash the
next claim continues from the last finished step:

  queued -> text_ready -> extracting -> extracted -> saved
     text        AI (real-time)     validation done     candidate rows written
            (Batch API for bulk imports comes next; chunks + embeddings then make it 'searchable')

A step that fails for a temporary reason (network, OpenAI rate limit) is retried when
the lock expires; after MAX_ATTEMPTS the file is marked failed. Polling is adaptive
(every 2 s while busy, up to 60 s when idle) because every check is a billed Prisma
operation.
"""

import logging
import sys
import time
import uuid
from datetime import UTC, datetime

import openai
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import open_session
from app.core.file_storage import get_storage
from app.ingestion.parser import ExtractedResume, ExtractionError, extract_resume, extraction_to_json
from app.ingestion.saver import save_candidate
from app.models import ERROR_MESSAGES
from app.ingestion.extractor import extract_text
from app.models import ResumeFile

log = logging.getLogger("ingestion.worker")

CLAIM_BATCH = 5  # files claimed per round
LOCK_MINUTES = 10  # longer than the slowest step (OCR of a long scan, an AI call with retry)
MAX_ATTEMPTS = 5
BUSY_SLEEP_SECONDS = 2
IDLE_SLEEP_MAX_SECONDS = 60

WORK_STATUSES = ("queued", "text_ready", "extracting", "extracted")
DONE_STATUSES = ("saved", "searchable", "duplicate", "failed")  # 'saved' is final until embeddings exist

_CLAIM = text(f"""
    UPDATE resume_files
    SET locked_until = now() + interval '{LOCK_MINUTES} minutes', attempts = attempts + 1
    WHERE (tenant_id, id) IN (
        SELECT tenant_id, id FROM resume_files
        WHERE tenant_id = :t AND status IN ('queued', 'text_ready', 'extracting', 'extracted')
          AND (locked_until IS NULL OR locked_until < now())
        ORDER BY created_at
        LIMIT :n
        FOR UPDATE SKIP LOCKED)
    RETURNING id, attempts
""")

_UPDATE_RUN = text("""
    UPDATE ingestion_runs r SET
        indexed_count   = s.indexed,
        duplicate_count = s.duplicates,
        failed_count    = s.failed,
        status          = CASE WHEN s.pending = 0 THEN 'completed' ELSE r.status END,
        finished_at     = CASE WHEN s.pending = 0 THEN now() ELSE r.finished_at END
    FROM (
        SELECT count(*) FILTER (WHERE status IN ('saved', 'searchable')) AS indexed,
               count(*) FILTER (WHERE status = 'duplicate') AS duplicates,
               count(*) FILTER (WHERE status = 'failed') AS failed,
               count(*) FILTER (WHERE status NOT IN ('saved', 'searchable', 'duplicate', 'failed')) AS pending
        FROM resume_files WHERE tenant_id = :t AND ingestion_run_id = :run
    ) s
    WHERE r.tenant_id = :t AND r.id = :run
""")

# Temporary problems: leave the file locked; it is retried when the lock expires.
_TEMPORARY_ERRORS = (openai.APIConnectionError, openai.APITimeoutError, openai.RateLimitError, openai.InternalServerError)


def _now() -> datetime:
    return datetime.now(UTC)


def _fail(db: Session, f: ResumeFile, code: str, detail: str | None = None) -> None:
    f.status, f.error_code = "failed", code
    f.error_message = detail or ERROR_MESSAGES.get(code)
    f.processed_at, f.locked_until = _now(), None


def _add_warnings(f: ResumeFile, new: list[str]) -> None:
    if new:
        f.warnings = [*(f.warnings or []), *[w for w in new if w not in (f.warnings or [])]]


# ---------------------------------------------------------------- steps (each one transaction)


def _step_text(db: Session, f: ResumeFile) -> None:
    data = get_storage().load(f.storage_key)
    result = extract_text(data)
    if not result.ok:
        _fail(db, f, result.error_code or "corrupt_file")
        return
    f.raw_text, f.page_count, f.status = result.text, result.page_count, "text_ready"
    _add_warnings(f, result.warnings)


def _step_ai(db: Session, f: ResumeFile) -> None:
    try:
        extraction = extract_resume(f.raw_text or "")
    except ExtractionError as e:
        _fail(db, f, e.code, str(e)[:500])
        return
    f.extraction = extraction_to_json(extraction)
    f.extraction_model, f.extraction_version, f.status = extraction.model, extraction.version, "extracted"
    _add_warnings(f, extraction.warnings)


def _step_save(db: Session, f: ResumeFile, tenant_id: str) -> None:
    if not f.extraction:
        _fail(db, f, "validation_failed", "No extraction stored for this file")
        return
    resume = ExtractedResume.model_validate(f.extraction)
    result = save_candidate(db, tenant_id, f, resume)
    _add_warnings(f, result.warnings)
    # 'saved' is the final state until chunks + embeddings make candidates searchable.
    f.status, f.processed_at, f.locked_until = "saved", _now(), None


def process_file(tenant_id: str, file_id: uuid.UUID, attempts: int) -> str:
    """Runs the remaining steps for one claimed file. Returns its status afterwards."""
    while True:
        with open_session(tenant_id) as db:
            f = db.get(ResumeFile, (tenant_id, file_id))
            if f is None or f.status in DONE_STATUSES:
                return f.status if f else "missing"
            if attempts > MAX_ATTEMPTS:
                _fail(db, f, "retry_limit")
            elif f.status == "queued":
                _step_text(db, f)
            elif f.status in ("text_ready", "extracting"):
                f.status = "extracting"  # shown on the Import page while the AI works
                db.commit()
                _step_ai(db, f)
            elif f.status == "extracted":
                _step_save(db, f, tenant_id)
            status, run_id = f.status, f.ingestion_run_id
            db.commit()
            if status in DONE_STATUSES:
                if run_id:
                    db.execute(_UPDATE_RUN, {"t": tenant_id, "run": run_id})
                    db.commit()
                return status


def run_once(tenant_id: str) -> int:
    """Claim and process one round of waiting files. Returns how many were claimed."""
    with open_session(tenant_id) as db:
        claimed = db.execute(_CLAIM, {"t": tenant_id, "n": CLAIM_BATCH}).all()
        db.commit()
    for file_id, attempts in claimed:
        started = time.monotonic()
        try:
            status = process_file(tenant_id, file_id, attempts)
            log.info("file %s -> %s (%.1fs)", file_id, status, time.monotonic() - started)
        except _TEMPORARY_ERRORS as e:
            log.warning("file %s: temporary problem, will retry after the lock expires: %s", file_id, e)
        except Exception:
            log.exception("file %s: unexpected error, will retry after the lock expires", file_id)
    return len(claimed)


def run_forever(tenant_id: str, once: bool = False) -> None:
    sleep = BUSY_SLEEP_SECONDS
    log.info("worker started for organization %s%s", tenant_id, " (one pass)" if once else "")
    while True:
        claimed = run_once(tenant_id)
        if claimed:
            sleep = BUSY_SLEEP_SECONDS
            continue
        if once:
            log.info("nothing left to process")
            return
        time.sleep(sleep)
        sleep = min(sleep * 2, IDLE_SLEEP_MAX_SECONDS)  # back off while idle: fewer billed checks


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    for noisy in ("httpx", "openai", "RapidOCR"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    try:
        run_forever(get_settings().default_tenant_id, once="--once" in sys.argv)
    except KeyboardInterrupt:
        log.info("worker stopped")
