"""Checks that the database matches the design after `alembic upgrade head`.

    python -m scripts.check_database

Prints the Postgres and extension versions, and checks tables, indexes,
row-level security, the organization's chunk partition and, through the real
app connection, that the app runs as the limited role and only sees its own
organization. Uses a handful of queries (each one is a billed Prisma operation).
"""

import sys

from sqlalchemy import text

import app.models  # noqa: F401
from app.core.config import get_settings
from app.core.database import Base, get_admin_engine, get_engine
from app.models import TENANT_TABLES

# pg_indexes lists every index, including the automatic one behind each primary key:
#   42 from migration 0001 - 2 dropped in 0003 + 3 added in 0003 + 2 UNIQUE constraints
#   (skills.name, institutions.name) + 17 primary keys = 62.
# (The design's "47 indexes" counts only the two primary keys used for lookups, and the BM25
# index, which lives on each organization's partition, not on the main tables.)
EXPECTED_INDEXES = 62
REQUIRED_EXTENSIONS = {"vector": (0, 8), "pg_trgm": None, "btree_gin": None}
OTHER_TENANT = "000000000000000000000000"

_INSERT_RUN = text(
    "INSERT INTO ingestion_runs (tenant_id, id, source, mode, status, total_files,"
    " indexed_count, duplicate_count, failed_count)"
    " VALUES (:t, gen_random_uuid(), 'upload', 'realtime', 'running', 0, 0, 0, 0)"
)
_SET_TENANT = text("SELECT set_config('app.tenant_id', :t, true)")
_COUNT_RUNS = text("SELECT count(*) FROM ingestion_runs")


def _version_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(p) for p in v.split(".") if p.isdigit())


def _check_app_connection(tenant: str) -> tuple[str, str]:
    """Through the APP engine (exactly what the API and workers use):
    who are we, and does row-level security isolate organizations?
    Everything happens in one transaction that is rolled back."""
    with get_engine().connect() as conn:
        tx = conn.begin()
        try:
            who = conn.execute(text("SELECT current_user || CASE WHEN r.rolsuper THEN ' (SUPERUSER!)' ELSE '' END"
                                    " FROM pg_roles r WHERE r.rolname = current_user")).scalar_one()
            unset = conn.execute(_COUNT_RUNS).scalar_one()  # no organization set yet
            conn.execute(_SET_TENANT, {"t": tenant})
            conn.execute(_INSERT_RUN, {"t": tenant})
            own = conn.execute(_COUNT_RUNS).scalar_one()
            conn.execute(_SET_TENANT, {"t": OTHER_TENANT})
            other = conn.execute(_COUNT_RUNS).scalar_one()
            if unset != 0:
                return who, "rows are visible with no organization set"
            if own < 1:
                return who, "own organization cannot see its row"
            if other != 0:
                return who, "another organization can see the row"
            try:
                with conn.begin_nested():
                    conn.execute(_INSERT_RUN, {"t": tenant})  # app.tenant_id is now OTHER_TENANT
                return who, "writing a row for another organization was allowed"
            except Exception:
                return who, "ok"
        except Exception as e:
            return "?", f"error: {str(e.__cause__ or e).splitlines()[0]}"
        finally:
            tx.rollback()


def main() -> int:
    settings = get_settings()
    tenant = settings.default_tenant_id
    problems: list[str] = []

    with get_admin_engine().connect() as conn:
        print(conn.execute(text("SELECT version()")).scalar_one())

        ext = dict(conn.execute(text("SELECT extname, extversion FROM pg_extension")).all())
        for name, minimum in REQUIRED_EXTENSIONS.items():
            if name not in ext:
                problems.append(f"extension {name} is not installed")
            elif minimum and _version_tuple(ext[name]) < minimum:
                problems.append(f"extension {name} {ext[name]} is older than {'.'.join(map(str, minimum))}")
        print("extensions:", ", ".join(f"{k} {v}" for k, v in sorted(ext.items())))
        if "pg_search" not in ext:
            problems.append("pg_search is not installed: BM25 keyword search is unavailable")

        tables = set(conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).scalars())
        missing = set(Base.metadata.tables) - tables
        if missing:
            problems.append(f"missing tables: {', '.join(sorted(missing))}")
        print(f"tables: {len(set(Base.metadata.tables) & tables)} of {len(Base.metadata.tables)}")

        index_count = conn.execute(
            text("SELECT count(*) FROM pg_indexes WHERE schemaname = 'public' AND tablename = ANY(:t)"),
            {"t": list(Base.metadata.tables)},
        ).scalar_one()
        print(f"indexes on main tables: {index_count} (expected {EXPECTED_INDEXES})")
        if index_count != EXPECTED_INDEXES:
            problems.append(f"expected {EXPECTED_INDEXES} indexes, found {index_count}")

        rls = conn.execute(
            text("SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = ANY(:t)"),
            {"t": list(TENANT_TABLES)},
        ).all()
        no_rls = [r.relname for r in rls if not (r.relrowsecurity and r.relforcerowsecurity)]
        if no_rls or len(rls) != len(TENANT_TABLES):
            problems.append(f"row-level security not forced on: {', '.join(no_rls) or 'some tables'}")
        print(f"row-level security forced on {len(rls) - len(no_rls)} of {len(TENANT_TABLES)} tables")

        partition = f"candidate_chunks_{tenant.lower()}"
        part_indexes = conn.execute(
            text("SELECT indexname FROM pg_indexes WHERE tablename = :p"), {"p": partition}
        ).scalars().all()
        if not part_indexes:
            problems.append(f"no partition {partition}: run python -m scripts.setup_organization")
        else:
            print(f"partition {partition}: {len(part_indexes)} indexes")
            if not any(i.endswith("_bm25") for i in part_indexes):
                problems.append(f"partition {partition} has no BM25 index")

    who, isolation = _check_app_connection(tenant)
    print(f"app connection runs as: {who}")
    print(f"tenant isolation through the app connection: {isolation}")
    if "SUPERUSER" in who or who != settings.app_db_role:
        problems.append(f"the app connection runs as {who}, expected {settings.app_db_role}")
    if isolation != "ok":
        problems.append(f"tenant isolation failed: {isolation}")

    if problems:
        print("\nPROBLEMS:")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("\nAll checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
