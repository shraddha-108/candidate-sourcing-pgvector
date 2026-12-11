"""candidate_contacts: every phone number and email of a candidate, one row each (RLS on).

A candidate can list several numbers and emails ("+91 98765 43210 / +966 50 932 8568").
Each one is stored encrypted (shown to recruiters) with its hash (searchable without
decrypting). Duplicate detection looks a new resume's contacts up by hash, so a person
is recognised by ANY of their numbers or emails.
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, ForeignKeyConstraint, Index, LargeBinary, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.column_types import candidate_fk, created_at, one_of, tenant_pk

CONTACT_KINDS = ("phone", "email")


class CandidateContact(Base):
    __tablename__ = "candidate_contacts"

    tenant_id: Mapped[str] = tenant_pk()
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    candidate_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(Text)  # phone | email
    value_enc: Mapped[bytes] = mapped_column(LargeBinary)  # AES-256-GCM with an AWS KMS data key
    value_hash: Mapped[str] = mapped_column(Text)  # HMAC-SHA256 of the normalized value (E.164 phone / lowercase email)
    is_primary: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))  # first one in the resume
    source_resume_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)  # resume it was found in
    created_at: Mapped[datetime] = created_at()

    __table_args__ = (
        candidate_fk("candidate_contacts"),
        ForeignKeyConstraint(
            ["tenant_id", "source_resume_id"], ["resume_files.tenant_id", "resume_files.id"],
            ondelete="SET NULL (source_resume_id)", name="candidate_contacts_resume_fk",
        ),
        CheckConstraint(one_of("kind", CONTACT_KINDS), name="candidate_contacts_kind_chk"),
        # Duplicate-person check: "who has this phone/email hash?" Also stops the same
        # contact being stored twice for one candidate.
        Index("candidate_contacts_lookup_uq", "tenant_id", "kind", "value_hash", "candidate_id", unique=True),
        # Load or delete a candidate's contacts.
        Index("candidate_contacts_candidate_idx", "tenant_id", "candidate_id"),
        # At most one primary phone and one primary email per candidate.
        Index(
            "candidate_contacts_primary_uq", "tenant_id", "candidate_id", "kind", unique=True,
            postgresql_where=text("is_primary"),
        ),
    )
