"""Public pages of single skills: who asks for a skill, together with what, and what those vacancies pay.

The list is fixed, because the site's pages are built before any vacancy is read (frontend/src/data/skillPages.js holds the
same one; tests/test_skill_pages.py compares them). It has the tools and technologies people look for by name. A language or
platform whose developers have a page of their own (application/profession_pages.py) is not here: two pages about one thing
would compete in the search results.
"""
from collections import Counter
from collections.abc import Iterable
from datetime import datetime, timezone

from application.profession_pages import market_salary, newly_posted, profession_slug, salaries_by_level, salary_summary
from application.vacancy_matches import canonical_skills
from domain.postings import distinct_postings, is_junior
from domain.skill_labels import skill_label

SKILL_PAGES = (
    'sql', 'python', 'javascript', 'typescript', 'kotlin', 'bash', 'html', 'css',
    'react.js', 'vue.js', 'angular.js', 'node.js', 'spring', 'django', 'fastapi', 'rest api', 'microservices',
    'postgresql', 'oracle', 'clickhouse', 'mongodb', 'redis', 'kafka', 'rabbitmq', 'airflow', 'spark', 'etl',
    'git', 'linux', 'docker', 'kubernetes', 'ci/cd', 'jenkins', 'ansible', 'terraform', 'aws', 'azure', 'gcp',
    'windows server', 'active directory', 'vmware', 'cisco', 'networking', 'zabbix', 'siem',
    'excel', 'powerbi', 'tableau', 'pandas', 'machine learning', 'pytorch', 'llm', 'rag',
    'bpmn', 'jira', 'confluence', 'figma', 'postman', 'selenium', 'playwright',
)
SKILLS_BY_SLUG = {profession_slug(skill_label(skill)): skill for skill in SKILL_PAGES}
LISTED = 12
PROFESSIONS_LISTED = 10


def resolve_skill(raw: str) -> str | None:
    """The canonical name of a skill given by its name, a synonym or its page's slug; None for one CareerFlow does not know."""
    return SKILLS_BY_SLUG.get(raw.strip().lower()) or min(canonical_skills([raw]), default=None)


def skills_of(row: dict) -> set[str]:
    return set(row.get('skills') or ())


def skills_overview(rows: Iterable[dict]) -> dict:
    """How many open postings ask for every skill that has a page, the most wanted first."""
    postings = distinct_postings(rows)
    counts = Counter(skill for row in postings for skill in skills_of(row))
    items = [{'skill': skill, 'slug': slug, 'open': counts[skill], 'share': _share(counts[skill], len(postings))}
             for slug, skill in SKILLS_BY_SLUG.items()]
    return {'total': len(postings), 'items': sorted(items, key=lambda item: (-item['open'], item['skill']))}


def _share(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def skill_overview(rows: Iterable[dict], skill: str, country: str = 'KZ', now: datetime | None = None) -> dict:
    """The open postings that ask for `skill`: how many, in which professions, with which other skills, for what pay. The share
    of a profession is that of its own postings, so it tells how much the skill matters there and not how large it is.
    `market_salary` is the median of every open posting, to compare with.
    Reposts count once, as in the daily history."""
    postings = distinct_postings(rows)
    mine = [row for row in postings if skill in skills_of(row)]
    all_by_profession = Counter(row['profession'] for row in postings)
    by_profession = Counter(row['profession'] for row in mine)
    others = Counter(other for row in mine for other in skills_of(row) if other != skill)
    latest = now or max((row['last_seen_at'] for row in postings), default=datetime.now(timezone.utc))
    in_country = sum(row.get('location_country') == country for row in mine)
    return {
        'skill': skill, 'total': len(postings), 'share': _share(len(mine), len(postings)),
        'in_country': in_country, 'remote': len(mine) - in_country,
        'new_7d': newly_posted(mine, latest), 'junior': sum(map(is_junior, mine)),
        'professions': [{'profession': name, 'slug': profession_slug(name), 'open': count, 'share': _share(count, all_by_profession[name])}
                        for name, count in sorted(by_profession.items(), key=lambda pair: (-pair[1], pair[0]))[:PROFESSIONS_LISTED]],
        'with': [{'skill': other, 'open': count, 'share': _share(count, len(mine))}
                 for other, count in sorted(others.items(), key=lambda pair: (-pair[1], pair[0]))[:LISTED]],
        'market_salary': market_salary(postings, country), **salary_summary(mine), 'levels': salaries_by_level(mine),
    }
