"""Initial schema: extensions, 16 tables, indexes, row-level security, chunk partitions.

Revision ID: 0001
Revises:
Create Date: 2026-12-09
"""

from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def _run_sql_file(name: str) -> None:
    """Run a .sql file as-is. Uses the raw psycopg cursor with no parameters, so the
    file may hold several statements, DO $$ blocks, % signs and :: casts."""
    sql = (SQL_DIR / name).read_text(encoding="utf-8")
    dbapi_conn = op.get_bind().connection.dbapi_connection
    with dbapi_conn.cursor() as cur:
        cur.execute(sql)


def upgrade() -> None:
    _run_sql_file("0001_extensions.sql")
    _run_sql_file("0001_tables.sql")
    _run_sql_file("0001_functions_and_security.sql")


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS
          audit_log, search_feedback, search_queries, candidate_chunks,
          candidate_skills, candidate_certifications, candidate_education,
          candidate_projects, candidate_experiences, resume_files, ingestion_runs,
          candidates, institutions, locations, skill_aliases, skills
        CASCADE;
        DROP FUNCTION IF EXISTS create_tenant_chunk_partition(char);
        DROP FUNCTION IF EXISTS audit_log_insert_only();
        DROP FUNCTION IF EXISTS app_tenant_id();
        DROP FUNCTION IF EXISTS set_updated_at();
        """
    )
