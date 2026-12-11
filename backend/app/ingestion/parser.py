"""AI step of ingestion: resume text -> structured data, with OpenAI.

Contents:
  * ExtractedResume and its parts: the exact JSON shape the AI must return (Pydantic)
  * the prompt (instructions for the AI) and EXTRACTION_VERSION
  * strict_json_schema(): Pydantic -> OpenAI strict JSON schema (Structured Outputs)
  * build_request_body() / extract_resume(): the OpenAI call. The same request body is
    used for real-time calls and, later, the Batch API.
The values the AI returns are checked by validator.py.
"""

import json
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from typing import TYPE_CHECKING, Any, Literal

from openai import OpenAI
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import get_settings

if TYPE_CHECKING:  # validator.py imports the schema from this file
    from app.ingestion.validator import ValidationResult


# ---------------------------------------------------------------------- resume extraction schema

EmploymentType = Literal["full_time", "part_time", "contract", "internship", "freelance"]
DegreeLevel = Literal["class_10", "class_12", "diploma", "bachelors", "masters", "phd", "other"]

DATE_HINT = 'Month and year as "YYYY-MM" (e.g. "2021-04"). Only a year written: "YYYY". Not written: null.'


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExtractedExperience(_Strict):
    title: str | None = Field(description="Job title exactly as written")
    company: str | None = Field(description="Employer name exactly as written")
    location: str | None = Field(description="City / place of this job as written, else null")
    employment_type: EmploymentType | None = Field(
        description="internship for internships/trainee roles; contract/freelance only if stated; "
        "otherwise full_time. null if it is not a job."
    )
    start: str | None = Field(description=DATE_HINT)
    end: str | None = Field(description=DATE_HINT + ' Use null when the job is current ("Present", "till date").')
    is_current: bool = Field(description='true only if the resume says this job is ongoing ("Present", "Current")')
    domain: str | None = Field(description="Industry if the resume states it (e.g. fintech, healthcare), else null")
    description: str | None = Field(description="The job's responsibilities and achievements, copied as written")
    skills: list[str] = Field(description="Technologies/tools named in THIS job's text, as written")


class ExtractedProject(_Strict):
    name: str | None = Field(description="Project name as written")
    description: str | None = Field(description="What was built and how, copied as written")
    url: str | None = Field(description="Project link if written, else null")
    experience_index: int | None = Field(
        description="0-based position in `experiences` of the job this project was part of, else null"
    )
    skills: list[str] = Field(description="Technologies named in THIS project's text, as written")


class ExtractedEducation(_Strict):
    institution: str | None = Field(description="College / school / university as written")
    degree: str | None = Field(description="Degree as written, e.g. B.Tech, MBA, HSC")
    degree_level: DegreeLevel | None = Field(
        description="class_10 (SSC/10th), class_12 (HSC/12th), diploma, bachelors, masters, phd, or other"
    )
    field_of_study: str | None = Field(description="Branch / major, e.g. Computer Engineering")
    start_year: int | None = Field(description="Year it started, if written")
    end_year: int | None = Field(description="Year it ended or is expected to end, if written")
    grade: str | None = Field(description='Grade exactly as written, e.g. "8.6 CGPA", "78%"')
    grade_value: float | None = Field(description="The number in the grade, e.g. 8.6 or 78")
    grade_scale: float | None = Field(description="Out of what: 10 for CGPA/10, 4 for GPA/4, 100 for percent")


class ExtractedCertification(_Strict):
    name: str = Field(description="Certification name as written")
    issuer: str | None = Field(description="Issuing body, e.g. Amazon Web Services, Microsoft")
    issued_year: int | None
    expires_year: int | None


class ExtractedSkill(_Strict):
    name: str = Field(description="One skill as written, e.g. React.js, C++, Power BI")
    years_stated: float | None = Field(
        description='Years of experience ONLY if the resume states it for this skill ("Java - 5 yrs"), else null'
    )


class ExtractedResume(_Strict):
    full_name: str | None
    emails: list[str] = Field(description="Every email address written, each once, in the order written")
    phones: list[str] = Field(
        description="Every phone number written, one number per item (split '98765 43210 / 81443 65136' "
        "into two), with country code if given, in the order written"
    )
    linkedin_url: str | None
    github_url: str | None
    portfolio_url: str | None = Field(description="Personal website or portfolio, not LinkedIn/GitHub")
    location: str | None = Field(description="Where the candidate lives now, as written")
    summary: str | None = Field(description="The candidate's own summary/objective section, copied as written")
    experiences: list[ExtractedExperience] = Field(description="Every job, most recent first")
    projects: list[ExtractedProject]
    education: list[ExtractedEducation]
    certifications: list[ExtractedCertification]
    skills: list[ExtractedSkill] = Field(description="Every skill listed anywhere in the resume, each once")


# ---------------------------------------------------------------------- resume extraction prompt

EXTRACTION_VERSION = 2  # 2: emails and phones are lists

SYSTEM_PROMPT = """\
You read one resume and fill in the given JSON schema. The resume text was extracted
from a PDF or Word file, so line breaks, columns and table cells may be out of place.

Rules:
1. Copy facts from the resume only. Never guess, infer or invent. If something is not
   written, use null (or an empty list).
2. Copy names, titles, company names, institutions and descriptions as written.
   Do not translate, summarise or correct them.
3. Dates: "YYYY-MM" (e.g. "Jun 2021" -> "2021-06"). If only a year is written, give "YYYY".
   "Present", "Current", "Till date", "Now" -> end = null and is_current = true.
   Never put a day in a date. Never calculate dates from durations.
4. List jobs most recent first. Internships and trainee roles are jobs with
   employment_type "internship". Freelance or contract work only if the resume says so.
5. Skills: in each job and project, list the technologies and tools named in that
   job's or project's own text. In the top-level skills list, put every skill that appears
   anywhere in the resume once. Keep the spelling used in the resume (React.js, C++, .NET).
   years_stated only when the resume writes a number of years for that skill.
6. Education: degree_level class_10 for SSC/10th, class_12 for HSC/12th/PUC.
   grade_value and grade_scale only when the grade is a number with a clear scale
   (CGPA out of 10 -> scale 10, percentage -> scale 100, GPA out of 4 -> scale 4).
7. Do not extract age, date of birth, gender, marital status, religion, caste, photo,
   or family details, even if the resume contains them.
8. summary is the candidate's own summary or objective section, copied as written,
   or null if there is none. Do not write one.
9. emails and phones: list every one written, one per item, in the order written
   (the first one is treated as the main contact).
10. A final "Links in the document:" section lists the addresses behind clickable words
   (e.g. "LinkedIn", "GitHub", "Portfolio", a project name). Use them for linkedin_url,
   github_url, portfolio_url and project urls, matching each link to what it belongs to.
"""

RETRY_INSTRUCTION = """\
Your previous answer had these problems:
{problems}
Read the resume again and answer with the full JSON, correcting only these problems.
Remember: copy what is written; use null if a value is not in the resume."""


# ---------------------------------------------------------------------- openai strict schema

# Keywords strict mode does not accept; Pydantic may add them.
_UNSUPPORTED_KEYS = {"default", "title", "examples"}


def strict_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema()
    return _make_strict(schema)


def _make_strict(node: Any) -> Any:
    if isinstance(node, list):
        return [_make_strict(item) for item in node]
    if not isinstance(node, dict):
        return node

    # Remove unsupported *keywords* from this schema node. The keys inside "properties"
    # and "$defs" are field / model names, not keywords: a field called "title" must stay.
    cleaned: dict[str, Any] = {}
    for key, value in node.items():
        if key in ("properties", "$defs"):
            cleaned[key] = {name: _make_strict(sub) for name, sub in value.items()}
        elif key not in _UNSUPPORTED_KEYS:
            cleaned[key] = _make_strict(value)
    node = cleaned

    if node.get("type") == "object" or "properties" in node:
        node["additionalProperties"] = False
        node["required"] = list(node.get("properties", {}))

    # A $ref must stand alone in strict mode; keep only the reference.
    if "$ref" in node and len(node) > 1:
        node = {"$ref": node["$ref"]}
    return node


# ---------------------------------------------------------------------- openai resume extractor

SCHEMA_NAME = "resume_extraction"
MAX_RESUME_CHARS = 60_000  # about 15k tokens; longer texts are cut (real resumes are far shorter)
MAX_OUTPUT_TOKENS = 16_000


class ExtractionError(Exception):
    """The AI did not return a usable answer. `code` is an error code from models/resume_file.ERROR_MESSAGES."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code


@dataclass
class ResumeExtraction:
    validation: "ValidationResult"
    model: str
    version: int = EXTRACTION_VERSION
    attempts: int = 1
    input_tokens: int = 0
    output_tokens: int = 0
    first_attempt_problems: list[str] = field(default_factory=list)

    @property
    def resume(self) -> ExtractedResume:
        return self.validation.resume

    @property
    def warnings(self) -> list[str]:
        return self.validation.warnings


@lru_cache
def _response_format() -> dict[str, Any]:
    return {
        "type": "json_schema",
        "json_schema": {"name": SCHEMA_NAME, "strict": True, "schema": strict_json_schema(ExtractedResume)},
    }


def build_request_body(resume_text: str, retry_problems: list[str] | None = None,
                       previous_answer: str | None = None) -> dict[str, Any]:
    """The /v1/chat/completions request for one resume (also used as a Batch API line body)."""
    settings = get_settings()
    messages: list[dict[str, str]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Resume text:\n\n{resume_text[:MAX_RESUME_CHARS]}"},
    ]
    if retry_problems and previous_answer:
        messages.append({"role": "assistant", "content": previous_answer})
        messages.append(
            {"role": "user", "content": RETRY_INSTRUCTION.format(problems="\n".join(f"- {p}" for p in retry_problems))}
        )
    body: dict[str, Any] = {
        "model": settings.require_openai_model(),
        "messages": messages,
        "response_format": _response_format(),
        "max_completion_tokens": MAX_OUTPUT_TOKENS,
    }
    if settings.openai_reasoning_effort:
        body["reasoning_effort"] = settings.openai_reasoning_effort
    return body


def parse_completion(completion: Any) -> tuple[ExtractedResume, str]:
    """Turn one chat completion (real-time or from a batch result) into an ExtractedResume."""
    choice = completion.choices[0]
    message = choice.message
    if getattr(message, "refusal", None):
        raise ExtractionError("validation_failed", f"The model refused: {message.refusal}")
    if choice.finish_reason == "length":
        raise ExtractionError("validation_failed", "The answer was cut off (output token limit reached)")
    content = message.content or ""
    try:
        return ExtractedResume.model_validate_json(content), content
    except ValidationError as e:
        raise ExtractionError("validation_failed", f"The answer did not match the schema: {e.errors()[:3]}") from e


@lru_cache
def _client() -> OpenAI:
    settings = get_settings()
    return OpenAI(
        api_key=settings.require_openai_key(),
        timeout=settings.openai_timeout_seconds,
        max_retries=settings.openai_network_retries,  # automatic re-send after a network error / rate limit
    )


def extract_resume(resume_text: str, today: date | None = None, allow_retry: bool = True) -> ResumeExtraction:
    """Real-time extraction of one resume, with at most one corrective retry.
    allow_retry=False makes it exactly one AI call (the fallbacks of validation still apply)."""
    from app.ingestion.validator import validate_resume  # here, not at the top: avoids a circular import

    if not resume_text.strip():
        raise ExtractionError("nothing_extracted", "The resume has no text")

    client = _client()
    model = get_settings().require_openai_model()

    completion = client.chat.completions.create(**build_request_body(resume_text))
    extracted, raw = parse_completion(completion)
    result = ResumeExtraction(validation=validate_resume(extracted, today), model=model)
    _add_usage(result, completion)

    if result.validation.needs_retry and allow_retry:
        result.first_attempt_problems = list(result.validation.retry_reasons)
        retry_body = build_request_body(resume_text, result.first_attempt_problems, raw)
        completion = client.chat.completions.create(**retry_body)
        extracted, _ = parse_completion(completion)
        result.validation = validate_resume(extracted, today)
        result.attempts = 2
        _add_usage(result, completion)

    elif result.validation.needs_retry:
        result.first_attempt_problems = list(result.validation.retry_reasons)  # kept for review, not re-asked

    if result.validation.reject_reason:
        raise ExtractionError(result.validation.reject_reason, "No candidate details were found")
    return result


def _add_usage(result: ResumeExtraction, completion: Any) -> None:
    usage = getattr(completion, "usage", None)
    if usage is not None:
        result.input_tokens += getattr(usage, "prompt_tokens", 0) or 0
        result.output_tokens += getattr(usage, "completion_tokens", 0) or 0


def extraction_to_json(extraction: ResumeExtraction) -> dict[str, Any]:
    """What is stored in resume_files.extraction (and written by the pilot script)."""
    return json.loads(extraction.resume.model_dump_json())
