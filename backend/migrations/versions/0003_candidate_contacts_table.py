"""Store every phone number and email of a candidate: new candidate_contacts table.

A resume may list several phones or emails. They move from four single columns on
`candidates` to one row each in `candidate_contacts` (encrypted value + hash +
primary flag), so nothing is lost and duplicate detection matches on any of them.
`candidates` keeps one row per person.

The candidates table is still empty when this runs (no candidate is saved yet),
so the dropped columns hold no data.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-10
"""

from pathlib import Path

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

SQL_FILE = Path(__file__).resolve().parent.parent / "sql" / "0003_candidate_contacts.sql"


def upgrade() -> None:
    dbapi_conn = op.get_bind().connection.dbapi_connection
    with dbapi_conn.cursor() as cur:
        cur.execute(SQL_FILE.read_text(encoding="utf-8"))

    # Same organization isolation as every other per-organization table.
    op.execute("ALTER TABLE candidate_contacts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE candidate_contacts FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON candidate_contacts"
        " USING (tenant_id = app_tenant_id()) WITH CHECK (tenant_id = app_tenant_id())"
    )

    op.drop_index("candidates_email_hash_idx", table_name="candidates")
    op.drop_index("candidates_phone_hash_idx", table_name="candidates")
    for column in ("email_enc", "phone_enc", "email_hash", "phone_hash"):
        op.drop_column("candidates", column)


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE candidates
          ADD COLUMN email_enc BYTEA, ADD COLUMN phone_enc BYTEA,
          ADD COLUMN email_hash TEXT, ADD COLUMN phone_hash TEXT;
        CREATE INDEX candidates_email_hash_idx ON candidates (tenant_id, email_hash);
        CREATE INDEX candidates_phone_hash_idx ON candidates (tenant_id, phone_hash);
        DROP TABLE IF EXISTS candidate_contacts;
        """
    )
