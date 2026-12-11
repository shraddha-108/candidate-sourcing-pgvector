"""All database tables, one file per table. Importing this package registers them on Base.metadata.

Shared reference data (no tenant_id, no RLS):
  skill.py, skill_alias.py, location.py, institution.py
Candidate profile (per organization, RLS on):
  candidate.py, candidate_contact.py, candidate_experience.py, candidate_project.py,
  candidate_education.py, candidate_certification.py, candidate_skill.py
Resume ingestion:
  ingestion_run.py, resume_file.py
Search vectors:
  candidate_chunk.py (partitioned per organization)
Search and audit:
  search_query.py, search_feedback.py, audit_log.py
Shared column helpers:
  column_types.py
"""

from app.models.audit_log import AuditLog
from app.models.candidate import Candidate
from app.models.candidate_certification import CandidateCertification
from app.models.candidate_contact import CandidateContact
from app.models.candidate_chunk import EMBEDDING_DIMENSIONS, CandidateChunk
from app.models.candidate_education import CandidateEducation
from app.models.candidate_experience import CandidateExperience
from app.models.candidate_project import CandidateProject
from app.models.candidate_skill import CandidateSkill
from app.models.ingestion_run import IngestionRun
from app.models.institution import Institution
from app.models.location import Location
from app.models.resume_file import ERROR_MESSAGES, FILE_STATUSES, FINAL_FILE_STATUSES, ResumeFile, file_message
from app.models.search_feedback import SearchFeedback
from app.models.search_query import SearchQuery
from app.models.skill import Skill
from app.models.skill_alias import SkillAlias

# Tables that belong to one organization: row-level security is on for all of them.
TENANT_TABLES = (
    "candidates",
    "candidate_contacts",
    "candidate_experiences",
    "candidate_projects",
    "candidate_education",
    "candidate_certifications",
    "candidate_skills",
    "ingestion_runs",
    "resume_files",
    "candidate_chunks",
    "search_queries",
    "search_feedback",
    "audit_log",
)

__all__ = [
    "EMBEDDING_DIMENSIONS",
    "ERROR_MESSAGES",
    "FILE_STATUSES",
    "FINAL_FILE_STATUSES",
    "file_message",
    "TENANT_TABLES",
    "AuditLog",
    "Candidate",
    "CandidateCertification",
    "CandidateChunk",
    "CandidateContact",
    "CandidateEducation",
    "CandidateExperience",
    "CandidateProject",
    "CandidateSkill",
    "IngestionRun",
    "Institution",
    "Location",
    "ResumeFile",
    "SearchFeedback",
    "SearchQuery",
    "Skill",
    "SkillAlias",
]
