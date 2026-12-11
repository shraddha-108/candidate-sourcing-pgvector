"""locations: canonical cities, states and countries. Shared, no RLS."""

from datetime import datetime

from sqlalchemy import CheckConstraint, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.column_types import TextArray, created_at, one_of

LOCATION_LEVELS = ("city", "state", "country")


class Location(Base):
    """Spelling variants ("bangalore", "blr") resolve to one row through `aliases`."""

    __tablename__ = "locations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    level: Mapped[str] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)  # Bengaluru; NULL for state and country rows
    state: Mapped[str | None] = mapped_column(Text)  # Karnataka; NULL for country rows
    country_code: Mapped[str] = mapped_column(String(2))  # ISO 3166: IN
    aliases: Mapped[list[str]] = mapped_column(TextArray, server_default=text("'{}'"))
    created_at: Mapped[datetime] = created_at()

    __table_args__ = (
        CheckConstraint(one_of("level", LOCATION_LEVELS), name="locations_level_chk"),
        CheckConstraint(
            "(level = 'city' AND city IS NOT NULL AND state IS NOT NULL)"
            " OR (level = 'state' AND city IS NULL AND state IS NOT NULL)"
            " OR (level = 'country' AND city IS NULL AND state IS NULL)",
            name="locations_level_fields_chk",
        ),
        CheckConstraint("country_code ~ '^[A-Z]{2}$'", name="locations_country_chk"),
        Index("locations_place_uq", "country_code", "state", "city", unique=True, postgresql_nulls_not_distinct=True),
        Index("locations_aliases_gin", "aliases", postgresql_using="gin"),
    )
