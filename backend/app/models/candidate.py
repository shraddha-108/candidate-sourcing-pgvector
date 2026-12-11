"""candidates: one master row per person, per organization (RLS on)."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.column_types import NOT_DELETED, IntArray, created_at, tenant_pk, updated_at


class Candidate(Base):
    """Identity, location, the candidate's own summary and three search caches.

    Jobs, projects, education, certifications and skills live in their own tables.
    The caches (experience totals, skill_ids) are rebuilt by ingestion in the same
    transaction as those child rows.
    """

    __tablename__ = "candidates"

    tenant_id: Mapped[str] = tenant_pk()
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)

    # identity (personal data)
    full_name: Mapped[str | None] = mapped_column(Text)
    # Phones and emails (one or many) live in candidate_contacts.
    linkedin_url: Mapped[str | None] = mapped_column(Text)
    github_url: Mapped[str | None] = mapped_column(Text)
    portfolio_url: Mapped[str | None] = mapped_column(Text)

    location_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id"))
    resume_summary: Mapped[str | None] = mapped_column(Text)  # verbatim; embedded as the summary chunk

    # search caches
    total_exp_months: Mapped[int] = mapped_column(Integer, server_default=text("0"))  # incl. internships
    professional_exp_months: Mapped[int] = mapped_column(Integer, server_default=text("0"))  # excl. internships
    skill_ids: Mapped[list[int]] = mapped_column(IntArray, server_default=text("'{}'"))

    latest_resume_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    last_resume_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # soft delete
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()

    __table_args__ = (
        # candidates and resume_files reference each other, so this FK is added after both tables exist.
        ForeignKeyConstraint(
            ["tenant_id", "latest_resume_id"], ["resume_files.tenant_id", "resume_files.id"],
            ondelete="SET NULL (latest_resume_id)", name="candidates_latest_resume_fk", use_alter=True,
        ),
        CheckConstraint(
            "total_exp_months >= 0 AND professional_exp_months >= 0"
            " AND professional_exp_months <= total_exp_months",
            name="candidates_exp_chk",
        ),
        Index("candidates_total_exp_idx", "tenant_id", "total_exp_months", postgresql_where=NOT_DELETED),
        Index("candidates_prof_exp_idx", "tenant_id", "professional_exp_months", postgresql_where=NOT_DELETED),
        Index("candidates_location_idx", "tenant_id", "location_id", postgresql_where=NOT_DELETED),
        Index("candidates_skill_ids_gin", "tenant_id", "skill_ids", postgresql_using="gin"),
        Index(
            "candidates_name_trgm", "tenant_id", "full_name",
            postgresql_using="gin", postgresql_ops={"full_name": "gin_trgm_ops"},
        ),
        Index("candidates_linkedin_idx", "tenant_id", "linkedin_url"),
    )
