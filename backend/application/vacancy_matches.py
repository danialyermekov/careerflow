"""Match a user's skills against recently collected vacancies of one profession.

The market profile is the share of vacancies that mention each skill; the user's coverage weights
each skill by that share, so missing SQL (asked in most jobs) costs more than missing Kafka.

A vacancy is `ready` when the user lacks at most one of its required skills and `almost` when two
or three are missing; nice-to-have skills never count as missing, and the market shares count
required skills only. Vacancies with fewer than two recognised skills are left out: they cannot support
either claim.
"""
from collections import Counter
from collections.abc import Iterable
from datetime import datetime

from domain.skills_taxonomy import normalize_skill
from ingestion.classify import SKILL_PATTERNS, extract_skills

READY_MAX_MISSING = 1
ALMOST_MAX_MISSING = 3
MIN_JOB_SKILLS = 2
LIMIT = 6
MARKET_MIN_SAMPLE = 30  # fewer vacancies than this give noisy shares, so the profile is marked unreliable
MARKET_MIN_SHARE = 0.10  # skills in fewer jobs than this are noise
MARKET_TOP = 12
# Entry and mid-level first: most CareerFlow users are students and career changers.
SENIORITY_ORDER = {'entry-level': 0, 'intern': 0, 'mid-level': 1, None: 2, 'senior': 3}
PUBLIC_FIELDS = ('title', 'company', 'url', 'source', 'seniority', 'salary_min', 'salary_max',
                 'salary_currency', 'salary_period', 'worldwide', 'is_remote', 'location_country', 'published_at')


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
    mentions: Counter[str] = Counter()
    for row in rows:
        total += 1
        job_skills = list(dict.fromkeys(row.get('skills') or []))
        mentions.update(job_skills)
        if len(job_skills) < MIN_JOB_SKILLS:
            continue
        missing = [skill for skill in job_skills if skill not in known]
        if len(missing) > ALMOST_MAX_MISSING:
            continue
        item = {field: row.get(field) for field in PUBLIC_FIELDS}
        item['matched_skills'] = [skill for skill in job_skills if skill in known]
        item['missing_skills'] = missing
        item['nice_skills'] = [skill for skill in dict.fromkeys(row.get('nice_skills') or []) if skill not in job_skills]
        (ready if len(missing) <= READY_MAX_MISSING else almost).append(item)
    return {'total': total, 'ready': _best(ready), 'almost': _best(almost), 'market': market_profile(mentions, total, known)}


def market_profile(mentions: Counter[str], total: int, known: set[str]) -> dict:
    """Skills asked in at least MARKET_MIN_SHARE of the vacancies and the user's weighted coverage of them."""
    shares = {skill: count / total for skill, count in mentions.items()} if total else {}
    significant = sorted(((skill, share) for skill, share in shares.items() if share >= MARKET_MIN_SHARE),
                         key=lambda item: (-item[1], item[0]))
    weight = sum(share for _, share in significant)
    covered = sum(share for skill, share in significant if skill in known)
    return {
        'sample': total,
        'reliable': total >= MARKET_MIN_SAMPLE,
        'coverage': round(covered / weight, 3) if weight else None,
        'skills': [{'skill': skill, 'share': round(share, 3), 'known': skill in known}
                   for skill, share in significant[:MARKET_TOP]],
    }


def _best(items: list[dict]) -> list[dict]:
    def key(item: dict):
        seniority = SENIORITY_ORDER.get((item.get('seniority') or '').lower() or None, 4)
        published = item.get('published_at')
        recency = -published.timestamp() if isinstance(published, datetime) else 0
        return (len(item['missing_skills']), seniority, -len(item['matched_skills']), recency)
    return sorted(items, key=key)[:LIMIT]
