-- candidate_contacts table and its indexes (migration 0003).
-- Generated once from app/models/candidate_contact.py and frozen here. Do not edit by hand.

CREATE TABLE candidate_contacts (
	tenant_id CHAR(24) NOT NULL, 
	id UUID NOT NULL, 
	candidate_id UUID NOT NULL, 
	kind TEXT NOT NULL, 
	value_enc BYTEA NOT NULL, 
	value_hash TEXT NOT NULL, 
	is_primary BOOLEAN DEFAULT false NOT NULL, 
	source_resume_id UUID, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (tenant_id, id), 
	CONSTRAINT candidate_contacts_candidate_fk FOREIGN KEY(tenant_id, candidate_id) REFERENCES candidates (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT candidate_contacts_resume_fk FOREIGN KEY(tenant_id, source_resume_id) REFERENCES resume_files (tenant_id, id) ON DELETE SET NULL (source_resume_id), 
	CONSTRAINT candidate_contacts_kind_chk CHECK (kind IN ('phone', 'email'))
);

CREATE UNIQUE INDEX candidate_contacts_lookup_uq ON candidate_contacts (tenant_id, kind, value_hash, candidate_id);

CREATE INDEX candidate_contacts_candidate_idx ON candidate_contacts (tenant_id, candidate_id);

CREATE UNIQUE INDEX candidate_contacts_primary_uq ON candidate_contacts (tenant_id, candidate_id, kind) WHERE is_primary;
