"""One uploaded resume file:

    GET    /api/resumes/{file_id}/file   download the original file
    GET    /api/resumes/{file_id}/text   the text extracted from it (for checking)
    DELETE /api/resumes/{file_id}        delete it everywhere (file, rows; candidate if it was their only resume)
"""

import uuid

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import PlainTextResponse, Response
from sqlalchemy.orm import Session

from app.api.deps import AppSettings, DbSession, Storage
from app.api.imports import DeletionOut
from app.ingestion.deletion import delete_resume
from app.ingestion.upload import CONTENT_TYPES
from app.models import ResumeFile

router = APIRouter(prefix="/resumes", tags=["resumes"])


def _get_file(db: Session, tenant_id: str, file_id: uuid.UUID) -> ResumeFile:
    f = db.get(ResumeFile, (tenant_id, file_id))
    if f is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Resume not found")
    return f


@router.get("/{file_id}/file")
def download_resume(file_id: uuid.UUID, db: DbSession, settings: AppSettings, storage: Storage) -> Response:
    f = _get_file(db, settings.default_tenant_id, file_id)
    if not f.storage_key or not storage.exists(f.storage_key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The original file is not stored")
    safe_name = f.original_filename.replace('"', "")
    return Response(
        storage.load(f.storage_key),
        media_type=CONTENT_TYPES.get(f.detected_format or "", "application/octet-stream"),
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
    )


@router.get("/{file_id}/text", response_class=PlainTextResponse)
def resume_text(file_id: uuid.UUID, db: DbSession, settings: AppSettings) -> str:
    f = _get_file(db, settings.default_tenant_id, file_id)
    if f.raw_text is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Text has not been extracted yet")
    return f.raw_text


@router.delete("/{file_id}", response_model=DeletionOut)
def delete_one_resume(file_id: uuid.UUID, db: DbSession, settings: AppSettings, storage: Storage) -> DeletionOut:
    """Delete one resume everywhere (file, rows built from it; its candidate if it was the only resume)."""
    result = delete_resume(db, storage, settings.default_tenant_id, file_id)
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Resume not found")
    return DeletionOut.of(result)
