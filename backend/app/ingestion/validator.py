"""Strict checks on the AI's answer, before anything is saved.

The AI's JSON always has the right *shape* (strict schema). This module checks the
*values* and decides, per rule, what happens:

  reject        nothing usable in the resume -> the file is marked failed
  retry         worth asking the AI once more, with the problem explained
                (e.g. a job's end date before its start date)
  clear field   the value becomes null, with a warning
  drop item     one job / project / certificate is left out, with a warning
  warning       kept as is, flagged for a person to check

validate_resume() always returns a cleaned copy with every fallback applied, plus the
warnings, the retry reasons and the reject reason. The caller decides whether to retry
(first attempt) or accept the cleaned copy (second attempt).

Age and date of birth are never extracted (not needed, and could lead to unfair
filtering), so they cannot be wrong.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import urlparse

import phonenumbers
from email_validator import EmailNotValidError, validate_email

from app.ingestion.parser import (
    ExtractedCertification,
    ExtractedEducation,
    ExtractedExperience,
    ExtractedProject,
    ExtractedResume,
    ExtractedSkill,
)

MIN_YEAR = 1950
FUTURE_EDUCATION_YEARS = 6  # expected graduation may be up to 6 years ahead
MAX_JOB_MONTHS = 50 * 12
MAX_DESCRIPTION_CHARS = 5000
MAX_SKILL_YEARS = 50
GRADE_SCALES = (4.0, 5.0, 10.0, 100.0)
LIST_LIMITS = {"experiences": 30, "projects": 30, "education": 20, "certifications": 50, "skills": 150}
MAX_SKILLS_PER_ITEM = 40
DEFAULT_PHONE_REGION = "IN"
MAX_CONTACTS_PER_KIND = 5  # at most 5 phones and 5 emails per candidate

_PLACEHOLDERS = {"", "n/a", "na", "-", "--", "null", "none", "nil", "not available", "not mentioned", "unknown"}
_SPACES = re.compile(r"\s+")
_YEAR_MONTH = re.compile(r"^(\d{4})-(\d{2})$")
_YEAR_ONLY = re.compile(r"^(\d{4})$")
_PHONE_SEPARATORS = re.compile(r"\s*(?:/|,|;|\||\bor\b)\s*")


@dataclass
class ValidationResult:
    resume: ExtractedResume  # cleaned copy, every fallback applied
    warnings: list[str] = field(default_factory=list)
    retry_reasons: list[str] = field(default_factory=list)  # worth one more AI attempt
    reject_reason: str | None = None  # nothing usable: file fails

    @property
    def needs_retry(self) -> bool:
        return bool(self.retry_reasons)


# ---------------------------------------------------------------- small helpers


def clean_text(value: str | None, max_len: int | None = None) -> str | None:
    """Trim, collapse spaces, turn placeholders into None, cut overly long text."""
    if value is None:
        return None
    text = _SPACES.sub(" ", value).strip()
    if text.lower() in _PLACEHOLDERS:
        return None
    if max_len and len(text) > max_len:
        text = text[:max_len].rstrip()
    return text


def clean_multiline(value: str | None) -> str | None:
    """Like clean_text, but keeps line breaks (descriptions with bullet points)."""
    if value is None:
        return None
    lines = [_SPACES.sub(" ", line).strip() for line in value.splitlines()]
    text = "\n".join(line for line in lines if line)
    return None if text.lower() in _PLACEHOLDERS else text


def parse_year_month(value: str | None) -> tuple[int, int] | None:
    """'2021-04' -> (2021, 4); '2021' -> (2021, 1). Anything else -> None."""
    if value is None:
        return None
    m = _YEAR_MONTH.match(value.strip())
    if m:
        year, month = int(m.group(1)), int(m.group(2))
        return (year, month) if 1 <= month <= 12 else None
    m = _YEAR_ONLY.match(value.strip())
    return (int(m.group(1)), 1) if m else None


def _ym(value: tuple[int, int]) -> str:
    return f"{value[0]:04d}-{value[1]:02d}"


def _months(start: tuple[int, int], end: tuple[int, int]) -> int:
    return (end[0] - start[0]) * 12 + (end[1] - start[1])


def _scale_from_grade_text(grade: str | None, value: float) -> float | None:
    """Scale the AI left out but the grade text makes certain: "CGPA: 8.05" -> 10, "78%" -> 100."""
    text = (grade or "").lower()
    if "%" in text or "percent" in text:
        return 100.0
    if re.search(r"\b(c\.?g\.?p\.?a|s\.?g\.?p\.?a|cpi|spi)\b", text) and value <= 10:
        return 10.0
    if re.search(r"\bgpa\b", text) and value <= 4:
        return 4.0
    return None


def _label(e: ExtractedExperience) -> str:
    return " at ".join(p for p in (e.title, e.company) if p) or "a job"


# ---------------------------------------------------------------- the validator


class _Validator:
    def __init__(self, today: date) -> None:
        self.today = today
        self.now_ym = (today.year, today.month)
        self.next_month_ym = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
        self.warnings: list[str] = []
        self.retry: list[str] = []

    # -- contact details -------------------------------------------------------

    def name(self, value: str | None) -> str | None:
        name = clean_text(value, 120)
        if name is None:
            return None
        looks_like_contact = "@" in name or "http" in name.lower() or sum(c.isdigit() for c in name) >= 5
        if len(name) < 2 or not any(c.isalpha() for c in name) or looks_like_contact:
            self.warnings.append(f'Name "{name}" does not look like a person\'s name; left empty')
            return None
        return name

    def emails(self, values: list[str]) -> list[str]:
        """Every valid email, lower-case, each once, in resume order (the first is the primary)."""
        out: list[str] = []
        for value in values:
            raw = clean_text(value)
            if raw is None:
                continue
            try:
                email = validate_email(raw, check_deliverability=False).normalized.lower()
            except EmailNotValidError:
                self.warnings.append(f'Email "{raw}" is not a valid address; left out')
                continue
            if email not in out:
                out.append(email)
        return out[:MAX_CONTACTS_PER_KIND]

    def phones(self, values: list[str]) -> list[str]:
        """Every valid number as +<country><number>, each once, in resume order (first = primary).
        An item holding several numbers ("98765 43210 / 81443 65136") is split."""
        out: list[str] = []
        for value in values:
            raw = clean_text(value)
            if raw is None:
                continue
            for part in (p.strip() for p in _PHONE_SEPARATORS.split(raw) if p.strip()):
                number = self._parse_phone(part)
                if number is None:
                    self.warnings.append(f'Phone "{part}" is not a valid number; left out')
                elif number not in out:
                    out.append(number)
        return out[:MAX_CONTACTS_PER_KIND]

    @staticmethod
    def _parse_phone(text: str) -> str | None:
        try:
            number = phonenumbers.parse(text, DEFAULT_PHONE_REGION)
        except phonenumbers.NumberParseException:
            return None
        if not phonenumbers.is_valid_number(number):
            return None
        return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)

    def url(self, value: str | None, must_contain: str | None, label: str) -> str | None:
        raw = clean_text(value)
        if raw is None:
            return None
        # Resumes often shorten profile links: "in/rahul-p" (LinkedIn), "linkedin.com/in/..." without https.
        if must_contain == "linkedin.com" and raw.lower().startswith(("in/", "/in/")):
            raw = "linkedin.com/" + raw.lstrip("/")
        candidate = raw if "://" in raw else f"https://{raw}"
        parsed = urlparse(candidate)
        host = (parsed.hostname or "").lower()
        if parsed.scheme not in ("http", "https") or "." not in host or (must_contain and must_contain not in host):
            self.warnings.append(f'{label} "{raw}" is not a valid link; left empty')
            return None
        return f"https://{host}{parsed.path}".rstrip("/")

    # -- jobs ------------------------------------------------------------------

    def experience(self, e: ExtractedExperience) -> ExtractedExperience | None:
        title, company = clean_text(e.title, 200), clean_text(e.company, 200)
        if title is None and company is None:
            self.warnings.append("A job with no title and no company was left out")
            return None
        item = e.model_copy(
            update={
                "title": title,
                "company": company,
                "location": clean_text(e.location, 200),
                "domain": clean_text(e.domain, 100),
                "description": self._description(e.description, _label(e)),
                "skills": self._skill_names(e.skills),
            }
        )
        label = _label(item)
        start = self._job_date(item.start, label, "start")
        end = self._job_date(item.end, label, "end")

        if start and start > self.next_month_ym:  # one month of slack for "joining next month"
            self.warnings.append(f"Start date {_ym(start)} of {label} is in the future; removed")
            start = None
        if end and end > self.now_ym:
            self.warnings.append(f"End date {_ym(end)} of {label} is in the future; removed")
            end = None
        if start and end and end < start:
            self.retry.append(f"The job {label} ends ({_ym(end)}) before it starts ({_ym(start)}).")
            self.warnings.append(f"Dates of {label} were out of order; both removed")
            start = end = None
        if item.is_current and end is not None:
            end = None  # a current job has no end date
        if not item.is_current and start and end is None:
            self.warnings.append(f"{label} has no end date and is not marked current")
        if start and _months(start, end or self.now_ym) > MAX_JOB_MONTHS:
            self.warnings.append(f"{label} lasts more than 50 years; please check its dates")
        if item.employment_type is None:
            item = item.model_copy(update={"employment_type": "full_time"})
        return item.model_copy(update={"start": _ym(start) if start else None, "end": _ym(end) if end else None})

    def _job_date(self, value: str | None, label: str, which: str) -> tuple[int, int] | None:
        if value is None:
            return None
        parsed = parse_year_month(value)
        if parsed is None:
            self.retry.append(f'The {which} date of {label} is "{value}", which is not YYYY-MM.')
            self.warnings.append(f'{which.capitalize()} date "{value}" of {label} could not be read; removed')
            return None
        if _YEAR_ONLY.match(value.strip()):
            self.warnings.append(f"Only the year is known for the {which} of {label}")
        if not (MIN_YEAR <= parsed[0] <= self.now_ym[0] + 1):
            self.warnings.append(f"{which.capitalize()} year {parsed[0]} of {label} is not plausible; removed")
            return None
        return parsed

    # -- projects, education, certifications, skills --------------------------------

    def project(self, p: ExtractedProject, job_count: int) -> ExtractedProject | None:
        name, description = clean_text(p.name, 200), self._description(p.description, "a project")
        if name is None and description is None:
            self.warnings.append("A project with no name and no description was left out")
            return None
        index = p.experience_index
        if index is not None and not (0 <= index < job_count):
            index = None
        return p.model_copy(
            update={
                "name": name,
                "description": description,
                "url": self.url(p.url, None, "Project link"),
                "experience_index": index,
                "skills": self._skill_names(p.skills),
            }
        )

    def education(self, ed: ExtractedEducation) -> ExtractedEducation | None:
        institution, degree = clean_text(ed.institution, 300), clean_text(ed.degree, 200)
        if institution is None and degree is None:
            self.warnings.append("An education entry with no institution and no degree was left out")
            return None
        label = " at ".join(p for p in (degree, institution) if p)
        max_year = self.today.year + FUTURE_EDUCATION_YEARS
        start_year, end_year = ed.start_year, ed.end_year
        for which, year in (("start", start_year), ("end", end_year)):
            if year is not None and not (MIN_YEAR <= year <= max_year):
                self.warnings.append(f"{which.capitalize()} year {year} of {label} is not plausible; removed")
                if which == "start":
                    start_year = None
                else:
                    end_year = None
        if start_year and end_year and end_year < start_year:
            self.retry.append(f"The education {label} ends ({end_year}) before it starts ({start_year}).")
            self.warnings.append(f"Years of {label} were out of order; both removed")
            start_year = end_year = None

        value, scale = ed.grade_value, ed.grade_scale
        if value is not None and scale is None:
            scale = _scale_from_grade_text(ed.grade, value)
        if value is not None or scale is not None:
            if value is None or scale is None or scale not in GRADE_SCALES or not (0 <= value <= scale):
                self.warnings.append(f'Grade of {label} could not be understood ("{ed.grade}"); kept only as text')
                value = scale = None
        return ed.model_copy(
            update={
                "institution": institution,
                "degree": degree,
                "field_of_study": clean_text(ed.field_of_study, 200),
                "start_year": start_year,
                "end_year": end_year,
                "grade": clean_text(ed.grade, 50),
                "grade_value": value,
                "grade_scale": scale,
            }
        )

    def certification(self, c: ExtractedCertification) -> ExtractedCertification | None:
        name = clean_text(c.name, 300)
        if name is None:
            return None
        max_year = self.today.year + 10
        issued = c.issued_year if c.issued_year is None or MIN_YEAR <= c.issued_year <= self.today.year else None
        expires = c.expires_year if c.expires_year is None or MIN_YEAR <= c.expires_year <= max_year else None
        if issued and expires and expires < issued:
            self.warnings.append(f"Certification {name} expires before it was issued; expiry removed")
            expires = None
        return c.model_copy(
            update={"name": name, "issuer": clean_text(c.issuer, 200), "issued_year": issued, "expires_year": expires}
        )

    def skills(self, skills: list[ExtractedSkill]) -> list[ExtractedSkill]:
        seen: set[str] = set()
        out: list[ExtractedSkill] = []
        for s in skills:
            name = clean_text(s.name)
            if name is None or len(name) > 60 or name.lower() in seen:
                continue
            seen.add(name.lower())
            years = s.years_stated
            if years is not None and not (0 <= years <= MAX_SKILL_YEARS):
                self.warnings.append(f"{years} years of {name} is not plausible; removed")
                years = None
            out.append(ExtractedSkill(name=name, years_stated=years))
        return out

    def _skill_names(self, names: list[str]) -> list[str]:
        seen: set[str] = set()
        out = []
        for raw in names:
            name = clean_text(raw)
            if name and len(name) <= 60 and name.lower() not in seen:
                seen.add(name.lower())
                out.append(name)
        return out[:MAX_SKILLS_PER_ITEM]

    def _description(self, value: str | None, label: str) -> str | None:
        text = clean_multiline(value)
        if text and len(text) > MAX_DESCRIPTION_CHARS:
            self.warnings.append(f"Description of {label} was longer than {MAX_DESCRIPTION_CHARS} characters; cut")
            text = text[:MAX_DESCRIPTION_CHARS].rstrip()
        return text

    def _limit(self, items: list, kind: str) -> list:
        limit = LIST_LIMITS[kind]
        if len(items) > limit:
            self.warnings.append(f"Only the first {limit} {kind} were kept (resume has {len(items)})")
            return items[:limit]
        return items


def validate_resume(extracted: ExtractedResume, today: date | None = None) -> ValidationResult:
    v = _Validator(today or date.today())

    experiences = [x for x in (v.experience(e) for e in v._limit(extracted.experiences, "experiences")) if x]
    projects = [x for x in (v.project(p, len(experiences)) for p in v._limit(extracted.projects, "projects")) if x]
    education = [x for x in (v.education(e) for e in v._limit(extracted.education, "education")) if x]
    certifications = [
        x for x in (v.certification(c) for c in v._limit(extracted.certifications, "certifications")) if x
    ]
    skills = v.skills(v._limit(extracted.skills, "skills"))

    if sum(1 for e in experiences if e.is_current) > 2:
        v.warnings.append("More than two jobs are marked as current")

    cleaned = ExtractedResume(
        full_name=v.name(extracted.full_name),
        emails=v.emails(extracted.emails),
        phones=v.phones(extracted.phones),
        linkedin_url=v.url(extracted.linkedin_url, "linkedin.com", "LinkedIn link"),
        github_url=v.url(extracted.github_url, "github.com", "GitHub link"),
        portfolio_url=v.url(extracted.portfolio_url, None, "Portfolio link"),
        location=clean_text(extracted.location, 200),
        summary=clean_multiline(extracted.summary),
        experiences=experiences,
        projects=projects,
        education=education,
        certifications=certifications,
        skills=skills,
    )

    reject = None
    if cleaned.full_name is None and not (experiences or education or skills):
        reject = "nothing_extracted"
    return ValidationResult(resume=cleaned, warnings=v.warnings, retry_reasons=v.retry, reject_reason=reject)
