"""search_feedback: what a recruiter did with a search result (RLS on). Becomes the evaluation set."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.column_types import PLATFORM_USER_ID, created_at, one_of, tenant_pk

FEEDBACK_ACTIONS = ("viewed", "shortlisted", "rejected", "contacted")


class SearchFeedback(Base):
    __tablename__ = "search_feedback"

    tenant_id: Mapped[str] = tenant_pk()
    search_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    candidate_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    action: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str | None] = mapped_column(PLATFORM_USER_ID)
    created_at: Mapped[datetime] = created_at()

    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "search_id"], ["search_queries.tenant_id", "search_queries.id"],
            ondelete="CASCADE", name="search_feedback_search_fk",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "candidate_id"], ["candidates.tenant_id", "candidates.id"],
            ondelete="CASCADE", name="search_feedback_candidate_fk",
        ),
        CheckConstraint(one_of("action", FEEDBACK_ACTIONS), name="search_feedback_action_chk"),
        Index("search_feedback_candidate_idx", "tenant_id", "candidate_id"),
    )
