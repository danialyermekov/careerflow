"""Live API evaluation: labelled skill profiles against a running backend (CAREERFLOW_TEST_API_URL).

CI skips this file; run it against a local server with collected vacancies. Professions and their skill
profiles come from current vacancies, so the expectations describe today's market, not a fixed model.

  TIER 1 – Clear profiles, one per profession, including the professions added from vacancy data.
    The expected profession must be top-1, except Machine Learning Engineer: current ML vacancies ask
    mostly for LLM and RAG work, so a classic ML stack (scikit-learn, PyTorch) may rank Data Scientist
    first; top-2 is accepted there.

  TIER 2 – Borderline profiles for overlapping pairs (DE ↔ Cloud, Backend ↔ DE, DS ↔ MLE, DS ↔ DA,
    BA ↔ DA); top-1 or top-2 is accepted.

  TIER 3 – Edge profiles: a broad generalist and a specialist with few recognised skills.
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
        True,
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
    ({"skills": ["figma", "photoshop", "prototyping", "ux research", "design systems"]}, "UI/UX Designer", False),
    ({"skills": ["selenium", "postman", "sql", "jira", "manual testing", "test automation"]}, "QA Engineer", False),
    ({"skills": ["1c", "sql", "xml"]}, "1C Developer", False),
    ({"skills": ["windows server", "active directory", "networking", "linux", "vmware", "bash"]}, "System Administrator", False),
    ({"skills": ["siem", "iam", "owasp", "networking", "python", "linux"]}, "Security Engineer", False),
    ({"skills": ["jira", "agile", "confluence", "scrum", "excel"]}, "Project Manager", False),
    ({"skills": ["product management", "a/b testing", "sql", "jira", "analytics", "agile"]}, "Product Manager", True),
    ({"skills": ["react", "typescript", "javascript", "html", "css", "next.js"]}, "Frontend Developer", False),
    ({"skills": ["kotlin", "android", "java", "git"]}, "Mobile Developer", False),
    ({"skills": ["python", "django", "postgresql", "docker", "redis", "rest api"]}, "Backend Developer", False),
    ({"skills": ["react", "node.js", "typescript", "postgresql", "docker"]}, "Full-stack Developer", False),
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
    # Backend ↔ DE: backend dev who works with queues and databases
    (
        {
            "skills": ["python", "java", "postgresql", "rest api",
                        "kafka", "rabbitmq", "docker", "git"],
        },
        "Backend Developer",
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
    """The original seven professions have enough vacancies to stay in the ranking."""
    expected_profs = {
        "Business Analyst", "Cloud Engineer", "Data Analyst",
        "Data Engineer", "Data Scientist",
        "Machine Learning Engineer", "Software Engineer",
    }
    profile = CLEAR_PROFILES[0][0]
    r = httpx.post(f"{BASE_URL}/recommend", json=profile, headers=GUEST_HEADERS, timeout=30)
    data = r.json()
    returned = set(data["final_scores"].keys())
    assert expected_profs <= returned, f"Missing professions: {expected_profs - returned}"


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