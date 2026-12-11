"""Imports (an upload of one or more files, or a ZIP):

    POST   /api/ingestion/runs            upload files and queue them
    GET    /api/ingestion/runs            latest imports
    GET    /api/ingestion/runs/{run_id}   one import with the status of each file
    DELETE /api/ingestion/runs/{run_id}   delete the import and everything built from it

Response shapes match frontend/src/services/backendTypes.ts.
The work itself happens in app/ingestion (upload.py, deletion.py, the worker).
"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import AppSettings, DbSession, Storage
from app.ingestion.deletion import DeletionResult, delete_import
from app.ingestion.upload import IncomingFile, TooManyFilesError, create_import
from app.models import Candidate, IngestionRun, ResumeFile, file_message

router = APIRouter(prefix="/ingestion/runs", tags=["imports"])


# ---------------------------------------------------------------- response shapes


class IngestionRunOut(BaseModel):
    id: uuid.UUID
    source: str
    mode: str
    status: str
    total_files: int
    indexed_count: int
    duplicate_count: int
    failed_count: int
    started_at: datetime
    finished_at: datetime | None

    @classmethod
    def of(cls, run: IngestionRun) -> "IngestionRunOut":
        return cls.model_validate(run, from_attributes=True)


class ResumeFileOut(BaseModel):
    id: uuid.UUID
    file_name: str
    status: str
    message: str  # ready-to-show text for the Import page
    error: str | None  # technical detail, when failed
    warnings: list[str]
    page_count: int | None
    candidate_id: uuid.UUID | None
    candidate_name: str | None

    @classmethod
    def of(cls, f: ResumeFile, candidate_name: str | None = None) -> "ResumeFileOut":
        return cls(
            id=f.id,
            file_name=f.original_filename,
            status=f.status,
            message=file_message(f.status, f.error_code),
            error=f.error_message,
            warnings=list(f.warnings or []),
            page_count=f.page_count,
            candidate_id=f.candidate_id,
            candidate_name=candidate_name,
        )


class IngestionRunDetailOut(IngestionRunOut):
    files: list[ResumeFileOut]


class DeletionOut(BaseModel):
    files_deleted: int
    candidates_deleted: int
    candidates_rebuilt: int
    files_left_in_storage: int  # stored files that could not be removed (e.g. missing S3 delete permission)

    @classmethod
    def of(cls, result: DeletionResult) -> "DeletionOut":
        return cls(
            files_deleted=result.files_deleted,
            candidates_deleted=result.candidates_deleted,
            candidates_rebuilt=result.candidates_rebuilt,
            files_left_in_storage=len(result.storage_not_deleted),
        )


# ---------------------------------------------------------------- endpoints


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=IngestionRunOut)
async def upload_resumes(
    files: Annotated[list[UploadFile], File(description="PDF, DOCX, DOC, RTF or ZIP files")],
    db: DbSession,
    settings: AppSettings,
    storage: Storage,
) -> IngestionRunOut:
    """Store the files and queue them. Returns at once; processing happens in the worker."""
    if not files:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No files were uploaded")
    if len(files) > settings.max_files_per_import:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            f"{len(files)} files in one import; the limit is {settings.max_files_per_import}",
        )

    # Read at most one byte past the largest allowed size, so huge uploads are cut off early.
    read_limit = max(settings.max_file_bytes, settings.max_zip_bytes) + 1
    incoming = [IncomingFile(f.filename or "unnamed", await f.read(read_limit)) for f in files]

    tenant_id = settings.default_tenant_id  # one organization for now; later from the platform session
    try:
        run = create_import(db, storage, settings, tenant_id, incoming)
    except TooManyFilesError as e:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, str(e)) from e
    return IngestionRunOut.of(run)


@router.get("", response_model=list[IngestionRunOut])
def list_runs(db: DbSession, settings: AppSettings) -> list[IngestionRunOut]:
    runs = db.scalars(
        select(IngestionRun)
        .where(IngestionRun.tenant_id == settings.default_tenant_id)
        .order_by(IngestionRun.started_at.desc())
        .limit(20)
    )
    return [IngestionRunOut.of(r) for r in runs]


@router.get("/{run_id}", response_model=IngestionRunDetailOut)
def get_run(run_id: uuid.UUID, db: DbSession, settings: AppSettings) -> IngestionRunDetailOut:
    tenant_id = settings.default_tenant_id
    run = db.get(IngestionRun, (tenant_id, run_id))
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Import not found")
    files = db.scalars(
        select(ResumeFile)
        .where(ResumeFile.tenant_id == tenant_id, ResumeFile.ingestion_run_id == run_id)
        .order_by(ResumeFile.original_filename)
    ).all()
    candidate_ids = {f.candidate_id for f in files if f.candidate_id}
    names: dict[uuid.UUID, str | None] = {}
    if candidate_ids:  # one query for every saved candidate in this import
        names = dict(db.execute(
            select(Candidate.id, Candidate.full_name)
            .where(Candidate.tenant_id == tenant_id, Candidate.id.in_(candidate_ids))
        ).all())
    return IngestionRunDetailOut(
        **IngestionRunOut.of(run).model_dump(),
        files=[ResumeFileOut.of(f, names.get(f.candidate_id)) for f in files],
    )


@router.delete("/{run_id}", response_model=DeletionOut)
def delete_one_import(run_id: uuid.UUID, db: DbSession, settings: AppSettings, storage: Storage) -> DeletionOut:
    """Delete a whole import: every file in it, everywhere, then the import itself."""
    result = delete_import(db, storage, settings.default_tenant_id, run_id)
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Import not found")
    return DeletionOut.of(result)
