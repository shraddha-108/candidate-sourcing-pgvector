-- Extensions used by the schema. Must run before the tables.

CREATE EXTENSION IF NOT EXISTS vector;     -- halfvec column + HNSW index (needs 0.8+ for iterative scan)
CREATE EXTENSION IF NOT EXISTS pg_trgm;    -- trigram indexes: fuzzy name, company, certification search
CREATE EXTENSION IF NOT EXISTS btree_gin;  -- lets GIN indexes start with tenant_id

-- pg_search (ParadeDB) gives BM25 keyword search. If this database does not offer it,
-- the schema is still created and BM25 indexes are skipped with a warning.
DO $$
BEGIN
  CREATE EXTENSION IF NOT EXISTS pg_search;
EXCEPTION WHEN OTHERS THEN
  RAISE WARNING 'pg_search is not available (%): BM25 indexes will be skipped', SQLERRM;
END $$;
