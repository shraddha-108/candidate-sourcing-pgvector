"""Normalisation: turns what the resume says into the ids and numbers search uses.

  * reference lookups (skills, locations, institutions), cached in memory for 5 minutes
  * resolve_location: 'Pune, Maharashtra' -> Pune's location id (a city is preferred)
  * resolve_institution: 'COEP' -> College of Engineering Pune's id
  * skill_slug: canonical token for a new skill ('C++' -> 'cplusplus')
  * normalise_degree: 'B.Tech' -> 'btech'
  * job_interval / merged_months: job durations and total experience,
    overlapping jobs counted once
Pure functions except load_reference (3 statements when the cache is refreshed).
"""

import re
import time
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Institution, Location, SkillAlias

REFERENCE_CACHE_SECONDS = 300  # reference tables are re-read at most every 5 minutes

# ---------------------------------------------------------------- reference lookups


@dataclass
class ReferenceLookups:
    skill_by_alias: dict[str, int]
    location_by_alias: dict[str, list[tuple[int, str]]]  # alias -> [(location id, level)]
    institution_by_alias: dict[str, int]
    loaded_at: float = field(default_factory=time.monotonic)


_cache: ReferenceLookups | None = None


def alias_key(raw: str) -> str:
    """How a written name is looked up: lower-case, single spaces."""
    return " ".join(raw.lower().split())


def load_reference(db: Session, force: bool = False) -> ReferenceLookups:
    """Skill, location and institution lookups, cached in memory (3 statements when (re)loaded)."""
    global _cache
    if _cache is not None and not force and time.monotonic() - _cache.loaded_at < REFERENCE_CACHE_SECONDS:
        return _cache
    skills = dict(db.execute(select(SkillAlias.alias, SkillAlias.skill_id)).all())
    locations: dict[str, list[tuple[int, str]]] = {}
    for loc_id, level, aliases in db.execute(select(Location.id, Location.level, Location.aliases)):
        for a in aliases or []:
            locations.setdefault(a, []).append((loc_id, level))
    institutions: dict[str, int] = {}
    for inst_id, aliases in db.execute(select(Institution.id, Institution.aliases)):
        for a in aliases or []:
            institutions.setdefault(a, inst_id)
    _cache = ReferenceLookups(skills, locations, institutions)
    return _cache


# ---------------------------------------------------------------- normalisation helpers (pure, unit-tested)

_LEVEL_RANK = {"city": 0, "state": 1, "country": 2}
_PLACE_SPLIT = re.compile(r"[,/|;]|\s-\s")


def resolve_location(raw: str | None, lookups: ReferenceLookups) -> int | None:
    """'Pune, Maharashtra' -> Pune's id. Tries the whole text, then each part; prefers a city."""
    if not raw:
        return None
    candidates = [alias_key(raw)] + [alias_key(p) for p in _PLACE_SPLIT.split(raw) if p.strip()]
    matches: list[tuple[int, str]] = []
    for c in candidates:
        matches += lookups.location_by_alias.get(c, [])
        if not lookups.location_by_alias.get(c):  # "Riyadh KSA" -> try "riyadh"
            first = c.split(" ")[0]
            matches += lookups.location_by_alias.get(first, [])
    if not matches:
        return None
    return min(matches, key=lambda m: _LEVEL_RANK[m[1]])[0]


def resolve_institution(raw: str | None, lookups: ReferenceLookups) -> int | None:
    if not raw:
        return None
    for c in (alias_key(raw), alias_key(re.sub(r"[.,()]", " ", raw))):
        if c in lookups.institution_by_alias:
            return lookups.institution_by_alias[c]
    return None


def skill_slug(raw: str) -> str:
    """Canonical token for a new skill: 'C++' -> 'cplusplus', 'Node.js' -> 'nodejs'."""
    s = raw.lower().replace("++", "plusplus").replace("#", "sharp").replace("+", "plus")
    if s.startswith("."):
        s = "dot" + s[1:]
    return re.sub(r"[^a-z0-9]", "", s)[:60]


_DEGREE_NAMES = {
    "bachelor of engineering": "be", "bachelor of technology": "btech", "master of technology": "mtech",
    "master of engineering": "me", "bachelor of science": "bsc", "master of science": "msc",
    "bachelor of computer applications": "bca", "master of computer applications": "mca",
    "master of business administration": "mba", "bachelor of commerce": "bcom", "bachelor of arts": "ba",
    "doctor of philosophy": "phd",
}


def normalise_degree(raw: str | None) -> str | None:
    """'B.Tech' -> 'btech', 'Bachelor of Engineering' -> 'be' (for degree filters)."""
    if not raw:
        return None
    lowered = alias_key(raw)
    for phrase, short in _DEGREE_NAMES.items():
        if lowered.startswith(phrase):
            return short
    token = re.sub(r"[^a-z0-9]", "", lowered)
    return token[:30] or None


def ym_to_date(ym: str | None) -> date | None:
    """'2021-04' -> 2021-04-01 (dates are stored as the 1st of the month)."""
    if not ym:
        return None
    year, month = ym.split("-")
    return date(int(year), int(month), 1)


def _month_index(d: date) -> int:
    return d.year * 12 + d.month - 1


def job_interval(start: date | None, end: date | None, is_current: bool, today: date) -> tuple[int, int] | None:
    """Inclusive month range of a job (Jan-Dec = 12 months); None when it cannot be known."""
    if start is None:
        return None
    if end is None:
        if not is_current:
            return None
        end = today
    first, last = _month_index(start), _month_index(end)
    return (first, last) if last >= first else None


def merged_months(intervals: list[tuple[int, int]]) -> int:
    """Total months covered, overlapping jobs counted once."""
    total, current = 0, None
    for first, last in sorted(intervals):
        if current is None or first > current[1] + 1:
            if current:
                total += current[1] - current[0] + 1
            current = [first, last]
        else:
            current[1] = max(current[1], last)
    if current:
        total += current[1] - current[0] + 1
    return total
