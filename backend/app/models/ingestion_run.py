"""ingestion_runs: one row per import (RLS on)."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.column_types import PLATFORM_USER_ID, PortableTextArray, created_at, one_of, tenant_pk

RUN_SOURCES = ("upload", "zip", "api")
RUN_MODES = ("realtime", "bulk")
RUN_STATUSES = ("running", "waiting_batch", "completed", "failed", "cancelled")


class IngestionRun(Base):
    """Files uploaded together (or one ZIP), with progress counters for the Import page."""

    __tablename__ = "ingestion_runs"

    tenant_id: Mapped[str] = tenant_pk()
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    source: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(Text, default="realtime")  # realtime calls or OpenAI Batch API
    status: Mapped[str] = mapped_column(Text, default="running")
    openai_batch_ids: Mapped[list[str]] = mapped_column(PortableTextArray, default=list, server_default=text("'{}'"))
    total_files: Mapped[int] = mapped_column(Integer, default=0)
    indexed_count: Mapped[int] = mapped_column(Integer, default=0)  # became searchable
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, default=0)
    started_by: Mapped[str | None] = mapped_column(PLATFORM_USER_ID)
    started_at: Mapped[datetime] = created_at()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(one_of("source", RUN_SOURCES), name="ingestion_runs_source_chk"),
        CheckConstraint(one_of("mode", RUN_MODES), name="ingestion_runs_mode_chk"),
        CheckConstraint(one_of("status", RUN_STATUSES), name="ingestion_runs_status_chk"),
        CheckConstraint(
            "total_files >= 0 AND indexed_count >= 0 AND duplicate_count >= 0 AND failed_count >= 0"
            " AND indexed_count + duplicate_count + failed_count <= total_files",
            name="ingestion_runs_counts_chk",
        ),
        Index("ingestion_runs_recent_idx", "tenant_id", text("started_at DESC")),
    )
