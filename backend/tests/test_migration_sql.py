"""Offline checks of the migrations, using the real Postgres parser (pglast).

These catch SQL syntax errors and drift between the models and the migrations
before anything runs against Prisma Postgres.
"""

from pathlib import Path

import pglast
import pytest
from sqlalchemy import create_mock_engine

import app.models  # noqa: F401
from app.core.database import Base
from app.models import TENANT_TABLES

SQL_DIR = Path(__file__).resolve().parent.parent / "migrations" / "sql"
VERSIONS_DIR = SQL_DIR.parent / "versions"
SQL_FILES = [
    "0001_extensions.sql",
    "0001_tables.sql",
    "0001_functions_and_security.sql",
    "0003_candidate_contacts.sql",
]

# Changes later migrations made to objects created in 0001: (text in 0001, text after the change).
# When a model changes, write a new migration AND add its change here.
LATER_MIGRATION_CHANGES = [
    (  # 0002_accept_doc_and_rtf_resumes
        "detected_format IN ('pdf', 'docx', 'unsupported')",
        "detected_format IN ('pdf', 'docx', 'doc', 'rtf', 'unsupported')",
    ),
    (  # 0003_candidate_contacts_table: the four contact columns leave candidates
        "\temail_enc BYTEA, \n\tphone_enc BYTEA, \n\temail_hash TEXT, \n\tphone_hash TEXT, \n",
        "",
    ),
    ("CREATE INDEX candidates_email_hash_idx ON candidates (tenant_id, email_hash);\n", ""),  # 0003
    ("CREATE INDEX candidates_phone_hash_idx ON candidates (tenant_id, phone_hash);\n", ""),  # 0003
]
# Whole tables added by later migrations, as frozen SQL files.
LATER_TABLE_FILES = ["0003_candidate_contacts.sql"]


def _read(name: str) -> str:
    return (SQL_DIR / name).read_text(encoding="utf-8")


def _sql_statements(text: str) -> set[str]:
    body = "\n".join(line for line in text.splitlines() if not line.startswith("--"))
    return {s.strip().rstrip(";") for s in body.split(";\n") if s.strip()}


@pytest.mark.parametrize("name", SQL_FILES)
def test_sql_file_parses_as_postgres(name):
    assert pglast.parse_sql(_read(name))


def test_plpgsql_function_bodies_parse():
    # parse_plpgsql validates every CREATE FUNCTION ... LANGUAGE plpgsql body and DO block.
    assert pglast.parse_plpgsql(_read("0001_functions_and_security.sql"))


def test_all_tables_and_indexes_are_in_the_migrations():
    sql = _read("0001_tables.sql")
    all_table_sql = sql + "".join(_read(name) for name in LATER_TABLE_FILES)
    for table in Base.metadata.tables:
        assert f"CREATE TABLE {table} (" in all_table_sql, table
    # 0001 created 42 index statements (+ 4 indexes behind UNIQUE / PRIMARY KEY constraints,
    # + 1 BM25 index per organization partition).
    assert sql.count("CREATE INDEX") + sql.count("CREATE UNIQUE INDEX") == 42


def test_frozen_sql_matches_current_models():
    """Models == 0001 + the changes of later migrations. If this fails, a model changed
    without a migration: write one (never edit an old one) and list its change above."""
    parts: list[str] = []
    engine = create_mock_engine(
        "postgresql+psycopg://", lambda sql, *a, **k: parts.append(str(sql.compile(dialect=engine.dialect)).strip())
    )
    # The SQLite test fixture rewrites one FK's ON DELETE; compile from a fresh view of the models.
    from app.models.resume_file import ResumeFile

    for fk in ResumeFile.__table__.foreign_key_constraints:
        if fk.name in ("resume_files_run_fk", "resume_files_duplicate_of_fk"):
            fk.ondelete = f"SET NULL ({fk.column_keys[1]})"
    Base.metadata.create_all(engine, checkfirst=False)

    body = _read("0001_tables.sql")
    for before, after in LATER_MIGRATION_CHANGES:
        assert before in body, f"expected 0001 to contain: {before!r}"
        body = body.replace(before, after)
    frozen = _sql_statements(body)
    for name in LATER_TABLE_FILES:
        frozen |= _sql_statements(_read(name))
    current = {p.rstrip(";") for p in parts}
    assert frozen == current


def test_row_level_security_covers_every_tenant_table():
    security_0001 = _read("0001_functions_and_security.sql")
    later = (VERSIONS_DIR / "0003_candidate_contacts_table.py").read_text(encoding="utf-8")
    for table in TENANT_TABLES:
        in_0001 = f"'{table}'" in security_0001
        in_later = f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY" in later and f"ON {table}" in later
        assert in_0001 or in_later, table
    tenant_tables_in_models = {t.name for t in Base.metadata.tables.values() if "tenant_id" in t.c}
    assert tenant_tables_in_models == set(TENANT_TABLES)
