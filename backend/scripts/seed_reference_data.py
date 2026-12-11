"""Fills the shared reference tables from scripts/reference_data.json.

    python -m scripts.seed_reference_data

skills + skill_aliases, locations, institutions. Safe to run again: existing rows are
updated (display name, category, tier, aliases), nothing is deleted. Entries added
automatically by ingestion (unknown skills, is_verified = false) are kept; if the
JSON now lists them, they become verified.

Uses the admin connection; a handful of statements per table.
"""

import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.core.database import get_admin_engine
from app.models import Institution, Location, Skill, SkillAlias

DATA_FILE = Path(__file__).with_name("reference_data.json")


def _alias(text: str) -> str:
    return " ".join(text.lower().split())


def main() -> None:
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    with get_admin_engine().begin() as conn:
        # ---- skills
        rows = [
            {"name": s["name"], "display_name": s["display"], "category": s["category"], "is_verified": True}
            for s in data["skills"]
        ]
        stmt = insert(Skill).values(rows)
        conn.execute(stmt.on_conflict_do_update(
            index_elements=["name"],
            set_={"display_name": stmt.excluded.display_name, "category": stmt.excluded.category, "is_verified": True},
        ))
        skill_ids = dict(conn.execute(select(Skill.name, Skill.id)).all())
        alias_rows: dict[str, int] = {}
        for s in data["skills"]:
            for alias in [s["name"], s["display"], *s["aliases"]]:
                alias_rows.setdefault(_alias(alias), skill_ids[s["name"]])
        conn.execute(
            insert(SkillAlias)
            .values([{"alias": a, "skill_id": i} for a, i in alias_rows.items()])
            .on_conflict_do_nothing(index_elements=["alias"])
        )

        # ---- locations (unique on country, state, city with NULLs treated as equal)
        existing = {
            (r.country_code, r.state, r.city): r.id
            for r in conn.execute(select(Location.id, Location.country_code, Location.state, Location.city))
        }
        new_locations = []
        for loc in data["locations"]:
            key = (loc["country"], loc.get("state"), loc.get("city"))
            aliases = sorted({_alias(a) for a in loc["aliases"]})
            if key in existing:
                conn.execute(Location.__table__.update().where(Location.id == existing[key]).values(aliases=aliases))
            else:
                new_locations.append({"level": loc["level"], "country_code": loc["country"], "state": loc.get("state"),
                                      "city": loc.get("city"), "aliases": aliases})
        if new_locations:
            conn.execute(insert(Location).values(new_locations))
        city_ids = {
            r.city: r.id for r in conn.execute(select(Location.id, Location.city).where(Location.level == "city"))
        }

        # ---- institutions
        rows = [
            {"name": i["name"], "tier": i["tier"], "location_id": city_ids.get(i["city"]) if i["city"] else None,
             "aliases": sorted({_alias(a) for a in [i["name"], *i["aliases"]]}), "is_verified": True}
            for i in data["institutions"]
        ]
        stmt = insert(Institution).values(rows)
        conn.execute(stmt.on_conflict_do_update(
            index_elements=["name"],
            set_={"tier": stmt.excluded.tier, "location_id": stmt.excluded.location_id,
                  "aliases": stmt.excluded.aliases, "is_verified": True},
        ))

        counts = {
            "skills": conn.execute(select(Skill.id)).all().__len__(),
            "skill aliases": conn.execute(select(SkillAlias.alias)).all().__len__(),
            "locations": conn.execute(select(Location.id)).all().__len__(),
            "institutions": conn.execute(select(Institution.id)).all().__len__(),
        }
    print("Reference data ready: " + ", ".join(f"{v} {k}" for k, v in counts.items()))


if __name__ == "__main__":
    main()
