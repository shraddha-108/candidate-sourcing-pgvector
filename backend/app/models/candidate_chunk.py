"""candidate_chunks: text pieces searched by meaning (HNSW) and by keywords (BM25). RLS on.

LIST-partitioned by tenant_id: each organization gets its own partition, so its
HNSW and BM25 indexes hold only its own candidates. Partitions are created by the
SQL function create_tenant_chunk_partition(), which also builds that partition's
BM25 index (see migrations/sql/0001_functions_and_security.sql).
"""

import uuid
from datetime import datetime

from pgvector.sqlalchemy import HALFVEC
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, Integer, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.column_types import created_at, one_of, tenant_pk

# Must match the embedding model's output size. Changing the model means re-embedding everything.
EMBEDDING_DIMENSIONS = 1024
CHUNK_TYPES = ("summary", "experience", "project")


class CandidateChunk(Base):
    __tablename__ = "candidate_chunks"

    tenant_id: Mapped[str] = tenant_pk()  # also the partition key
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    candidate_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    chunk_type: Mapped[str] = mapped_column(Text)
    experience_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)  # set for experience chunks
    project_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)  # set for project chunks
    content_hash: Mapped[str] = mapped_column(String(64))  # SHA-256 of the exact text embedded
    token_count: Mapped[int] = mapped_column(Integer)
    embedding: Mapped[list[float]] = mapped_column(HALFVEC(EMBEDDING_DIMENSIONS))
    search_text: Mapped[str] = mapped_column(Text)  # same text, indexed by pg_search for BM25
    created_at: Mapped[datetime] = created_at()

    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "candidate_id"], ["candidates.tenant_id", "candidates.id"],
            ondelete="CASCADE", name="candidate_chunks_candidate_fk",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "experience_id"], ["candidate_experiences.tenant_id", "candidate_experiences.id"],
            ondelete="CASCADE", name="candidate_chunks_experience_fk",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id"], ["candidate_projects.tenant_id", "candidate_projects.id"],
            ondelete="CASCADE", name="candidate_chunks_project_fk",
        ),
        CheckConstraint(one_of("chunk_type", CHUNK_TYPES), name="candidate_chunks_type_chk"),
        CheckConstraint(
            "(chunk_type = 'summary' AND experience_id IS NULL AND project_id IS NULL)"
            " OR (chunk_type = 'experience' AND experience_id IS NOT NULL AND project_id IS NULL)"
            " OR (chunk_type = 'project' AND experience_id IS NULL AND project_id IS NOT NULL)",
            name="candidate_chunks_source_chk",
        ),
        CheckConstraint("token_count > 0", name="candidate_chunks_tokens_chk"),
        CheckConstraint("length(content_hash) = 64", name="candidate_chunks_hash_chk"),
        # Declared once on the parent; Postgres creates it on every partition.
        Index(
            "candidate_chunks_hnsw", "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 128},
            postgresql_ops={"embedding": "halfvec_cosine_ops"},
        ),
        Index("candidate_chunks_candidate_idx", "tenant_id", "candidate_id"),
        Index("candidate_chunks_summary_uq", "tenant_id", "candidate_id", unique=True,
              postgresql_where=text("chunk_type = 'summary'")),
        Index("candidate_chunks_experience_uq", "tenant_id", "experience_id", unique=True,
              postgresql_where=text("experience_id IS NOT NULL")),
        Index("candidate_chunks_project_uq", "tenant_id", "project_id", unique=True,
              postgresql_where=text("project_id IS NOT NULL")),
        {"postgresql_partition_by": "LIST (tenant_id)"},
    )
