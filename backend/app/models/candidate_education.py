"""candidate_education: one row per degree or course (RLS on). Searched with filters, not embedded."""

import uuid
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, SmallInteger, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.column_types import candidate_fk, one_of, resume_fk, tenant_pk

DEGREE_LEVELS = ("class_10", "class_12", "diploma", "bachelors", "masters", "phd", "other")


class CandidateEducation(Base):
    __tablename__ = "candidate_education"

    tenant_id: Mapped[str] = tenant_pk()
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    candidate_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    resume_id: Mapped[uuid.UUID] = mapped_column(Uuid)  # parsed from
    institution_id: Mapped[int | None] = mapped_column(ForeignKey("institutions.id"))  # NULL if no match
    institution_raw: Mapped[str | None] = mapped_column(Text)  # as written: IIT-B
    degree_level: Mapped[str | None] = mapped_column(Text)
    degree: Mapped[str | None] = mapped_column(Text)  # normalized: btech, mba, bsc
    field_of_study: Mapped[str | None] = mapped_column(Text)
    start_year: Mapped[int | None] = mapped_column(SmallInteger)
    end_year: Mapped[int | None] = mapped_column(SmallInteger)  # NULL = still studying
    grade: Mapped[str | None] = mapped_column(Text)  # as written: 8.6 CGPA, 78%
    grade_value: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    grade_scale: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))

    __table_args__ = (
        candidate_fk("candidate_education"),
        resume_fk("candidate_education"),
        CheckConstraint(f"degree_level IS NULL OR {one_of('degree_level', DEGREE_LEVELS)}", name="cand_edu_level_chk"),
        CheckConstraint("start_year IS NULL OR start_year BETWEEN 1950 AND 2100", name="cand_edu_start_chk"),
        CheckConstraint("end_year IS NULL OR end_year BETWEEN 1950 AND 2100", name="cand_edu_end_chk"),
        CheckConstraint("start_year IS NULL OR end_year IS NULL OR end_year >= start_year", name="cand_edu_years_chk"),
        CheckConstraint(
            "(grade_value IS NULL AND grade_scale IS NULL)"
            " OR (grade_scale IN (4, 5, 10, 100) AND grade_value >= 0 AND grade_value <= grade_scale)",
            name="cand_edu_grade_chk",
        ),
        Index("cand_edu_candidate_idx", "tenant_id", "candidate_id"),
        Index("cand_edu_resume_idx", "tenant_id", "resume_id"),
        Index("cand_edu_degree_idx", "tenant_id", "degree_level", "degree"),
        Index("cand_edu_institution_idx", "tenant_id", "institution_id"),
    )
