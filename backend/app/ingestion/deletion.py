"""Deleting resumes and whole imports, everywhere: S3, resume_files and what was built from them.

For each deleted resume:
  * its file in S3 (or the local folder) is deleted
  * its resume_files row is deleted; the database removes, by ON DELETE CASCADE, the jobs,
    projects, education and certifications parsed from it
  * its candidate:
      - built only from this resume  -> deleted (with skills, contacts, chunks, feedback)
      - has other resumes left        -> rebuilt from the most recent remaining resume
                                         (its stored AI extraction, no AI call)
  * one audit_log row records the deletion (personal data must be traceable)
A whole import does the same for all its files, then deletes the import itself.
A file the worker is processing at that moment is simply gone when the worker looks for it.

Statements: about 6 for a whole import, whatever its size, plus a rebuild per affected
candidate who has other resumes (rare).
"""

import uuid
from dataclasses import dataclass, field

from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.orm import Session

from app.core.file_storage import FileStorage
from app.ingestion.parser import ExtractedResume
from app.ingestion.saver import save_candidate
from app.models import AuditLog, Candidate, IngestionRun, ResumeFile

_UPDATE_RUN_COUNTS = text("""
    UPDATE ingestion_runs r SET
        total_files     = s.total,
        indexed_count   = s.indexed,
        duplicate_count = s.duplicates,
        failed_count    = s.failed,
        status          = CASE WHEN s.pending = 0 AND r.status IN ('running', 'waiting_batch') THEN 'completed' ELSE r.status END,
        finished_at     = CASE WHEN s.pending = 0 AND r.finished_at IS NULL THEN now() ELSE r.finished_at END
    FROM (
        SELECT count(*) AS total,
               count(*) FILTER (WHERE status IN ('saved', 'searchable')) AS indexed,
               count(*) FILTER (WHERE status = 'duplicate') AS duplicates,
               count(*) FILTER (WHERE status = 'failed') AS failed,
               count(*) FILTER (WHERE status NOT IN ('saved', 'searchable', 'duplicate', 'failed')) AS pending
        FROM resume_files WHERE tenant_id = :t AND ingestion_run_id = :run
    ) s
    WHERE r.tenant_id = :t AND r.id = :run
""")


@dataclass
class DeletionResult:
    files_deleted: int = 0
    candidates_deleted: int = 0
    candidates_rebuilt: int = 0
    storage_not_deleted: list[str] = field(default_factory=list)  # S3 keys that could not be removed


def _delete_files(db: Session, storage: FileStorage, tenant_id: str, files: list[ResumeFile]) -> DeletionResult:
    result = DeletionResult()
    if not files:
        return result
    file_ids = [f.id for f in files]
    candidate_ids = {f.candidate_id for f in files if f.candidate_id}

    # 1. the files' rows (cascades to jobs, projects, education, certifications parsed from them)
    db.execute(delete(ResumeFile).where(ResumeFile.tenant_id == tenant_id, ResumeFile.id.in_(file_ids)))
    result.files_deleted = len(file_ids)

    # 2. candidates: delete those with no resume left, rebuild those that still have one
    if candidate_ids:
        remaining = dict(db.execute(
            select(ResumeFile.candidate_id, func.count())
            .where(ResumeFile.tenant_id == tenant_id, ResumeFile.candidate_id.in_(candidate_ids))
            .group_by(ResumeFile.candidate_id)
        ).all())
        orphaned = [c for c in candidate_ids if not remaining.get(c)]
        if orphaned:
            db.execute(delete(Candidate).where(Candidate.tenant_id == tenant_id, Candidate.id.in_(orphaned)))
            result.candidates_deleted = len(orphaned)
        for candidate_id in candidate_ids - set(orphaned):
            latest = db.scalars(
                select(ResumeFile)
                .where(ResumeFile.tenant_id == tenant_id, ResumeFile.candidate_id == candidate_id,
                       ResumeFile.extraction.is_not(None))
                .order_by(ResumeFile.created_at.desc()).limit(1)
            ).first()
            if latest is not None:
                save_candidate(db, tenant_id, latest, ExtractedResume.model_validate(latest.extraction),
                               candidate_id=candidate_id)
                result.candidates_rebuilt += 1

    # 3. audit trail: one row per deleted file, in one statement
    db.execute(insert(AuditLog), [
        {"tenant_id": tenant_id, "action": "resume.delete", "entity_type": "resume_file", "entity_id": fid}
        for fid in file_ids
    ])

    # 4. the stored files (after the database work, so a database error leaves the files in place)
    keys = [f.storage_key for f in files if f.storage_key]
    result.storage_not_deleted = storage.delete(keys) if keys else []
    return result


def delete_resume(db: Session, storage: FileStorage, tenant_id: str, file_id: uuid.UUID) -> DeletionResult | None:
    f = db.get(ResumeFile, (tenant_id, file_id))
    if f is None:
        return None
    run_id = f.ingestion_run_id
    result = _delete_files(db, storage, tenant_id, [f])
    if run_id:
        left = db.scalar(select(func.count()).select_from(ResumeFile)
                         .where(ResumeFile.tenant_id == tenant_id, ResumeFile.ingestion_run_id == run_id))
        if left == 0:  # last file of the import: the import goes too
            db.execute(delete(IngestionRun).where(IngestionRun.tenant_id == tenant_id, IngestionRun.id == run_id))
        else:
            db.execute(_UPDATE_RUN_COUNTS, {"t": tenant_id, "run": run_id})
    db.commit()
    return result


def delete_import(db: Session, storage: FileStorage, tenant_id: str, run_id: uuid.UUID) -> DeletionResult | None:
    run = db.get(IngestionRun, (tenant_id, run_id))
    if run is None:
        return None
    files = db.scalars(select(ResumeFile).where(ResumeFile.tenant_id == tenant_id,
                                                ResumeFile.ingestion_run_id == run_id)).all()
    result = _delete_files(db, storage, tenant_id, list(files))
    db.execute(delete(IngestionRun).where(IngestionRun.tenant_id == tenant_id, IngestionRun.id == run_id))
    db.commit()
    return result
