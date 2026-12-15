"""
Representativeness rationale
─────────────────────────────
Test profiles are drawn from three tiers:

  TIER 1 – Clear profiles (1 per profession, 7 total)
    Skill lists constructed so that the TF-IDF matcher picks the expected
    profession unambiguously.  A correct system must
    place the expected profession at top-1.

  TIER 2 – Borderline profiles (derived from confusion matrix, Section 4.4)
    The confusion matrix shows four dominant misclassification pairs:
      DE ↔ CE  (DevOps/cloud overlap)
      DE ↔ SE  (backend/pipeline overlap)
      DS ↔ MLE (ML-research vs ML-engineering)
      DS ↔ DA  (analytical skills shared)
    For each pair, one profile is designed so the expected profession
    sits at top-1 OR top-2.  These cases specifically test whether
    the weight combination can resolve genuinely ambiguous inputs.

  TIER 3 – Edge profiles (2 total)
    A broad generalist and a specialist with very few hard skills.
    These probe robustness: the system must not collapse to a single
    profession for all weak profiles.

The full set covers all 7 professions at Tier 1, the 4 highest-confusion
pairs at Tier 2, and 2 robustness checks — 13 labeled cases in total.
The expected_top2 flag marks cases where top-2 membership is
acceptable, matching the accept criterion in test_top_profession_matches_expected.
"""

import os
import secrets
import httpx
import pytest

BASE_URL = os.getenv("CAREERFLOW_TEST_API_URL", "http://localhost:8000")
GUEST_HEADERS = {"X-Guest-Token": secrets.token_hex(32)}

# ─────────────────────────────────────────────
# TIER 1 — Clear profiles (one per profession)
# ─────────────────────────────────────────────
CLEAR_PROFILES = [
    (
        {
            "skills": ["python", "pandas", "scikit-learn", "machine learning",
                        "deep learning", "pytorch", "tensorflow", "mlops"],
        },
        "Machine Learning Engineer",
        False,
    ),
    (
        {
            "skills": ["sql", "excel", "power bi", "tableau", "statistics",
                        "data visualization", "google analytics"],
        },
        "Data Analyst",
        False,
    ),
    (
        {
            "skills": ["python", "spark", "airflow", "kafka", "postgresql",
                        "etl", "data warehouse", "dbt", "hadoop"],
        },
        "Data Engineer",
        False,
    ),
    (
        {
            "skills": ["requirements gathering", "bpmn", "jira", "confluence",
                        "sql", "excel", "uml", "stakeholder management"],
        },
        "Business Analyst",
        False,
    ),
    (
        {
            "skills": ["aws", "terraform", "docker", "kubernetes", "ci/cd",
                        "linux", "networking", "ansible"],
        },
        "Cloud Engineer",
        False,
    ),
    (
        {
            "skills": ["python", "statistics", "r", "hypothesis testing",
                        "feature engineering", "xgboost", "research", "bayesian"],
        },
        "Data Scientist",
        False,
    ),
    (
        {
            "skills": ["java", "spring boot", "react", "rest api", "git",
                        "design patterns", "unit testing", "agile"],
        },
        "Software Engineer",
        False,
    ),
]

# ─────────────────────────────────────────────────────────────────
# TIER 2 — Borderline profiles (confusion-matrix-derived pairs)
#   expected_top2=True means top-1 OR top-2 is acceptable
# ─────────────────────────────────────────────────────────────────
BORDERLINE_PROFILES = [
    # DE ↔ CE: pipeline-heavy but strong cloud
    (
        {
            "skills": ["python", "spark", "airflow", "aws", "s3", "glue",
                        "postgresql", "etl", "terraform"],
        },
        "Data Engineer",
        True,
    ),
    # DE ↔ SE: backend dev who writes data pipelines
    (
        {
            "skills": ["python", "java", "postgresql", "rest api",
                        "kafka", "rabbitmq", "docker", "git"],
        },
        "Data Engineer",
        True,
    ),
    # DS ↔ MLE: strong ML but also writes production code
    (
        {
            "skills": ["python", "pytorch", "scikit-learn", "mlflow",
                        "docker", "fastapi", "feature engineering", "statistics"],
        },
        "Machine Learning Engineer",
        True,
    ),
    # DS ↔ DA: good analyst who does some ML
    (
        {
            "skills": ["python", "pandas", "sql", "tableau",
                        "scikit-learn", "statistics", "ab testing"],
        },
        "Data Scientist",
        True,
    ),
    # BA ↔ DA: business-heavy analyst, low coding
    (
        {
            "skills": ["excel", "sql", "power bi", "stakeholder management",
                        "process mapping", "jira", "reporting"],
        },
        "Business Analyst",
        True,
    ),
]

# ─────────────────────────────────────────────
# TIER 3 — Edge / robustness profiles
# ─────────────────────────────────────────────
EDGE_PROFILES = [
    # Broad generalist: system should still pick SOMETHING reasonable
    (
        {
            "skills": ["python", "sql", "excel"],
        },
        "Data Analyst",
        True,
    ),
    # AI specialist with very few listed skills
    (
        {
            "skills": ["pytorch", "transformers", "nlp", "paper implementation",
                        "research", "latex", "python"],
        },
        "Data Scientist",
        True,
    ),
]

ALL_LABELED_PROFILES = CLEAR_PROFILES + BORDERLINE_PROFILES + EDGE_PROFILES


# ─────────────────────────────────────────────
# Tests
# ─────────────────────────────────────────────

@pytest.mark.parametrize("profile, expected, top2_ok", ALL_LABELED_PROFILES)
def test_top_profession_matches_expected(profile, expected, top2_ok):
    r = httpx.post(f"{BASE_URL}/recommend", json=profile, headers=GUEST_HEADERS, timeout=30)
    assert r.status_code == 200, f"API error: {r.text}"

    data   = r.json()
    top    = data["top_profession"]
    alt    = data.get("alternative_profession", "")
    scores = data.get("final_scores", {})

    if top2_ok:
        assert expected in (top, alt), (
            f"\nProfile skills : {profile['skills']}"
            f"\nExpected       : {expected}  (top-2 accepted)"
            f"\nReceived top-1 : {top}"
            f"\nReceived top-2 : {alt}"
            f"\nFinal scores   : {scores}"
        )
    else:
        assert top == expected, (
            f"\nProfile skills : {profile['skills']}"
            f"\nExpected top-1 : {expected}"
            f"\nReceived top-1 : {top}"
            f"\nReceived top-2 : {alt}"
            f"\nFinal scores   : {scores}"
        )


def test_response_has_all_required_fields():
    """Smoke test: verify response schema on a minimal profile."""
    profile = CLEAR_PROFILES[0][0]
    r = httpx.post(f"{BASE_URL}/recommend", json=profile, headers=GUEST_HEADERS, timeout=30)
    assert r.status_code == 200
    data = r.json()
    for field in ["top_profession", "alternative_profession",
                  "final_scores", "skill_scores",
                  "demand_scores",
                  "roadmap_with_courses", "full_roadmap"]:
        assert field in data, f"Missing field: {field}"


def test_all_professions_appear_in_scores():
    """All 7 supported professions must appear in final_scores."""
    expected_profs = {
        "Business Analyst", "Cloud Engineer", "Data Analyst",
        "Data Engineer", "Data Scientist",
        "Machine Learning Engineer", "Software Engineer",
    }
    profile = CLEAR_PROFILES[0][0]
    r = httpx.post(f"{BASE_URL}/recommend", json=profile, headers=GUEST_HEADERS, timeout=30)
    data = r.json()
    returned = set(data["final_scores"].keys())
    assert expected_profs == returned, f"Score keys mismatch: {returned ^ expected_profs}"


def test_scores_sum_sanity():
    """Final scores must all be in [0, 1] (post min-max normalization)."""
    profile = CLEAR_PROFILES[2][0]
    r = httpx.post(f"{BASE_URL}/recommend", json=profile, headers=GUEST_HEADERS, timeout=30)
    data = r.json()
    for prof, score in data["final_scores"].items():
        assert 0.0 <= score <= 1.0, f"{prof} score {score} outside [0,1]"


def test_roadmap_lists_missing_skills():
    """Roadmap should contain at least one missing skill for a non-expert profile."""
    profile = {
        "skills": ["python"],
    }
    r = httpx.post(f"{BASE_URL}/recommend", json=profile, headers=GUEST_HEADERS, timeout=30)
    data = r.json()
    roadmap = data.get("roadmap_with_courses", {})
    total_missing = sum(len(v) for v in roadmap.values())
    assert total_missing > 0, "Expected missing skills for a minimal-skill profile"