"""Saving: writes one validated AI extraction as candidate rows in Postgres.

Runs inside the caller's transaction, so a crash leaves the old profile or the new
one, never half of each:
  1. skill names -> ids (unknown skills are added as unverified), places and colleges
     -> ids, durations, total / professional experience, years per skill (normalizer.py)
  2. same person? any of the resume's phones/emails (hashes in candidate_contacts) or
     the same LinkedIn link -> update that candidate; otherwise create one
  3. candidate row + jobs, projects, education, certifications, skills (one multi-row
     INSERT per table) + new contacts, encrypted

Statements per resume: ~10 for a new candidate, ~16 when updating one.
"""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import delete, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.contact_crypto import contact_hash, encrypt
from app.ingestion.normalizer import (
    ReferenceLookups,
    _month_index,
    alias_key,
    job_interval,
    load_reference,
    merged_months,
    normalise_degree,
    resolve_institution,
    resolve_location,
    skill_slug,
    ym_to_date,
)
from app.ingestion.parser import ExtractedResume
from app.models import (
    Candidate,
    CandidateCertification,
    CandidateContact,
    CandidateEducation,
    CandidateExperience,
    CandidateProject,
    CandidateSkill,
    ResumeFile,
    Skill,
    SkillAlias,
)

@dataclass
class SaveResult:
    candidate_id: uuid.UUID
    is_new: bool
    warnings: list[str] = field(default_factory=list)


def _resolve_skills(db: Session, names: list[str], lookups: ReferenceLookups) -> dict[str, int]:
    """Written skill name -> skill id. Unknown skills are added (is_verified = false) with
    their spelling as an alias, so nothing the resume says is lost."""
    resolved: dict[str, int] = {}
    unknown: dict[str, str] = {}  # alias key -> written name
    for name in names:
        key = alias_key(name)
        if key in lookups.skill_by_alias:
            resolved[name] = lookups.skill_by_alias[key]
        elif skill_slug(name):
            unknown.setdefault(key, name)
    if unknown:
        slugs = {key: skill_slug(name) for key, name in unknown.items()}
        db.execute(
            pg_insert(Skill)
            .values([{"name": slugs[k], "display_name": n[:100], "is_verified": False} for k, n in unknown.items()])
            .on_conflict_do_nothing(index_elements=["name"])
        )
        ids = dict(db.execute(select(Skill.name, Skill.id).where(Skill.name.in_(set(slugs.values())))).all())
        db.execute(
            pg_insert(SkillAlias)
            .values([{"alias": k, "skill_id": ids[s]} for k, s in slugs.items() if s in ids])
            .on_conflict_do_nothing(index_elements=["alias"])
        )
        for key, name in unknown.items():
            if slugs[key] in ids:
                lookups.skill_by_alias[key] = ids[slugs[key]]
                resolved[name] = ids[slugs[key]]
    for name in names:
        if name not in resolved and alias_key(name) in lookups.skill_by_alias:
            resolved[name] = lookups.skill_by_alias[alias_key(name)]
    return resolved


def _find_existing_candidate(
    db: Session, tenant_id: str, hashes: list[tuple[str, str]], linkedin: str | None
) -> tuple[uuid.UUID | None, list[str]]:
    """Same person = any phone/email hash or the LinkedIn link matches. One statement."""
    if not hashes and not linkedin:
        return None, []
    rows = db.execute(
        text(
            """
            SELECT c.id, c.last_resume_at
            FROM candidates c
            WHERE c.tenant_id = :t AND (
                c.id IN (SELECT cc.candidate_id
                         FROM candidate_contacts cc
                         JOIN unnest(CAST(:kinds AS text[]), CAST(:hashes AS text[])) AS k(kind, hash)
                           ON cc.kind = k.kind AND cc.value_hash = k.hash   -- uses candidate_contacts_lookup_uq
                         WHERE cc.tenant_id = :t)
                OR (CAST(:linkedin AS text) IS NOT NULL AND c.linkedin_url = CAST(:linkedin AS text)))
            ORDER BY c.last_resume_at DESC NULLS LAST
            """
        ),
        {"t": tenant_id, "kinds": [k for k, _ in hashes], "hashes": [h for _, h in hashes], "linkedin": linkedin},
    ).all()
    if not rows:
        return None, []
    warnings = []
    if len(rows) > 1:
        warnings.append(f"This resume matches {len(rows)} existing candidates; the most recently updated one was used")
    return rows[0].id, warnings


def save_candidate(
    db: Session,
    tenant_id: str,
    resume_file: ResumeFile,
    resume: ExtractedResume,
    today: date | None = None,
    candidate_id: uuid.UUID | None = None,
) -> SaveResult:
    """candidate_id: rebuild this known candidate (used when one of their resumes is deleted
    and the profile is rebuilt from another). Otherwise the person is looked up by contacts."""
    today = today or date.today()
    lookups = load_reference(db)

    # ---- contacts: normalised values were produced by validation (+91..., lower-case email)
    contacts = [("phone", p) for p in resume.phones] + [("email", e) for e in resume.emails]
    hashes = [(kind, contact_hash(kind, value)) for kind, value in contacts]

    if candidate_id is not None:
        existing_id, warnings = candidate_id, []
    else:
        existing_id, warnings = _find_existing_candidate(db, tenant_id, hashes, resume.linkedin_url)
    candidate_id = existing_id or uuid.uuid4()

    # ---- skills
    all_names = [s.name for s in resume.skills]
    all_names += [n for e in resume.experiences for n in e.skills] + [n for p in resume.projects for n in p.skills]
    skill_ids = _resolve_skills(db, list(dict.fromkeys(all_names)), lookups)

    # ---- jobs (most recent first: current jobs, then by end date, then start date)
    jobs = sorted(
        enumerate(resume.experiences),
        key=lambda ij: (not ij[1].is_current, -(_month_index(ym_to_date(ij[1].end) or today)),
                        -(_month_index(ym_to_date(ij[1].start) or date(1900, 1, 1))), ij[0]),
    )
    experience_rows, job_ids_by_index, intervals, professional = [], {}, [], []
    skill_intervals: dict[int, list[tuple[int, int]]] = {}
    skill_last_used: dict[int, date] = {}
    for ordinal, (index, e) in enumerate(jobs):
        start, end = ym_to_date(e.start), ym_to_date(e.end)
        interval = job_interval(start, end, e.is_current, today)
        job_id = uuid.uuid4()
        job_ids_by_index[index] = job_id
        ids = sorted({skill_ids[n] for n in e.skills if n in skill_ids})
        if interval:
            intervals.append(interval)
            if e.employment_type != "internship":
                professional.append(interval)
            for sid in ids:
                skill_intervals.setdefault(sid, []).append(interval)
                last = today.replace(day=1) if e.is_current else end
                if last and (sid not in skill_last_used or last > skill_last_used[sid]):
                    skill_last_used[sid] = last
        experience_rows.append({
            "tenant_id": tenant_id, "id": job_id, "candidate_id": candidate_id, "resume_id": resume_file.id,
            "ordinal": ordinal, "company_name": e.company, "title": e.title, "employment_type": e.employment_type,
            "domain": e.domain, "location_raw": e.location, "location_id": resolve_location(e.location, lookups),
            "start_date": start, "end_date": None if e.is_current else end, "is_current": e.is_current,
            "duration_months": (interval[1] - interval[0] + 1) if interval else None,
            "description": e.description, "skill_ids": ids,
        })

    project_rows = [{
        "tenant_id": tenant_id, "id": uuid.uuid4(), "candidate_id": candidate_id, "resume_id": resume_file.id,
        "experience_id": job_ids_by_index.get(p.experience_index) if p.experience_index is not None else None,
        "title": p.name, "description": p.description, "url": p.url,
        "skill_ids": sorted({skill_ids[n] for n in p.skills if n in skill_ids}),
    } for p in resume.projects]

    education_rows = [{
        "tenant_id": tenant_id, "id": uuid.uuid4(), "candidate_id": candidate_id, "resume_id": resume_file.id,
        "institution_id": resolve_institution(ed.institution, lookups), "institution_raw": ed.institution,
        "degree_level": ed.degree_level, "degree": normalise_degree(ed.degree), "field_of_study": ed.field_of_study,
        "start_year": ed.start_year, "end_year": ed.end_year, "grade": ed.grade,
        "grade_value": Decimal(str(ed.grade_value)) if ed.grade_value is not None else None,
        "grade_scale": Decimal(str(ed.grade_scale)) if ed.grade_scale is not None else None,
    } for ed in resume.education]

    certification_rows = [{
        "tenant_id": tenant_id, "id": uuid.uuid4(), "candidate_id": candidate_id, "resume_id": resume_file.id,
        "name": c.name, "issuer": c.issuer, "issued_year": c.issued_year, "expires_year": c.expires_year,
    } for c in resume.certifications]

    # ---- candidate_skills: where each skill came from, years from merged job ranges
    listed = {skill_ids[s.name] for s in resume.skills if s.name in skill_ids}
    stated_years = {skill_ids[s.name]: s.years_stated for s in resume.skills if s.name in skill_ids and s.years_stated}
    in_jobs = {sid for row in experience_rows for sid in row["skill_ids"]}
    in_projects = {sid for row in project_rows for sid in row["skill_ids"]}
    skill_rows = []
    for sid in sorted(listed | in_jobs | in_projects):
        sources = [name for name, ids in (("listed", listed), ("experience", in_jobs), ("project", in_projects)) if sid in ids]
        if sid in skill_intervals:
            years = Decimal(merged_months(skill_intervals[sid]) / 12).quantize(Decimal("0.1"))
        else:
            years = Decimal(str(stated_years[sid])).quantize(Decimal("0.1")) if sid in stated_years else None
        skill_rows.append({
            "tenant_id": tenant_id, "candidate_id": candidate_id, "skill_id": sid,
            "years": min(years, Decimal("60")) if years is not None else None,
            "last_used": skill_last_used.get(sid), "sources": sources,
        })

    total_months = merged_months(intervals)
    professional_months = min(merged_months(professional), total_months)
    candidate_values = {
        "full_name": resume.full_name, "linkedin_url": resume.linkedin_url, "github_url": resume.github_url,
        "portfolio_url": resume.portfolio_url, "location_id": resolve_location(resume.location, lookups),
        "resume_summary": resume.summary, "total_exp_months": total_months,
        "professional_exp_months": professional_months, "skill_ids": sorted({r["skill_id"] for r in skill_rows}),
        "latest_resume_id": resume_file.id, "last_resume_at": datetime.now(UTC), "deleted_at": None,
    }

    # ---- write
    if existing_id:
        for model in (CandidateProject, CandidateExperience, CandidateEducation, CandidateCertification, CandidateSkill):
            db.execute(delete(model).where(model.tenant_id == tenant_id, model.candidate_id == candidate_id))
        db.execute(update(Candidate).where(Candidate.tenant_id == tenant_id, Candidate.id == candidate_id)
                   .values(**candidate_values))
        known = {(k, h) for k, h in db.execute(
            select(CandidateContact.kind, CandidateContact.value_hash)
            .where(CandidateContact.tenant_id == tenant_id, CandidateContact.candidate_id == candidate_id))}
        has_primary = set(db.execute(
            select(CandidateContact.kind).where(CandidateContact.tenant_id == tenant_id,
                                                CandidateContact.candidate_id == candidate_id,
                                                CandidateContact.is_primary)).scalars())
    else:
        db.execute(insert(Candidate).values(tenant_id=tenant_id, id=candidate_id, **candidate_values))
        known, has_primary = set(), set()

    contact_rows = []
    for (kind, value), (_, value_hash) in zip(contacts, hashes):
        if (kind, value_hash) in known:
            continue
        known.add((kind, value_hash))
        contact_rows.append({
            "tenant_id": tenant_id, "id": uuid.uuid4(), "candidate_id": candidate_id, "kind": kind,
            "value_enc": encrypt(value), "value_hash": value_hash, "is_primary": kind not in has_primary,
            "source_resume_id": resume_file.id,
        })
        has_primary.add(kind)

    for model, rows in ((CandidateExperience, experience_rows), (CandidateProject, project_rows),
                        (CandidateEducation, education_rows), (CandidateCertification, certification_rows),
                        (CandidateSkill, skill_rows), (CandidateContact, contact_rows)):
        if rows:
            db.execute(insert(model), rows)  # one multi-row INSERT per table

    db.execute(update(ResumeFile).where(ResumeFile.tenant_id == tenant_id, ResumeFile.id == resume_file.id)
               .values(candidate_id=candidate_id))
    return SaveResult(candidate_id=candidate_id, is_new=existing_id is None, warnings=warnings)
