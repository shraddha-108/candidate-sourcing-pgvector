"""candidate_experiences: one row per job (RLS on)."""

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Index, Integer, SmallInteger, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.column_types import IntArray, candidate_fk, created_at, one_of, resume_fk, tenant_pk, updated_at

EMPLOYMENT_TYPES = ("full_time", "part_time", "contract", "internship", "freelance")


class CandidateExperience(Base):
    """A job as written in the resume, plus derived duration and skill ids. Embedded as an experience chunk."""

    __tablename__ = "candidate_experiences"

    tenant_id: Mapped[str] = tenant_pk()
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    candidate_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    resume_id: Mapped[uuid.UUID] = mapped_column(Uuid)  # parsed from
    ordinal: Mapped[int] = mapped_column(SmallInteger)  # 0 = most recent job
    company_name: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    employment_type: Mapped[str | None] = mapped_column(Text)
    domain: Mapped[str | None] = mapped_column(Text)  # industry: fintech
    location_raw: Mapped[str | None] = mapped_column(Text)  # as written
    location_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id"))
    start_date: Mapped[date | None] = mapped_column(Date)  # first day of the month
    end_date: Mapped[date | None] = mapped_column(Date)  # NULL when current or not given
    is_current: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    duration_months: Mapped[int | None] = mapped_column(Integer)
    description: Mapped[str | None] = mapped_column(Text)  # verbatim
    skill_ids: Mapped[list[int]] = mapped_column(IntArray, server_default=text("'{}'"))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()

    __table_args__ = (
        candidate_fk("candidate_experiences"),
        resume_fk("candidate_experiences"),
        CheckConstraint("end_date IS NULL OR start_date IS NULL OR end_date >= start_date", name="cand_exp_dates_chk"),
        CheckConstraint("NOT (is_current AND end_date IS NOT NULL)", name="cand_exp_current_chk"),
        CheckConstraint("ordinal >= 0", name="cand_exp_ordinal_chk"),
        CheckConstraint("duration_months IS NULL OR duration_months BETWEEN 0 AND 600", name="cand_exp_duration_chk"),
        CheckConstraint(
            f"employment_type IS NULL OR {one_of('employment_type', EMPLOYMENT_TYPES)}", name="cand_exp_type_chk"
        ),
        CheckConstraint("title IS NOT NULL OR company_name IS NOT NULL", name="cand_exp_title_or_company_chk"),
        Index("cand_exp_candidate_idx", "tenant_id", "candidate_id"),
        Index("cand_exp_resume_idx", "tenant_id", "resume_id"),
        Index(
            "cand_exp_company_trgm", "tenant_id", "company_name",
            postgresql_using="gin", postgresql_ops={"company_name": "gin_trgm_ops"},
        ),
        Index("cand_exp_skill_ids_gin", "tenant_id", "skill_ids", postgresql_using="gin"),
    )
