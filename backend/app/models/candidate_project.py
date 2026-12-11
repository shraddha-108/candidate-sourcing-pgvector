"""candidate_projects: one row per project (RLS on)."""

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, ForeignKeyConstraint, Index, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.column_types import IntArray, candidate_fk, created_at, resume_fk, tenant_pk, updated_at


class CandidateProject(Base):
    """A project, optionally linked to the job it was part of. Embedded as a project chunk."""

    __tablename__ = "candidate_projects"

    tenant_id: Mapped[str] = tenant_pk()
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    candidate_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    resume_id: Mapped[uuid.UUID] = mapped_column(Uuid)  # parsed from
    experience_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)  # the job it was part of
    title: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)  # verbatim
    skill_ids: Mapped[list[int]] = mapped_column(IntArray, server_default=text("'{}'"))
    url: Mapped[str | None] = mapped_column(Text)
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()

    __table_args__ = (
        candidate_fk("candidate_projects"),
        resume_fk("candidate_projects"),
        ForeignKeyConstraint(
            ["tenant_id", "experience_id"], ["candidate_experiences.tenant_id", "candidate_experiences.id"],
            ondelete="SET NULL (experience_id)", name="candidate_projects_experience_fk",
        ),
        CheckConstraint("end_date IS NULL OR start_date IS NULL OR end_date >= start_date", name="cand_proj_dates_chk"),
        CheckConstraint("title IS NOT NULL OR description IS NOT NULL", name="cand_proj_content_chk"),
        Index("cand_proj_candidate_idx", "tenant_id", "candidate_id"),
        Index("cand_proj_resume_idx", "tenant_id", "resume_id"),
        Index("cand_proj_experience_idx", "tenant_id", "experience_id"),
        Index("cand_proj_skill_ids_gin", "tenant_id", "skill_ids", postgresql_using="gin"),
    )
