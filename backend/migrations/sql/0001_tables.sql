-- Tables, constraints and B-tree/GIN/HNSW/BRIN indexes for the initial schema.
-- Generated once from app/models (SQLAlchemy) and frozen here, so this migration
-- never changes when the models change later. Do not edit by hand.

CREATE TABLE audit_log (
	tenant_id CHAR(24) NOT NULL, 
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	user_id CHAR(24), 
	action TEXT NOT NULL, 
	entity_type TEXT NOT NULL, 
	entity_id UUID, 
	ip_address INET, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (tenant_id, id), 
	CONSTRAINT audit_log_entity_chk CHECK (entity_type IN ('candidate', 'resume_file'))
);

CREATE INDEX audit_log_entity_idx ON audit_log (tenant_id, entity_type, entity_id);

CREATE INDEX audit_log_created_brin ON audit_log USING brin (created_at);

CREATE TABLE ingestion_runs (
	tenant_id CHAR(24) NOT NULL, 
	id UUID NOT NULL, 
	source TEXT NOT NULL, 
	mode TEXT NOT NULL, 
	status TEXT NOT NULL, 
	openai_batch_ids TEXT[] DEFAULT '{}' NOT NULL, 
	total_files INTEGER NOT NULL, 
	indexed_count INTEGER NOT NULL, 
	duplicate_count INTEGER NOT NULL, 
	failed_count INTEGER NOT NULL, 
	started_by CHAR(24), 
	started_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	finished_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (tenant_id, id), 
	CONSTRAINT ingestion_runs_source_chk CHECK (source IN ('upload', 'zip', 'api')), 
	CONSTRAINT ingestion_runs_mode_chk CHECK (mode IN ('realtime', 'bulk')), 
	CONSTRAINT ingestion_runs_status_chk CHECK (status IN ('running', 'waiting_batch', 'completed', 'failed', 'cancelled')), 
	CONSTRAINT ingestion_runs_counts_chk CHECK (total_files >= 0 AND indexed_count >= 0 AND duplicate_count >= 0 AND failed_count >= 0 AND indexed_count + duplicate_count + failed_count <= total_files)
);

CREATE INDEX ingestion_runs_recent_idx ON ingestion_runs (tenant_id, started_at DESC);

CREATE TABLE locations (
	id SERIAL NOT NULL, 
	level TEXT NOT NULL, 
	city TEXT, 
	state TEXT, 
	country_code VARCHAR(2) NOT NULL, 
	aliases TEXT[] DEFAULT '{}' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT locations_level_chk CHECK (level IN ('city', 'state', 'country')), 
	CONSTRAINT locations_level_fields_chk CHECK ((level = 'city' AND city IS NOT NULL AND state IS NOT NULL) OR (level = 'state' AND city IS NULL AND state IS NOT NULL) OR (level = 'country' AND city IS NULL AND state IS NULL)), 
	CONSTRAINT locations_country_chk CHECK (country_code ~ '^[A-Z]{2}$')
);

CREATE UNIQUE INDEX locations_place_uq ON locations (country_code, state, city) NULLS NOT DISTINCT;

CREATE INDEX locations_aliases_gin ON locations USING gin (aliases);

CREATE TABLE search_queries (
	tenant_id CHAR(24) NOT NULL, 
	id UUID NOT NULL, 
	user_id CHAR(24), 
	raw_query TEXT NOT NULL, 
	parsed JSONB, 
	result_ids UUID[], 
	latency_ms INTEGER, 
	versions JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (tenant_id, id), 
	CONSTRAINT search_queries_latency_chk CHECK (latency_ms IS NULL OR latency_ms >= 0)
);

CREATE INDEX search_queries_user_idx ON search_queries (tenant_id, user_id, created_at DESC);

CREATE TABLE skills (
	id SERIAL NOT NULL, 
	name TEXT NOT NULL, 
	display_name TEXT NOT NULL, 
	category TEXT, 
	is_verified BOOLEAN DEFAULT false NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT skills_category_chk CHECK (category IS NULL OR category IN ('language', 'framework', 'library', 'database', 'cloud', 'devops', 'tool', 'domain', 'soft')), 
	CONSTRAINT skills_name_chk CHECK (name = lower(name) AND length(name) BETWEEN 1 AND 60), 
	UNIQUE (name)
);

CREATE TABLE candidates (
	tenant_id CHAR(24) NOT NULL, 
	id UUID NOT NULL, 
	full_name TEXT, 
	email_enc BYTEA, 
	phone_enc BYTEA, 
	email_hash TEXT, 
	phone_hash TEXT, 
	linkedin_url TEXT, 
	github_url TEXT, 
	portfolio_url TEXT, 
	location_id INTEGER, 
	resume_summary TEXT, 
	total_exp_months INTEGER DEFAULT 0 NOT NULL, 
	professional_exp_months INTEGER DEFAULT 0 NOT NULL, 
	skill_ids INTEGER[] DEFAULT '{}' NOT NULL, 
	latest_resume_id UUID, 
	last_resume_at TIMESTAMP WITH TIME ZONE, 
	deleted_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (tenant_id, id), 
	CONSTRAINT candidates_exp_chk CHECK (total_exp_months >= 0 AND professional_exp_months >= 0 AND professional_exp_months <= total_exp_months), 
	FOREIGN KEY(location_id) REFERENCES locations (id)
);

CREATE INDEX candidates_prof_exp_idx ON candidates (tenant_id, professional_exp_months) WHERE deleted_at IS NULL;

CREATE INDEX candidates_linkedin_idx ON candidates (tenant_id, linkedin_url);

CREATE INDEX candidates_email_hash_idx ON candidates (tenant_id, email_hash);

CREATE INDEX candidates_skill_ids_gin ON candidates USING gin (tenant_id, skill_ids);

CREATE INDEX candidates_total_exp_idx ON candidates (tenant_id, total_exp_months) WHERE deleted_at IS NULL;

CREATE INDEX candidates_phone_hash_idx ON candidates (tenant_id, phone_hash);

CREATE INDEX candidates_name_trgm ON candidates USING gin (tenant_id, full_name gin_trgm_ops);

CREATE INDEX candidates_location_idx ON candidates (tenant_id, location_id) WHERE deleted_at IS NULL;

CREATE TABLE institutions (
	id SERIAL NOT NULL, 
	name TEXT NOT NULL, 
	location_id INTEGER, 
	tier TEXT, 
	aliases TEXT[] DEFAULT '{}' NOT NULL, 
	is_verified BOOLEAN DEFAULT false NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT institutions_tier_chk CHECK (tier IS NULL OR tier IN ('tier1', 'tier2', 'tier3')), 
	UNIQUE (name), 
	FOREIGN KEY(location_id) REFERENCES locations (id)
);

CREATE INDEX institutions_aliases_gin ON institutions USING gin (aliases);

CREATE TABLE skill_aliases (
	alias TEXT NOT NULL, 
	skill_id INTEGER NOT NULL, 
	PRIMARY KEY (alias), 
	CONSTRAINT skill_aliases_alias_chk CHECK (alias = lower(btrim(alias)) AND alias <> ''), 
	FOREIGN KEY(skill_id) REFERENCES skills (id) ON DELETE CASCADE
);

CREATE INDEX skill_aliases_skill_idx ON skill_aliases (skill_id);

CREATE TABLE candidate_skills (
	tenant_id CHAR(24) NOT NULL, 
	candidate_id UUID NOT NULL, 
	skill_id INTEGER NOT NULL, 
	years NUMERIC(4, 1), 
	last_used DATE, 
	sources TEXT[] NOT NULL, 
	PRIMARY KEY (tenant_id, candidate_id, skill_id), 
	CONSTRAINT candidate_skills_candidate_fk FOREIGN KEY(tenant_id, candidate_id) REFERENCES candidates (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT cand_skills_years_chk CHECK (years IS NULL OR years BETWEEN 0 AND 60), 
	CONSTRAINT cand_skills_sources_chk CHECK (cardinality(sources) >= 1 AND sources <@ ARRAY['listed', 'experience', 'project']::text[]), 
	FOREIGN KEY(skill_id) REFERENCES skills (id)
);

CREATE INDEX cand_skills_filter_idx ON candidate_skills (tenant_id, skill_id, years);

CREATE TABLE resume_files (
	tenant_id CHAR(24) NOT NULL, 
	id UUID NOT NULL, 
	ingestion_run_id UUID, 
	candidate_id UUID, 
	original_filename TEXT NOT NULL, 
	storage_key TEXT NOT NULL, 
	file_size_bytes BIGINT NOT NULL, 
	file_hash VARCHAR(64), 
	detected_format TEXT, 
	status TEXT NOT NULL, 
	duplicate_of UUID, 
	error_code TEXT, 
	error_message TEXT, 
	warnings JSONB DEFAULT '[]' NOT NULL, 
	attempts SMALLINT NOT NULL, 
	locked_until TIMESTAMP WITH TIME ZONE, 
	raw_text TEXT, 
	page_count SMALLINT, 
	extraction JSONB, 
	extraction_model TEXT, 
	extraction_version INTEGER, 
	uploaded_by CHAR(24), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	processed_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (tenant_id, id), 
	CONSTRAINT resume_files_run_fk FOREIGN KEY(tenant_id, ingestion_run_id) REFERENCES ingestion_runs (tenant_id, id) ON DELETE SET NULL (ingestion_run_id), 
	CONSTRAINT resume_files_candidate_fk FOREIGN KEY(tenant_id, candidate_id) REFERENCES candidates (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT resume_files_duplicate_of_fk FOREIGN KEY(tenant_id, duplicate_of) REFERENCES resume_files (tenant_id, id) ON DELETE SET NULL (duplicate_of), 
	CONSTRAINT resume_files_status_chk CHECK (status IN ('queued', 'text_ready', 'extracting', 'extracted', 'saved', 'searchable', 'duplicate', 'failed')), 
	CONSTRAINT resume_files_format_chk CHECK (detected_format IS NULL OR detected_format IN ('pdf', 'docx', 'unsupported')), 
	CONSTRAINT resume_files_size_chk CHECK (file_size_bytes > 0), 
	CONSTRAINT resume_files_hash_chk CHECK (file_hash IS NULL OR length(file_hash) = 64), 
	CONSTRAINT resume_files_attempts_chk CHECK (attempts >= 0), 
	CONSTRAINT resume_files_pages_chk CHECK (page_count IS NULL OR page_count >= 0)
);

CREATE INDEX resume_files_candidate_idx ON resume_files (tenant_id, candidate_id);

CREATE UNIQUE INDEX resume_files_hash_uq ON resume_files (tenant_id, file_hash) WHERE file_hash IS NOT NULL AND status NOT IN ('duplicate', 'failed');

CREATE INDEX resume_files_status_idx ON resume_files (tenant_id, status);

CREATE INDEX resume_files_run_idx ON resume_files (tenant_id, ingestion_run_id);

CREATE TABLE search_feedback (
	tenant_id CHAR(24) NOT NULL, 
	search_id UUID NOT NULL, 
	candidate_id UUID NOT NULL, 
	action TEXT NOT NULL, 
	user_id CHAR(24), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (tenant_id, search_id, candidate_id, action), 
	CONSTRAINT search_feedback_search_fk FOREIGN KEY(tenant_id, search_id) REFERENCES search_queries (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT search_feedback_candidate_fk FOREIGN KEY(tenant_id, candidate_id) REFERENCES candidates (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT search_feedback_action_chk CHECK (action IN ('viewed', 'shortlisted', 'rejected', 'contacted'))
);

CREATE INDEX search_feedback_candidate_idx ON search_feedback (tenant_id, candidate_id);

CREATE TABLE candidate_certifications (
	tenant_id CHAR(24) NOT NULL, 
	id UUID NOT NULL, 
	candidate_id UUID NOT NULL, 
	resume_id UUID NOT NULL, 
	name TEXT NOT NULL, 
	issuer TEXT, 
	issued_year SMALLINT, 
	expires_year SMALLINT, 
	PRIMARY KEY (tenant_id, id), 
	CONSTRAINT candidate_certifications_candidate_fk FOREIGN KEY(tenant_id, candidate_id) REFERENCES candidates (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT candidate_certifications_resume_fk FOREIGN KEY(tenant_id, resume_id) REFERENCES resume_files (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT cand_cert_issued_chk CHECK (issued_year IS NULL OR issued_year BETWEEN 1950 AND 2100), 
	CONSTRAINT cand_cert_years_chk CHECK (issued_year IS NULL OR expires_year IS NULL OR expires_year >= issued_year)
);

CREATE INDEX cand_cert_candidate_idx ON candidate_certifications (tenant_id, candidate_id);

CREATE INDEX cand_cert_name_trgm ON candidate_certifications USING gin (tenant_id, name gin_trgm_ops);

CREATE INDEX cand_cert_resume_idx ON candidate_certifications (tenant_id, resume_id);

CREATE TABLE candidate_education (
	tenant_id CHAR(24) NOT NULL, 
	id UUID NOT NULL, 
	candidate_id UUID NOT NULL, 
	resume_id UUID NOT NULL, 
	institution_id INTEGER, 
	institution_raw TEXT, 
	degree_level TEXT, 
	degree TEXT, 
	field_of_study TEXT, 
	start_year SMALLINT, 
	end_year SMALLINT, 
	grade TEXT, 
	grade_value NUMERIC(6, 2), 
	grade_scale NUMERIC(6, 2), 
	PRIMARY KEY (tenant_id, id), 
	CONSTRAINT candidate_education_candidate_fk FOREIGN KEY(tenant_id, candidate_id) REFERENCES candidates (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT candidate_education_resume_fk FOREIGN KEY(tenant_id, resume_id) REFERENCES resume_files (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT cand_edu_level_chk CHECK (degree_level IS NULL OR degree_level IN ('class_10', 'class_12', 'diploma', 'bachelors', 'masters', 'phd', 'other')), 
	CONSTRAINT cand_edu_start_chk CHECK (start_year IS NULL OR start_year BETWEEN 1950 AND 2100), 
	CONSTRAINT cand_edu_end_chk CHECK (end_year IS NULL OR end_year BETWEEN 1950 AND 2100), 
	CONSTRAINT cand_edu_years_chk CHECK (start_year IS NULL OR end_year IS NULL OR end_year >= start_year), 
	CONSTRAINT cand_edu_grade_chk CHECK ((grade_value IS NULL AND grade_scale IS NULL) OR (grade_scale IN (4, 5, 10, 100) AND grade_value >= 0 AND grade_value <= grade_scale)), 
	FOREIGN KEY(institution_id) REFERENCES institutions (id)
);

CREATE INDEX cand_edu_resume_idx ON candidate_education (tenant_id, resume_id);

CREATE INDEX cand_edu_degree_idx ON candidate_education (tenant_id, degree_level, degree);

CREATE INDEX cand_edu_institution_idx ON candidate_education (tenant_id, institution_id);

CREATE INDEX cand_edu_candidate_idx ON candidate_education (tenant_id, candidate_id);

CREATE TABLE candidate_experiences (
	tenant_id CHAR(24) NOT NULL, 
	id UUID NOT NULL, 
	candidate_id UUID NOT NULL, 
	resume_id UUID NOT NULL, 
	ordinal SMALLINT NOT NULL, 
	company_name TEXT, 
	title TEXT, 
	employment_type TEXT, 
	domain TEXT, 
	location_raw TEXT, 
	location_id INTEGER, 
	start_date DATE, 
	end_date DATE, 
	is_current BOOLEAN DEFAULT false NOT NULL, 
	duration_months INTEGER, 
	description TEXT, 
	skill_ids INTEGER[] DEFAULT '{}' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (tenant_id, id), 
	CONSTRAINT candidate_experiences_candidate_fk FOREIGN KEY(tenant_id, candidate_id) REFERENCES candidates (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT candidate_experiences_resume_fk FOREIGN KEY(tenant_id, resume_id) REFERENCES resume_files (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT cand_exp_dates_chk CHECK (end_date IS NULL OR start_date IS NULL OR end_date >= start_date), 
	CONSTRAINT cand_exp_current_chk CHECK (NOT (is_current AND end_date IS NOT NULL)), 
	CONSTRAINT cand_exp_ordinal_chk CHECK (ordinal >= 0), 
	CONSTRAINT cand_exp_duration_chk CHECK (duration_months IS NULL OR duration_months BETWEEN 0 AND 600), 
	CONSTRAINT cand_exp_type_chk CHECK (employment_type IS NULL OR employment_type IN ('full_time', 'part_time', 'contract', 'internship', 'freelance')), 
	CONSTRAINT cand_exp_title_or_company_chk CHECK (title IS NOT NULL OR company_name IS NOT NULL), 
	FOREIGN KEY(location_id) REFERENCES locations (id)
);

CREATE INDEX cand_exp_skill_ids_gin ON candidate_experiences USING gin (tenant_id, skill_ids);

CREATE INDEX cand_exp_candidate_idx ON candidate_experiences (tenant_id, candidate_id);

CREATE INDEX cand_exp_resume_idx ON candidate_experiences (tenant_id, resume_id);

CREATE INDEX cand_exp_company_trgm ON candidate_experiences USING gin (tenant_id, company_name gin_trgm_ops);

CREATE TABLE candidate_projects (
	tenant_id CHAR(24) NOT NULL, 
	id UUID NOT NULL, 
	candidate_id UUID NOT NULL, 
	resume_id UUID NOT NULL, 
	experience_id UUID, 
	title TEXT, 
	description TEXT, 
	skill_ids INTEGER[] DEFAULT '{}' NOT NULL, 
	url TEXT, 
	start_date DATE, 
	end_date DATE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (tenant_id, id), 
	CONSTRAINT candidate_projects_candidate_fk FOREIGN KEY(tenant_id, candidate_id) REFERENCES candidates (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT candidate_projects_resume_fk FOREIGN KEY(tenant_id, resume_id) REFERENCES resume_files (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT candidate_projects_experience_fk FOREIGN KEY(tenant_id, experience_id) REFERENCES candidate_experiences (tenant_id, id) ON DELETE SET NULL (experience_id), 
	CONSTRAINT cand_proj_dates_chk CHECK (end_date IS NULL OR start_date IS NULL OR end_date >= start_date), 
	CONSTRAINT cand_proj_content_chk CHECK (title IS NOT NULL OR description IS NOT NULL)
);

CREATE INDEX cand_proj_resume_idx ON candidate_projects (tenant_id, resume_id);

CREATE INDEX cand_proj_experience_idx ON candidate_projects (tenant_id, experience_id);

CREATE INDEX cand_proj_candidate_idx ON candidate_projects (tenant_id, candidate_id);

CREATE INDEX cand_proj_skill_ids_gin ON candidate_projects USING gin (tenant_id, skill_ids);

CREATE TABLE candidate_chunks (
	tenant_id CHAR(24) NOT NULL, 
	id UUID NOT NULL, 
	candidate_id UUID NOT NULL, 
	chunk_type TEXT NOT NULL, 
	experience_id UUID, 
	project_id UUID, 
	content_hash VARCHAR(64) NOT NULL, 
	token_count INTEGER NOT NULL, 
	embedding HALFVEC(1024) NOT NULL, 
	search_text TEXT NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (tenant_id, id), 
	CONSTRAINT candidate_chunks_candidate_fk FOREIGN KEY(tenant_id, candidate_id) REFERENCES candidates (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT candidate_chunks_experience_fk FOREIGN KEY(tenant_id, experience_id) REFERENCES candidate_experiences (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT candidate_chunks_project_fk FOREIGN KEY(tenant_id, project_id) REFERENCES candidate_projects (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT candidate_chunks_type_chk CHECK (chunk_type IN ('summary', 'experience', 'project')), 
	CONSTRAINT candidate_chunks_source_chk CHECK ((chunk_type = 'summary' AND experience_id IS NULL AND project_id IS NULL) OR (chunk_type = 'experience' AND experience_id IS NOT NULL AND project_id IS NULL) OR (chunk_type = 'project' AND experience_id IS NULL AND project_id IS NOT NULL)), 
	CONSTRAINT candidate_chunks_tokens_chk CHECK (token_count > 0), 
	CONSTRAINT candidate_chunks_hash_chk CHECK (length(content_hash) = 64)
)
 PARTITION BY LIST (tenant_id);

CREATE UNIQUE INDEX candidate_chunks_project_uq ON candidate_chunks (tenant_id, project_id) WHERE project_id IS NOT NULL;

CREATE UNIQUE INDEX candidate_chunks_experience_uq ON candidate_chunks (tenant_id, experience_id) WHERE experience_id IS NOT NULL;

CREATE INDEX candidate_chunks_hnsw ON candidate_chunks USING hnsw (embedding halfvec_cosine_ops) WITH (m = 16, ef_construction = 128);

CREATE UNIQUE INDEX candidate_chunks_summary_uq ON candidate_chunks (tenant_id, candidate_id) WHERE chunk_type = 'summary';

CREATE INDEX candidate_chunks_candidate_idx ON candidate_chunks (tenant_id, candidate_id);

ALTER TABLE candidates ADD CONSTRAINT candidates_latest_resume_fk FOREIGN KEY(tenant_id, latest_resume_id) REFERENCES resume_files (tenant_id, id) ON DELETE SET NULL (latest_resume_id);
