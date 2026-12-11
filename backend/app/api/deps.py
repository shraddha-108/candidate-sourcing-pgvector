"""Shared endpoint dependencies: FastAPI fills these in for every request that asks for them."""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.file_storage import FileStorage, get_storage

DbSession = Annotated[Session, Depends(get_db)]  # database session for the organization
AppSettings = Annotated[Settings, Depends(get_settings)]
Storage = Annotated[FileStorage, Depends(get_storage)]  # S3 (or the local folder in tests)
