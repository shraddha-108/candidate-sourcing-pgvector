"""Normalisation rules used when saving a candidate (pure functions, no database)."""

from datetime import date

from app.ingestion.normalizer import (
    ReferenceLookups,
    job_interval,
    merged_months,
    normalise_degree,
    resolve_institution,
    resolve_location,
    skill_slug,
    ym_to_date,
)

TODAY = date(2026, 12, 10)
LOOKUPS = ReferenceLookups(
    skill_by_alias={},
    location_by_alias={
        "pune": [(1, "city")], "maharashtra": [(2, "state")], "india": [(3, "country")],
        "riyadh": [(4, "city")], "egypt": [(5, "country")],
    },
    institution_by_alias={"coep": 10, "college of engineering pune": 10, "iit bombay": 11},
)


def months(start, end, current=False):
    return job_interval(ym_to_date(start), ym_to_date(end), current, TODAY)


def test_job_months_are_inclusive():
    assert months("2020-01", "2020-12") == (2020 * 12, 2020 * 12 + 11)
    assert merged_months([months("2020-01", "2020-12")]) == 12


def test_current_job_runs_to_this_month_and_unknown_end_is_skipped():
    assert merged_months([months("2026-01", None, current=True)]) == 12
    assert months("2020-01", None, current=False) is None
    assert months(None, "2020-01") is None


def test_overlapping_jobs_are_counted_once():
    jobs = [months("2019-01", "2020-12"), months("2020-06", "2021-06"), months("2023-01", "2023-12")]
    assert merged_months(jobs) == 30 + 12  # Jan 2019-Jun 2021 = 30 months, plus 2023


def test_back_to_back_jobs_join_without_double_counting():
    assert merged_months([months("2020-01", "2020-06"), months("2020-07", "2020-12")]) == 12


def test_location_prefers_city_and_reads_parts():
    assert resolve_location("Pune, Maharashtra, India", LOOKUPS) == 1
    assert resolve_location("Egypt / Riyadh KSA", LOOKUPS) == 4  # city beats country
    assert resolve_location("Maharashtra", LOOKUPS) == 2
    assert resolve_location("Atlantis", LOOKUPS) is None


def test_institution_spellings():
    assert resolve_institution("COEP", LOOKUPS) == 10
    assert resolve_institution("College of Engineering, Pune", LOOKUPS) == 10
    assert resolve_institution("Unknown College", LOOKUPS) is None


def test_skill_slug_for_new_skills():
    assert skill_slug("C++") == "cplusplus"
    assert skill_slug("C#") == "csharp"
    assert skill_slug("Node.js") == "nodejs"
    assert skill_slug(".NET Core") == "dotnetcore"
    assert skill_slug("Temporal.io") == "temporalio"


def test_degree_normalisation():
    assert normalise_degree("B.Tech") == "btech"
    assert normalise_degree("Bachelor of Engineering, Computer Engineering") == "be"
    assert normalise_degree("MBA") == "mba"
    assert normalise_degree(None) is None
