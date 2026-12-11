"""institutions: canonical colleges and universities. Shared, no RLS."""

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.column_types import TextArray, created_at, one_of

INSTITUTION_TIERS = ("tier1", "tier2", "tier3")


class Institution(Base):
    """"IIT-B", "iitb" and "Indian Institute of Technology Bombay" resolve to one row through `aliases`."""

    __tablename__ = "institutions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, unique=True)  # canonical: IIT Bombay
    location_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id"))
    tier: Mapped[str | None] = mapped_column(Text)
    aliases: Mapped[list[str]] = mapped_column(TextArray, server_default=text("'{}'"))
    is_verified: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = created_at()

    __table_args__ = (
        CheckConstraint(f"tier IS NULL OR {one_of('tier', INSTITUTION_TIERS)}", name="institutions_tier_chk"),
        Index("institutions_aliases_gin", "aliases", postgresql_using="gin"),
    )
