"""Candidates:

    GET /api/candidates/{candidate_id}   everything saved about one candidate (profile page)

Phones and emails are decrypted only here, for display, and every view of contact
details is written to audit_log (who saw whose personal data, and when).
Response shapes match frontend/src/services/backendTypes.ts (CandidateDetail).
"""

import uuid
from datetime import date, datetime

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import insert, select

from app.api.deps import AppSettings, DbSession
from app.core.contact_crypto import decrypt
from app.models import (
    AuditLog,
    Candidate,
    CandidateCertification,
    CandidateContact,
    CandidateEducation,
    CandidateExperience,
    CandidateProject,
    CandidateSkill,
    Institution,
    Location,
    ResumeFile,
    Skill,
)

router = APIRouter(prefix="/candidates", tags=["candidates"])


# ---------------------------------------------------------------- response shapes


class ExperienceOut(BaseModel):
    id: uuid.UUID
    title: str | None
    company: str | None
    location: str | None
    employment_type: str | None
    start: str | None  # "2021-04"
    end: str | None
    is_current: bool
    duration_months: int | None
    domain: str | None
    description: str | None
    skills: list[str]


class ProjectOut(BaseModel):
    id: uuid.UUID
    name: str | None
    description: str | None
    url: str | None
    skills: list[str]


class EducationOut(BaseModel):
    id: uuid.UUID
    institution: str | None
    degree: str | None
    degree_level: str | None
    field_of_study: str | None
    start_year: int | None
    end_year: int | None
    grade: str | None


class CertificationOut(BaseModel):
    id: uuid.UUID
    name: str
    issuer: str | None
    issued_year: int | None
    expires_year: int | None


class SkillOut(BaseModel):
    name: str
    years: float | None
    last_used_year: int | None


class ResumeOut(BaseModel):
    id: uuid.UUID
    file_name: str
    uploaded_at: datetime


class CandidateDetailOut(BaseModel):
    id: uuid.UUID
    full_name: str
    current_title: str | None
    current_company: str | None
    location: str | None
    total_exp_months: int
    professional_exp_months: int
    skills: list[str]
    emails: list[str]  # primary first
    phones: list[str]  # primary first
    linkedin_url: str | None
    github_url: str | None
    portfolio_url: str | None
    resume_summary: str | None
    experiences: list[ExperienceOut]
    projects: list[ProjectOut]
    education: list[EducationOut]
    certifications: list[CertificationOut]
    skill_details: list[SkillOut]
    resume: ResumeOut | None


# ---------------------------------------------------------------- endpoint


def _ym(d: date | None) -> str | None:
    return f"{d.year:04d}-{d.month:02d}" if d else None


def _place(loc: Location | None) -> str | None:
    if loc is None:
        return None
    return ", ".join(p for p in (loc.city, loc.state) if p) or loc.country_code


@router.get("/{candidate_id}", response_model=CandidateDetailOut)
def get_candidate(candidate_id: uuid.UUID, db: DbSession, settings: AppSettings) -> CandidateDetailOut:
    t = settings.default_tenant_id
    c = db.get(Candidate, (t, candidate_id))
    if c is None or c.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Candidate not found")

    def rows(model, *order):
        return db.scalars(select(model).where(model.tenant_id == t, model.candidate_id == candidate_id).order_by(*order)).all()

    jobs = rows(CandidateExperience, CandidateExperience.ordinal)
    projects = rows(CandidateProject, CandidateProject.created_at)
    education = rows(CandidateEducation, CandidateEducation.end_year.desc().nulls_first())
    certifications = rows(CandidateCertification, CandidateCertification.issued_year.desc().nulls_last())
    contacts = rows(CandidateContact, CandidateContact.is_primary.desc(), CandidateContact.created_at)

    skill_rows = db.execute(
        select(CandidateSkill, Skill.display_name).join(Skill, Skill.id == CandidateSkill.skill_id)
        .where(CandidateSkill.tenant_id == t, CandidateSkill.candidate_id == candidate_id)
        .order_by(CandidateSkill.years.desc().nulls_last(), Skill.display_name)
    ).all()
    skill_names = {s.skill_id: name for s, name in skill_rows}
    # Skill ids stored on jobs/projects may include ones not in candidate_skills (none today), so look all up.
    all_ids = {i for j in jobs for i in j.skill_ids} | {i for p in projects for i in p.skill_ids}
    missing = all_ids - set(skill_names)
    if missing:
        skill_names |= dict(db.execute(select(Skill.id, Skill.display_name).where(Skill.id.in_(missing))).all())

    location_ids = {c.location_id} | {j.location_id for j in jobs}
    locations = {loc.id: loc for loc in db.scalars(select(Location).where(Location.id.in_(location_ids - {None})))}
    inst_ids = {e.institution_id for e in education} - {None}
    institutions = dict(db.execute(select(Institution.id, Institution.name).where(Institution.id.in_(inst_ids))).all()) if inst_ids else {}
    resume = db.get(ResumeFile, (t, c.latest_resume_id)) if c.latest_resume_id else None

    # Contact details are personal data: record that they were shown.
    if contacts:
        db.execute(insert(AuditLog).values(tenant_id=t, action="candidate.view_contact", entity_type="candidate",
                                           entity_id=candidate_id))
        db.commit()

    current = jobs[0] if jobs else None
    return CandidateDetailOut(
        id=c.id,
        full_name=c.full_name or "Unnamed candidate",
        current_title=current.title if current else None,
        current_company=current.company_name if current else None,
        location=_place(locations.get(c.location_id)),
        total_exp_months=c.total_exp_months,
        professional_exp_months=c.professional_exp_months,
        skills=[name for _, name in skill_rows],
        emails=[decrypt(x.value_enc) for x in contacts if x.kind == "email"],
        phones=[decrypt(x.value_enc) for x in contacts if x.kind == "phone"],
        linkedin_url=c.linkedin_url,
        github_url=c.github_url,
        portfolio_url=c.portfolio_url,
        resume_summary=c.resume_summary,
        experiences=[ExperienceOut(
            id=j.id, title=j.title, company=j.company_name,
            location=_place(locations.get(j.location_id)) or j.location_raw,
            employment_type=j.employment_type, start=_ym(j.start_date), end=_ym(j.end_date),
            is_current=j.is_current, duration_months=j.duration_months, domain=j.domain,
            description=j.description, skills=[skill_names[i] for i in j.skill_ids if i in skill_names],
        ) for j in jobs],
        projects=[ProjectOut(id=p.id, name=p.title, description=p.description, url=p.url,
                             skills=[skill_names[i] for i in p.skill_ids if i in skill_names]) for p in projects],
        education=[EducationOut(
            id=e.id, institution=institutions.get(e.institution_id) or e.institution_raw, degree=e.degree,
            degree_level=e.degree_level, field_of_study=e.field_of_study, start_year=e.start_year,
            end_year=e.end_year, grade=e.grade,
        ) for e in education],
        certifications=[CertificationOut(id=x.id, name=x.name, issuer=x.issuer, issued_year=x.issued_year,
                                         expires_year=x.expires_year) for x in certifications],
        skill_details=[SkillOut(name=name, years=float(s.years) if s.years is not None else None,
                                last_used_year=s.last_used.year if s.last_used else None) for s, name in skill_rows],
        resume=ResumeOut(id=resume.id, file_name=resume.original_filename, uploaded_at=resume.created_at) if resume else None,
    )
