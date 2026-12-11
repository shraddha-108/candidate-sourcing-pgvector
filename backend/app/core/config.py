from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration comes from environment variables (or backend/.env)."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = Field(description="Connection string the app (API, workers) uses")
    admin_database_url: str | None = Field(
        default=None,
        description="Connection string for migrations and setup scripts. Defaults to DATABASE_URL. "
        "Set both separately once a non-superuser login exists for the app.",
    )
    app_db_role: str = Field(
        default="prisma_application",
        description="Limited role every app connection switches to, so row-level security applies",
    )
    default_tenant_id: str = Field(pattern=r"^[0-9a-f]{24}$", description="Organization id (MongoDB ObjectId)")

    storage_backend: Literal["local", "s3"] = "local"
    local_storage_dir: str = "./storage"
    s3_bucket: str = ""
    aws_region: str = "ap-southeast-1"  # Singapore, same region as the Prisma database
    aws_access_key_id: str | None = None  # IAM user limited to the resume bucket
    aws_secret_access_key: str | None = None

    libreoffice_path: str | None = None  # soffice executable; found automatically when empty

    # Encryption + hashing of candidate phones/emails (generate: python -m scripts.generate_contact_keys)
    contact_encryption_key: str | None = None  # base64, 32 bytes; AWS KMS before real clients
    contact_hash_key: str | None = None  # base64, 32 bytes

    # OCR for text inside images of PDFs (RapidOCR, free, runs locally)
    ocr_enabled: bool = True
    ocr_dpi: int = Field(default=200, ge=100, le=400)  # picture resolution for OCR; higher = slower, sharper

    # AI extraction (OpenAI). The same key is used for real-time calls and the Batch API.
    openai_api_key: str | None = None
    openai_extraction_model: str | None = None  # e.g. the model chosen in the pilot
    openai_reasoning_effort: str | None = None  # only for reasoning models: low / medium / high
    openai_timeout_seconds: float = Field(default=120, gt=0)
    openai_network_retries: int = Field(default=2, ge=0)  # 0 = never re-send a failed request

    max_file_mb: int = Field(default=10, gt=0)
    max_zip_mb: int = Field(default=200, gt=0)
    max_files_per_import: int = Field(default=500, gt=0)

    frontend_origin: str = "http://localhost:5173"

    @field_validator("database_url", "admin_database_url")
    @classmethod
    def use_psycopg_driver(cls, url: str | None) -> str | None:
        # Prisma gives postgres://...; SQLAlchemy needs postgresql+psycopg://... to use psycopg 3.
        if url is None:
            return None
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url

    @field_validator("app_db_role")
    @classmethod
    def safe_role_name(cls, role: str) -> str:
        if not role.replace("_", "").isalnum():
            raise ValueError("APP_DB_ROLE may contain only letters, digits and underscores")
        return role

    def require_openai_key(self) -> str:
        if not self.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is not set in backend/.env")
        return self.openai_api_key

    def require_openai_model(self) -> str:
        if not self.openai_extraction_model:
            raise RuntimeError("OPENAI_EXTRACTION_MODEL is not set in backend/.env (see scripts/list_openai_models.py)")
        return self.openai_extraction_model

    @property
    def migration_database_url(self) -> str:
        return self.admin_database_url or self.database_url

    @property
    def max_file_bytes(self) -> int:
        return self.max_file_mb * 1024 * 1024

    @property
    def max_zip_bytes(self) -> int:
        return self.max_zip_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
