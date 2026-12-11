"""skills: the canonical skill list, shared by every organization (no tenant_id, no RLS)."""

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.column_types import created_at, one_of

SKILL_CATEGORIES = ("language", "framework", "library", "database", "cloud", "devops", "tool", "domain", "soft")


class Skill(Base):
    """One row per real skill. Its id is what candidate and job rows store."""

    __tablename__ = "skills"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, unique=True)  # canonical token: react, cplusplus, nodejs
    display_name: Mapped[str] = mapped_column(Text)  # shown in the UI: React, C++, Node.js
    category: Mapped[str | None] = mapped_column(Text)
    is_verified: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))  # false = added from a resume
    created_at: Mapped[datetime] = created_at()

    __table_args__ = (
        CheckConstraint(f"category IS NULL OR {one_of('category', SKILL_CATEGORIES)}", name="skills_category_chk"),
        CheckConstraint("name = lower(name) AND length(name) BETWEEN 1 AND 60", name="skills_name_chk"),
    )
