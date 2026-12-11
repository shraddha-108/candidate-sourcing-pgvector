"""audit_log: who viewed, downloaded, exported or deleted personal data (RLS on). Insert only."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, Identity, Index, Text, Uuid
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.column_types import PLATFORM_USER_ID, created_at, one_of, tenant_pk

AUDIT_ENTITY_TYPES = ("candidate", "resume_file")


class AuditLog(Base):
    """A database trigger rejects UPDATE and DELETE on this table."""

    __tablename__ = "audit_log"

    tenant_id: Mapped[str] = tenant_pk()
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[str | None] = mapped_column(PLATFORM_USER_ID)
    action: Mapped[str] = mapped_column(Text)  # candidate.view_contact, resume.download, candidate.export, ...
    entity_type: Mapped[str] = mapped_column(Text)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    ip_address: Mapped[str | None] = mapped_column(INET)
    created_at: Mapped[datetime] = created_at()

    __table_args__ = (
        CheckConstraint(one_of("entity_type", AUDIT_ENTITY_TYPES), name="audit_log_entity_chk"),
        Index("audit_log_entity_idx", "tenant_id", "entity_type", "entity_id"),
        Index("audit_log_created_brin", "created_at", postgresql_using="brin"),
    )
