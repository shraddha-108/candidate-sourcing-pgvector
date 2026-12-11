"""resume_files: one row per uploaded file (RLS on). The row is also the worker's job.

Workers claim rows with FOR UPDATE SKIP LOCKED and set locked_until; there is
no separate queue service.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.column_types import PLATFORM_USER_ID, JsonType, created_at, one_of, tenant_pk, updated_at

FILE_STATUSES = (
    "queued",  # stored, waiting for a worker
    "text_ready",  # text extracted from PDF/DOCX
    "extracting",  # sent to OpenAI (real-time call or batch)
    "extracted",  # JSON received, waiting for validation + save
    "saved",  # candidate rows written
    "searchable",  # chunks embedded; final success state
    "duplicate",  # same file already imported; final
    "failed",  # final, see error_code / error_message
)
FINAL_FILE_STATUSES = ("searchable", "duplicate", "failed")
FILE_FORMATS = ("pdf", "docx", "doc", "rtf", "unsupported")

# What each status and error code means, in words the Import page shows.
# (Used by the worker to store error_message and by the API to build file messages.)
FILE_STATUS_MESSAGES: dict[str, str] = {
    "queued": "Waiting to be processed",
    "text_ready": "Reading the resume",
    "extracting": "Extracting details with AI",
    "extracted": "Checking the extracted details",
    "saved": "Saved, preparing for search",
    "searchable": "Added, ready to search",
    "duplicate": "Already imported, skipped",
}

# Shown instead of "extracting" while the file waits in an OpenAI batch.
IN_BATCH_MESSAGE = "In the bulk AI queue, results within 24 hours"

ERROR_MESSAGES: dict[str, str] = {
    "unsupported_format": "Only PDF, DOCX and DOC files are supported",
    "conversion_failed": "This .doc file could not be read; please save it as PDF or DOCX",
    "converter_missing": "DOC files cannot be read right now (converter not installed)",
    "too_large": "File is larger than the size limit",
    "empty_file": "The file is empty",
    "password_protected": "This PDF is password-protected",
    "no_text_layer": "No readable text was found in this file, even with OCR",
    "corrupt_file": "The file could not be opened",
    "nested_zip": "ZIP files inside a ZIP are not supported",
    "too_many_files": "Too many files in one import",
    "validation_failed": "The resume could not be read reliably",
    "nothing_extracted": "No candidate details were found in this file",
    "retry_limit": "Processing failed after several attempts",
}


def file_message(status: str, error_code: str | None = None, in_batch: bool = False) -> str:
    if status == "failed":
        return ERROR_MESSAGES.get(error_code or "", "Processing failed")
    if status == "extracting" and in_batch:
        return IN_BATCH_MESSAGE
    return FILE_STATUS_MESSAGES.get(status, status)


class ResumeFile(Base):
    __tablename__ = "resume_files"

    tenant_id: Mapped[str] = tenant_pk()
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    ingestion_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    candidate_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)  # set after the candidate is saved

    original_filename: Mapped[str] = mapped_column(Text)
    storage_key: Mapped[str] = mapped_column(Text)  # tenants/{tenant_id}/resumes/{id}.pdf
    file_size_bytes: Mapped[int] = mapped_column(BigInteger)
    file_hash: Mapped[str | None] = mapped_column(String(64))  # SHA-256 hex of the bytes
    detected_format: Mapped[str | None] = mapped_column(Text)  # from the bytes, not the extension

    status: Mapped[str] = mapped_column(Text, default="queued")
    duplicate_of: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    error_code: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    warnings: Mapped[list[str]] = mapped_column(JsonType, default=list, server_default=text("'[]'"))

    # job-queue fields
    attempts: Mapped[int] = mapped_column(SmallInteger, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # results
    raw_text: Mapped[str | None] = mapped_column(Text)
    page_count: Mapped[int | None] = mapped_column(SmallInteger)
    extraction: Mapped[dict | None] = mapped_column(JsonType)  # LLM output, kept to rebuild rows without the LLM
    extraction_model: Mapped[str | None] = mapped_column(Text)
    extraction_version: Mapped[int | None] = mapped_column(Integer)

    uploaded_by: Mapped[str | None] = mapped_column(PLATFORM_USER_ID)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # reached a final status

    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "ingestion_run_id"], ["ingestion_runs.tenant_id", "ingestion_runs.id"],
            ondelete="SET NULL (ingestion_run_id)", name="resume_files_run_fk",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "candidate_id"], ["candidates.tenant_id", "candidates.id"],
            ondelete="CASCADE", name="resume_files_candidate_fk",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "duplicate_of"], ["resume_files.tenant_id", "resume_files.id"],
            ondelete="SET NULL (duplicate_of)", name="resume_files_duplicate_of_fk",
        ),
        CheckConstraint(one_of("status", FILE_STATUSES), name="resume_files_status_chk"),
        CheckConstraint(f"detected_format IS NULL OR {one_of('detected_format', FILE_FORMATS)}", name="resume_files_format_chk"),
        CheckConstraint("file_size_bytes > 0", name="resume_files_size_chk"),
        CheckConstraint("file_hash IS NULL OR length(file_hash) = 64", name="resume_files_hash_chk"),
        CheckConstraint("attempts >= 0", name="resume_files_attempts_chk"),
        CheckConstraint("page_count IS NULL OR page_count >= 0", name="resume_files_pages_chk"),
        # One live file per hash; duplicate and failed rows may repeat it, so a failed file can be re-uploaded.
        Index(
            "resume_files_hash_uq", "tenant_id", "file_hash", unique=True,
            postgresql_where=text("file_hash IS NOT NULL AND status NOT IN ('duplicate', 'failed')"),
            sqlite_where=text("file_hash IS NOT NULL AND status NOT IN ('duplicate', 'failed')"),
        ),
        Index("resume_files_status_idx", "tenant_id", "status"),  # worker finds waiting files
        Index("resume_files_candidate_idx", "tenant_id", "candidate_id"),
        Index("resume_files_run_idx", "tenant_id", "ingestion_run_id"),
    )
