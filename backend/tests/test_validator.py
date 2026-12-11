"""The validation rules on the AI's answer. No AI is called: each test builds an answer by hand."""

from datetime import date

from app.ingestion.parser import (
    ExtractedCertification,
    ExtractedEducation,
    ExtractedExperience,
    ExtractedProject,
    ExtractedResume,
    ExtractedSkill,
)
from app.ingestion.validator import validate_resume
from app.ingestion.parser import strict_json_schema

TODAY = date(2026, 12, 9)


def job(**kw) -> ExtractedExperience:
    base = dict(title="Software Engineer", company="Nimbus", location=None, employment_type="full_time",
                start="2021-04", end="2023-06", is_current=False, domain=None, description=None, skills=[])
    return ExtractedExperience(**{**base, **kw})


def edu(**kw) -> ExtractedEducation:
    base = dict(institution="COEP", degree="B.Tech", degree_level="bachelors", field_of_study=None,
                start_year=2015, end_year=2019, grade=None, grade_value=None, grade_scale=None)
    return ExtractedEducation(**{**base, **kw})


def resume(**kw) -> ExtractedResume:
    base = dict(full_name="Rahul Pillai", emails=[], phones=[], linkedin_url=None, github_url=None,
                portfolio_url=None, location=None, summary=None, experiences=[], projects=[], education=[],
                certifications=[], skills=[])
    return ExtractedResume(**{**base, **kw})


def check(r: ExtractedResume):
    return validate_resume(r, today=TODAY)


# ---------------------------------------------------------------- schema


def test_schema_is_strict_everywhere():
    schema = strict_json_schema(ExtractedResume)

    def objects(node):
        if isinstance(node, dict):
            if "properties" in node:
                yield node
            for v in node.values():
                yield from objects(v)
        elif isinstance(node, list):
            for v in node:
                yield from objects(v)

    for obj in objects(schema):
        assert obj["additionalProperties"] is False
        assert set(obj["required"]) == set(obj["properties"])
    assert "default" not in str(schema)


def test_schema_sends_every_field_even_ones_named_like_keywords():
    """Regression: a field called `title` was once stripped as if it were the JSON-schema keyword."""
    schema = strict_json_schema(ExtractedResume)
    assert set(schema["properties"]) == set(ExtractedResume.model_fields)
    for model in (ExtractedExperience, ExtractedProject, ExtractedEducation, ExtractedCertification, ExtractedSkill):
        assert set(schema["$defs"][model.__name__]["properties"]) == set(model.model_fields), model.__name__
    assert "title" in schema["$defs"]["ExtractedExperience"]["properties"]


# ---------------------------------------------------------------- dates


def test_end_before_start_asks_for_retry_and_falls_back_to_no_dates():
    r = check(resume(experiences=[job(start="2026-06", end="2025-12")]))
    assert r.needs_retry and "ends (2025-12) before it starts (2026-06)" in r.retry_reasons[0]
    assert (r.resume.experiences[0].start, r.resume.experiences[0].end) == (None, None)
    assert any("out of order" in w for w in r.warnings)


def test_current_job_never_has_an_end_date():
    r = check(resume(experiences=[job(start="2022-03", end="2024-01", is_current=True)]))
    assert r.resume.experiences[0].end is None and r.resume.experiences[0].start == "2022-03"


def test_future_dates_are_removed():
    r = check(resume(experiences=[job(start="2027-08", end=None, is_current=True), job(start="2020-01", end="2028-01")]))
    assert r.resume.experiences[0].start is None
    assert r.resume.experiences[1].end is None
    assert any("future" in w for w in r.warnings)


def test_next_month_start_is_allowed():
    r = check(resume(experiences=[job(start="2027-01", end=None, is_current=True)]))
    assert r.resume.experiences[0].start == "2027-01"


def test_year_only_dates_become_january_with_a_warning():
    r = check(resume(experiences=[job(start="2019", end="2021")]))
    assert (r.resume.experiences[0].start, r.resume.experiences[0].end) == ("2019-01", "2021-01")
    assert any("Only the year" in w for w in r.warnings)


def test_unreadable_date_asks_for_retry():
    r = check(resume(experiences=[job(start="June 21")]))
    assert r.needs_retry and r.resume.experiences[0].start is None


def test_implausible_years_and_bad_month():
    r = check(resume(experiences=[job(start="1890-01"), job(start="2020-13")]))
    assert r.resume.experiences[0].start is None and r.resume.experiences[1].start is None


def test_education_years_out_of_order_and_expected_graduation():
    r = check(resume(education=[edu(start_year=2024, end_year=2020), edu(start_year=2025, end_year=2029)]))
    assert r.needs_retry
    assert (r.resume.education[0].start_year, r.resume.education[0].end_year) == (None, None)
    assert r.resume.education[1].end_year == 2029  # expected graduation is fine


def test_certification_expiring_before_issue():
    c = ExtractedCertification(name="AWS Developer", issuer="AWS", issued_year=2025, expires_year=2023)
    r = check(resume(certifications=[c]))
    assert r.resume.certifications[0].expires_year is None


# ---------------------------------------------------------------- numbers


def test_no_negative_or_out_of_range_numbers():
    r = check(
        resume(
            skills=[ExtractedSkill(name="Java", years_stated=-3), ExtractedSkill(name="SQL", years_stated=80)],
            education=[edu(grade="11/10", grade_value=11, grade_scale=10), edu(grade="78%", grade_value=78, grade_scale=100)],
        )
    )
    assert [s.years_stated for s in r.resume.skills] == [None, None]
    assert (r.resume.education[0].grade_value, r.resume.education[0].grade_scale) == (None, None)
    assert r.resume.education[0].grade == "11/10"  # kept as text
    assert (r.resume.education[1].grade_value, r.resume.education[1].grade_scale) == (78, 100)


def test_odd_grade_scale_is_dropped():
    r = check(resume(education=[edu(grade_value=7.5, grade_scale=7)]))
    assert r.resume.education[0].grade_value is None


# ---------------------------------------------------------------- contact details


def test_grade_scale_is_taken_from_the_grade_text_when_missing():
    r = check(resume(education=[
        edu(grade="CGPA: 8.05", grade_value=8.05, grade_scale=None),
        edu(grade="78.4%", grade_value=78.4, grade_scale=None),
        edu(grade="GPA: 3.38", grade_value=3.38, grade_scale=None),
        edu(grade="8.05", grade_value=8.05, grade_scale=None),  # no hint: unknown scale
    ]))
    assert [(e.grade_value, e.grade_scale) for e in r.resume.education] == [
        (8.05, 10.0), (78.4, 100.0), (3.38, 4.0), (None, None)
    ]


# ---------------------------------------------------------------- contact details


def test_emails_phones_and_links_are_normalised():
    r = check(
        resume(
            emails=[" Rahul.Pillai@Example.COM "],
            phones=["+91 98765 43210"],
            linkedin_url="linkedin.com/in/rahul-pillai/",
            github_url="https://gitlab.com/rahul",
        )
    )
    assert r.resume.emails == ["rahul.pillai@example.com"]
    assert r.resume.phones == ["+919876543210"]
    assert r.resume.linkedin_url == "https://linkedin.com/in/rahul-pillai"
    assert r.resume.github_url is None  # not a GitHub link


def test_every_valid_contact_is_kept_in_order_and_invalid_ones_left_out():
    r = check(resume(emails=["rahul@example.com", "rahul at gmail", "rahul.p@work.com"],
                     phones=["+91 98765 43210", "12345", "+966 50 932 8568"]))
    assert r.resume.emails == ["rahul@example.com", "rahul.p@work.com"]
    assert r.resume.phones == ["+919876543210", "+966509328568"]
    assert len(r.warnings) == 2  # one bad email, one bad phone


def test_two_numbers_in_one_item_are_split():
    """The real pilot case: "+201153226663 / +966509328568" written as one value."""
    r = check(resume(phones=["+201153226663 / +966509328568"]))
    assert r.resume.phones == ["+201153226663", "+966509328568"]
    assert r.warnings == []


def test_same_contact_twice_is_kept_once():
    r = check(resume(emails=["a@b.com", "A@B.com"], phones=["98765 43210", "+91 98765 43210"]))
    assert r.resume.emails == ["a@b.com"] and r.resume.phones == ["+919876543210"]


def test_short_linkedin_path_is_completed():
    assert check(resume(linkedin_url="in/akshay744")).resume.linkedin_url == "https://linkedin.com/in/akshay744"


def test_indian_number_without_country_code():
    assert check(resume(phones=["98765 43210"])).resume.phones == ["+919876543210"]


def test_name_that_is_really_contact_info_is_cleared():
    assert check(resume(full_name="rahul@example.com", skills=[ExtractedSkill(name="Java", years_stated=None)])).resume.full_name is None


# ---------------------------------------------------------------- text, lists, items


def test_placeholders_and_spaces_are_cleaned():
    r = check(resume(full_name="  Rahul   Pillai ", location="N/A", summary="  -  "))
    assert r.resume.full_name == "Rahul Pillai" and r.resume.location is None and r.resume.summary is None


def test_job_without_title_and_company_is_dropped():
    r = check(resume(experiences=[job(title=None, company=None), job()]))
    assert len(r.resume.experiences) == 1
    assert any("no title and no company" in w for w in r.warnings)


def test_skills_are_deduplicated_ignoring_case():
    skills = [ExtractedSkill(name=n, years_stated=None) for n in ("React", "react", "REACT", "Node.js", " ")]
    assert [s.name for s in check(resume(skills=skills)).resume.skills] == ["React", "Node.js"]


def test_project_link_to_a_missing_job_is_removed():
    p = ExtractedProject(name="Refund engine", description=None, url=None, experience_index=5, skills=[])
    r = check(resume(experiences=[job()], projects=[p]))
    assert r.resume.projects[0].experience_index is None


def test_long_description_is_cut():
    r = check(resume(experiences=[job(description="x" * 6000)]))
    assert len(r.resume.experiences[0].description) == 5000


def test_more_than_two_current_jobs_is_flagged():
    r = check(resume(experiences=[job(start="2022-01", end=None, is_current=True) for _ in range(3)]))
    assert any("More than two jobs" in w for w in r.warnings)


def test_missing_employment_type_defaults_to_full_time():
    assert check(resume(experiences=[job(employment_type=None)])).resume.experiences[0].employment_type == "full_time"


def test_empty_resume_is_rejected():
    r = check(resume(full_name=None))
    assert r.reject_reason == "nothing_extracted"


def test_clean_resume_has_no_warnings():
    r = check(resume(emails=["rahul@example.com"], experiences=[job()], education=[edu()]))
    assert r.warnings == [] and not r.needs_retry and r.reject_reason is None
