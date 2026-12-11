"""candidate_certifications: one row per certification (RLS on). Searched with filters, not embedded."""

import uuid

from sqlalchemy import CheckConstraint, Index, SmallInteger, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.column_types import candidate_fk, resume_fk, tenant_pk


class CandidateCertification(Base):
    __tablename__ = "candidate_certifications"

    tenant_id: Mapped[str] = tenant_pk()
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    candidate_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    resume_id: Mapped[uuid.UUID] = mapped_column(Uuid)  # parsed from
    name: Mapped[str] = mapped_column(Text)  # as written
    issuer: Mapped[str | None] = mapped_column(Text)
    issued_year: Mapped[int | None] = mapped_column(SmallInteger)
    expires_year: Mapped[int | None] = mapped_column(SmallInteger)  # NULL = does not expire

    __table_args__ = (
        candidate_fk("candidate_certifications"),
        resume_fk("candidate_certifications"),
        CheckConstraint("issued_year IS NULL OR issued_year BETWEEN 1950 AND 2100", name="cand_cert_issued_chk"),
        CheckConstraint(
            "issued_year IS NULL OR expires_year IS NULL OR expires_year >= issued_year", name="cand_cert_years_chk"
        ),
        Index("cand_cert_candidate_idx", "tenant_id", "candidate_id"),
        Index("cand_cert_resume_idx", "tenant_id", "resume_id"),
        Index("cand_cert_name_trgm", "tenant_id", "name", postgresql_using="gin", postgresql_ops={"name": "gin_trgm_ops"}),
    )
