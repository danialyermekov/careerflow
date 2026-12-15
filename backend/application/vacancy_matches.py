"""Match a user's skills against recently collected vacancies of one profession.

A vacancy is `ready` when the user lacks at most one of its skills and `almost` when two or three
are missing. Vacancies with fewer than two recognised skills are left out: they cannot support
either claim.
"""
from collections.abc import Iterable
from datetime import datetime

from domain.skills_taxonomy import normalize_skill
from ingestion.classify import SKILL_PATTERNS, extract_skills

READY_MAX_MISSING = 1
ALMOST_MAX_MISSING = 3
MIN_JOB_SKILLS = 2
LIMIT = 6
# Entry and mid-level first: most CareerFlow users are students and career changers.
SENIORITY_ORDER = {'entry-level': 0, 'intern': 0, 'mid-level': 1, None: 2, 'senior': 3}
PUBLIC_FIELDS = ('title', 'company', 'url', 'source', 'seniority', 'salary_min', 'salary_max',
                 'salary_currency', 'salary_period', 'worldwide', 'published_at')


def canonical_skills(user_skills: Iterable[str]) -> set[str]:
    """Map form skills ("Power BI", "React", "Go") to the canonical names used for vacancies."""
    canonical: set[str] = set()
    for raw in user_skills:
        token = raw.strip().lower()
        for candidate in (token, normalize_skill(token)):
            if candidate in SKILL_PATTERNS:
                canonical.add(candidate)
                break
        else:
            canonical.update(extract_skills(raw))
    return canonical


def match_vacancies(rows: Iterable[dict], user_skills: Iterable[str]) -> dict:
    known = canonical_skills(user_skills)
    ready, almost = [], []
    total = 0
    for row in rows:
        total += 1
        job_skills = list(dict.fromkeys(row.get('skills') or []))
        if len(job_skills) < MIN_JOB_SKILLS:
            continue
        missing = [skill for skill in job_skills if skill not in known]
        if len(missing) > ALMOST_MAX_MISSING:
            continue
        item = {field: row.get(field) for field in PUBLIC_FIELDS}
        item['matched_skills'] = [skill for skill in job_skills if skill in known]
        item['missing_skills'] = missing
        (ready if len(missing) <= READY_MAX_MISSING else almost).append(item)
    return {'total': total, 'ready': _best(ready), 'almost': _best(almost)}


def _best(items: list[dict]) -> list[dict]:
    def key(item: dict):
        seniority = SENIORITY_ORDER.get((item.get('seniority') or '').lower() or None, 4)
        published = item.get('published_at')
        recency = -published.timestamp() if isinstance(published, datetime) else 0
        return (len(item['missing_skills']), seniority, -len(item['matched_skills']), recency)
    return sorted(items, key=key)[:LIMIT]
