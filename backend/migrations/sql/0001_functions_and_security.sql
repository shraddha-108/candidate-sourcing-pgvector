-- Functions, updated_at triggers, row-level security and the per-organization
-- partition function for candidate_chunks. Runs after the tables.

-- ---------------------------------------------------------------------------
-- updated_at is set by the database on every UPDATE, whatever code runs it.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  NEW.updated_at := now();
  RETURN NEW;
END $$;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['candidates', 'candidate_experiences', 'candidate_projects', 'resume_files'] LOOP
    EXECUTE format(
      'CREATE TRIGGER %I BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION set_updated_at()',
      t || '_updated_at', t);
  END LOOP;
END $$;

-- ---------------------------------------------------------------------------
-- Row-level security: every per-organization table only shows rows whose
-- tenant_id equals app.tenant_id, which the app sets at the start of each
-- transaction:  SELECT set_config('app.tenant_id', '<24-char id>', true)
-- When it is not set, app_tenant_id() is NULL and no rows are visible.
-- FORCE makes the rule apply to the table owner too (the app connects as owner).
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION app_tenant_id() RETURNS char(24)
LANGUAGE sql STABLE AS $$
  SELECT NULLIF(current_setting('app.tenant_id', true), '')::char(24)
$$;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'candidates', 'candidate_experiences', 'candidate_projects', 'candidate_education',
    'candidate_certifications', 'candidate_skills', 'ingestion_runs', 'resume_files',
    'candidate_chunks', 'search_queries', 'search_feedback', 'audit_log'
  ] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON %I USING (tenant_id = app_tenant_id()) WITH CHECK (tenant_id = app_tenant_id())',
      t);
  END LOOP;
END $$;

-- audit_log is insert-only: no updates or deletes through the app.
CREATE OR REPLACE FUNCTION audit_log_insert_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'audit_log is insert-only';
END $$;

CREATE TRIGGER audit_log_no_change BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION audit_log_insert_only();

-- ---------------------------------------------------------------------------
-- One candidate_chunks partition per organization. Call once when an
-- organization starts using the product:
--   SELECT create_tenant_chunk_partition('65f1a2b3c4d5e6f708192a3b');
-- The HNSW and B-tree indexes declared on the parent are created on the new
-- partition automatically. The BM25 index is created here, per partition.
-- Safe to call twice.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION create_tenant_chunk_partition(t char(24)) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE
  part text := 'candidate_chunks_' || lower(t);
BEGIN
  IF t !~ '^[0-9a-fA-F]{24}$' THEN
    RAISE EXCEPTION 'tenant id must be 24 hex characters, got %', t;
  END IF;

  EXECUTE format('CREATE TABLE IF NOT EXISTS %I PARTITION OF candidate_chunks FOR VALUES IN (%L)', part, t);

  IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_search') THEN
    BEGIN
      EXECUTE format(
        'CREATE INDEX IF NOT EXISTS %I ON %I USING bm25 (id, search_text) WITH (key_field = %L)',
        part || '_bm25', part, 'id');
    EXCEPTION WHEN OTHERS THEN
      RAISE WARNING 'BM25 index on % was not created: %', part, SQLERRM;
    END;
  ELSE
    RAISE WARNING 'pg_search is not installed: % has no BM25 index', part;
  END IF;

  RETURN part;
END $$;
