"""candidate_skills: one row per candidate per skill (RLS on). Rebuilt on every resume parse."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, Numeric, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.column_types import TextArray, candidate_fk, tenant_pk

SKILL_SOURCES = ("listed", "experience", "project")


class CandidateSkill(Base):
    """Which skills a candidate has, for how long, and where in the resume each came from."""

    __tablename__ = "candidate_skills"

    tenant_id: Mapped[str] = tenant_pk()
    candidate_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    skill_id: Mapped[int] = mapped_column(ForeignKey("skills.id"), primary_key=True)
    years: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))  # from merged job date ranges
    last_used: Mapped[date | None] = mapped_column(Date)  # end of the latest job using it
    sources: Mapped[list[str]] = mapped_column(TextArray)  # listed / experience / project

    __table_args__ = (
        candidate_fk("candidate_skills"),
        CheckConstraint("years IS NULL OR years BETWEEN 0 AND 60", name="cand_skills_years_chk"),
        CheckConstraint(
            "cardinality(sources) >= 1 AND sources <@ ARRAY['listed', 'experience', 'project']::text[]",
            name="cand_skills_sources_chk",
        ),
        Index("cand_skills_filter_idx", "tenant_id", "skill_id", "years"),  # "Java 5+ years"
    )
