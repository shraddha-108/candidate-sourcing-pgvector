"""Prepares the database for one organization: creates its candidate_chunks partition
(with its HNSW and BM25 indexes).

    python -m scripts.setup_organization                # uses DEFAULT_TENANT_ID from .env
    python -m scripts.setup_organization 65f1a2b3...    # another organization

Run once per organization, after `alembic upgrade head`. Safe to run twice.
"""

import sys

from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import get_admin_engine


def main(tenant_id: str) -> None:
    with get_admin_engine().begin() as conn:
        partition = conn.execute(text("SELECT create_tenant_chunk_partition(:t)"), {"t": tenant_id}).scalar_one()
        indexes = conn.execute(
            text("SELECT indexname FROM pg_indexes WHERE tablename = :p ORDER BY indexname"), {"p": partition}
        ).scalars().all()
    print(f"Partition ready: {partition}")
    for name in indexes:
        print(f"  index: {name}")
    if not any(name.endswith("_bm25") for name in indexes):
        print("  WARNING: no BM25 index (pg_search missing or failed); keyword search will not work.")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else get_settings().default_tenant_id)
