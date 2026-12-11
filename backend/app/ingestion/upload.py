"""Step 1 of ingestion: accept uploaded files, store them, create the job rows.

Nothing slow happens here (no text extraction, no AI). Each accepted file
becomes a resume_files row with status 'queued'; a worker picks it up later.
Files that break a limit are still recorded, as 'failed' with a reason, so the
recruiter sees every file they uploaded on the Import page.

Database writes are batched: one statement for the duplicate check, one for
the run, one multi-row insert for all files.
"""

import hashlib
import io
import uuid
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import PurePosixPath

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import IngestionRun, ResumeFile
from app.core.file_storage import FileStorage, resume_key
from app.ingestion.extractor import RESUME_FORMATS, detect_format

# A file is accepted when its name ends in one of these AND its bytes are a resume format.
# (.rtf files are often saved with a .doc name by job portals; the bytes decide.)
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".doc", ".rtf"}
CONTENT_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "doc": "application/msword",
    "rtf": "application/rtf",
}
UNSUPPORTED_MESSAGE = "Only PDF, DOCX and DOC files are supported"


@dataclass
class IncomingFile:
    filename: str
    data: bytes


@dataclass
class PreparedFile:
    id: uuid.UUID
    filename: str
    data: bytes | None  # None when the file was rejected before storing
    size: int
    file_hash: str | None
    detected_format: str | None
    status: str  # queued | duplicate | failed
    error_code: str | None = None
    error_message: str | None = None
    duplicate_of: uuid.UUID | None = None


def expand_uploads(files: list[IncomingFile], settings: Settings) -> tuple[list[IncomingFile | PreparedFile], str]:
    """Unpack ZIPs. Returns the files to process and the run source ('upload' or 'zip')."""
    expanded: list[IncomingFile | PreparedFile] = []
    source = "upload"
    for f in files:
        if PurePosixPath(f.filename.lower()).suffix == ".zip" or detect_format(f.data) == "zip":
            source = "zip"
            if len(f.data) > settings.max_zip_bytes:
                expanded.append(_rejected(f.filename, len(f.data), "too_large", f"ZIP is larger than {settings.max_zip_mb} MB"))
                continue
            expanded.extend(_unzip(f, settings))
        else:
            expanded.append(f)
    return expanded, source


def _unzip(f: IncomingFile, settings: Settings) -> list[IncomingFile | PreparedFile]:
    out: list[IncomingFile | PreparedFile] = []
    try:
        zf = zipfile.ZipFile(io.BytesIO(f.data))
    except zipfile.BadZipFile:
        return [_rejected(f.filename, len(f.data), "corrupt_file", "The ZIP file could not be opened")]
    with zf:
        for info in zf.infolist():
            name = PurePosixPath(info.filename)
            # Skip folders and system junk (macOS resource forks, hidden files).
            if info.is_dir() or "__MACOSX" in name.parts or name.name.startswith((".", "~$")):
                continue
            display = name.name
            if name.suffix.lower() == ".zip":
                out.append(_rejected(display, info.file_size or 1, "nested_zip", "ZIP inside a ZIP"))
                continue
            # Check the declared size before reading, so a "zip bomb" is never unpacked.
            if info.file_size > settings.max_file_bytes:
                out.append(_rejected(display, info.file_size, "too_large", f"File is larger than {settings.max_file_mb} MB"))
                continue
            data = zf.read(info)
            out.append(IncomingFile(display, data))
    return out


def _rejected(filename: str, size: int, code: str, message: str) -> PreparedFile:
    return PreparedFile(
        id=uuid.uuid4(), filename=filename, data=None, size=max(size, 1), file_hash=None,
        detected_format=None, status="failed", error_code=code, error_message=message,
    )


def prepare_file(f: IncomingFile, settings: Settings) -> PreparedFile:
    """Check one file against the limits and work out its hash and real format."""
    size = len(f.data)
    if size == 0:
        return _rejected(f.filename, 1, "empty_file", "The file is empty")
    if size > settings.max_file_bytes:
        return _rejected(f.filename, size, "too_large", f"File is larger than {settings.max_file_mb} MB")

    ext = PurePosixPath(f.filename.lower()).suffix
    fmt = detect_format(f.data)
    if ext not in ALLOWED_EXTENSIONS or fmt not in RESUME_FORMATS:
        p = _rejected(f.filename, size, "unsupported_format", UNSUPPORTED_MESSAGE)
        p.detected_format = fmt if fmt in RESUME_FORMATS else "unsupported"
        return p

    return PreparedFile(
        id=uuid.uuid4(), filename=f.filename, data=f.data, size=size,
        file_hash=hashlib.sha256(f.data).hexdigest(), detected_format=fmt, status="queued",
    )


def create_import(
    db: Session,
    storage: FileStorage,
    settings: Settings,
    tenant_id: str,
    files: list[IncomingFile],
    uploaded_by: str | None = None,
) -> IngestionRun:
    expanded, source = expand_uploads(files, settings)
    if len(expanded) > settings.max_files_per_import:
        raise TooManyFilesError(len(expanded), settings.max_files_per_import)

    prepared = [p if isinstance(p, PreparedFile) else prepare_file(p, settings) for p in expanded]

    # Duplicate check: one query for every hash in this upload.
    hashes = [p.file_hash for p in prepared if p.status == "queued" and p.file_hash]
    existing: dict[str, uuid.UUID] = {}
    if hashes:
        rows = db.execute(
            select(ResumeFile.file_hash, ResumeFile.id).where(
                ResumeFile.tenant_id == tenant_id,
                ResumeFile.file_hash.in_(hashes),
                ResumeFile.status.not_in(("duplicate", "failed")),
            )
        )
        existing = {h: i for h, i in rows}
    for p in prepared:
        if p.status != "queued" or not p.file_hash:
            continue
        if p.file_hash in existing:
            p.status, p.duplicate_of = "duplicate", existing[p.file_hash]
        else:
            existing[p.file_hash] = p.id  # the same file twice in this upload

    # Store accepted files before writing rows, so a queued row always has its file.
    for p in prepared:
        if p.status == "queued" and p.data is not None:
            storage.save(_storage_key(tenant_id, p), p.data, CONTENT_TYPES[p.detected_format or "pdf"])

    duplicates = sum(p.status == "duplicate" for p in prepared)
    failed = sum(p.status == "failed" for p in prepared)
    finished = duplicates + failed == len(prepared)

    run = IngestionRun(
        tenant_id=tenant_id,
        id=uuid.uuid4(),
        source=source,
        mode="realtime",
        status="completed" if finished else "running",
        total_files=len(prepared),
        duplicate_count=duplicates,
        failed_count=failed,
        started_by=uploaded_by,
        finished_at=datetime.now(UTC) if finished else None,
    )
    db.add(run)
    db.flush()  # one INSERT for the run

    if prepared:
        db.execute(
            insert(ResumeFile),
            [
                {
                    "tenant_id": tenant_id,
                    "id": p.id,
                    "ingestion_run_id": run.id,
                    "original_filename": p.filename[:255],
                    "storage_key": _storage_key(tenant_id, p) if p.status == "queued" else "",
                    "file_size_bytes": p.size,
                    "file_hash": p.file_hash,
                    "detected_format": p.detected_format,
                    "status": p.status,
                    "duplicate_of": p.duplicate_of,
                    "error_code": p.error_code,
                    "error_message": p.error_message,
                    "warnings": [],
                    "attempts": 0,
                    "uploaded_by": uploaded_by,
                }
                for p in prepared
            ],
        )  # one multi-row INSERT for all files
    db.commit()
    return run


def _storage_key(tenant_id: str, p: PreparedFile) -> str:
    """Stored under the real format's extension, whatever the uploaded name said."""
    return resume_key(tenant_id, str(p.id), f".{p.detected_format}")


class TooManyFilesError(Exception):
    def __init__(self, count: int, limit: int) -> None:
        super().__init__(f"{count} files in one import; the limit is {limit}")
        self.count, self.limit = count, limit
