"""skill_aliases: every spelling of a skill, mapped to exactly one skill. Shared, no RLS."""

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class SkillAlias(Base):
    """Lookup: alias = lower(trim(raw text)). "reactjs", "react.js" and "react" all point to React."""

    __tablename__ = "skill_aliases"

    alias: Mapped[str] = mapped_column(Text, primary_key=True)
    skill_id: Mapped[int] = mapped_column(ForeignKey("skills.id", ondelete="CASCADE"))

    __table_args__ = (
        CheckConstraint("alias = lower(btrim(alias)) AND alias <> ''", name="skill_aliases_alias_chk"),
        Index("skill_aliases_skill_idx", "skill_id"),
    )
