"""search_queries: one row per recruiter search (RLS on)."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, Index, Integer, Text, Uuid, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.column_types import PLATFORM_USER_ID, JsonType, created_at, tenant_pk


class SearchQuery(Base):
    """The query as typed, how the LLM understood it, and the ranked result ids (used for paging)."""

    __tablename__ = "search_queries"

    tenant_id: Mapped[str] = tenant_pk()
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[str | None] = mapped_column(PLATFORM_USER_ID)
    raw_query: Mapped[str] = mapped_column(Text)
    parsed: Mapped[dict | None] = mapped_column(JsonType)  # filters, keywords, semantic text, preferences
    result_ids: Mapped[list[uuid.UUID] | None] = mapped_column(ARRAY(Uuid))  # final ranked candidate ids
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    versions: Mapped[dict | None] = mapped_column(JsonType)  # models used: embed, rerank, parser
    created_at: Mapped[datetime] = created_at()

    __table_args__ = (
        CheckConstraint("latency_ms IS NULL OR latency_ms >= 0", name="search_queries_latency_chk"),
        Index("search_queries_user_idx", "tenant_id", "user_id", text("created_at DESC")),
    )
