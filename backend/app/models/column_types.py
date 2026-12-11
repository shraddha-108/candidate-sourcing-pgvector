"""Column types and helpers shared by the model files."""

from datetime import datetime

from sqlalchemy import CHAR, DateTime, ForeignKeyConstraint, func, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON, Integer, Text

# JSONB on Postgres, plain JSON elsewhere (unit tests run on SQLite).
JsonType = JSON().with_variant(JSONB(), "postgresql")

# Real Postgres arrays (array operators such as @> work in queries).
IntArray = ARRAY(Integer)
TextArray = ARRAY(Text)
# For the ingestion tables only: a JSON list on SQLite so unit tests can create them.
PortableTextArray = JSON().with_variant(ARRAY(Text), "postgresql")

# Organization id and user ids from the main platform: MongoDB ObjectIds, 24 hex characters.
TENANT_ID = CHAR(24)
PLATFORM_USER_ID = CHAR(24)

# Partial indexes on candidates skip soft-deleted rows.
NOT_DELETED = text("deleted_at IS NULL")


def tenant_pk() -> Mapped[str]:
    """tenant_id: always the first primary-key column of a per-organization table."""
    return mapped_column(TENANT_ID, primary_key=True)


def created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def updated_at() -> Mapped[datetime]:
    # The database trigger set_updated_at() also sets this on every UPDATE.
    return mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


def one_of(column: str, values: tuple[str, ...]) -> str:
    """SQL text for a CHECK constraint: column IN ('a', 'b', ...)."""
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def candidate_fk(table: str) -> ForeignKeyConstraint:
    """(tenant_id, candidate_id) -> candidates. Deleting a candidate deletes the row."""
    return ForeignKeyConstraint(
        ["tenant_id", "candidate_id"], ["candidates.tenant_id", "candidates.id"],
        ondelete="CASCADE", name=f"{table}_candidate_fk",
    )


def resume_fk(table: str) -> ForeignKeyConstraint:
    """(tenant_id, resume_id) -> resume_files. Deleting the resume deletes what was parsed from it."""
    return ForeignKeyConstraint(
        ["tenant_id", "resume_id"], ["resume_files.tenant_id", "resume_files.id"],
        ondelete="CASCADE", name=f"{table}_resume_fk",
    )
