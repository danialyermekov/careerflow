"""Himalayas remote jobs (https://himalayas.app/api), searched per candidate country.

Terms (https://himalayas.app/terms#api): link every Apply action to `applicationLink`, credit Himalayas
visibly, show jobs only on our own site, cache, and remove expired jobs. No key is needed.
"""
import time
from collections.abc import Iterator
from datetime import datetime, timezone

import httpx

from application.vacancy_import import text_of
from ingestion.classify import extract_skill_sections, profession_for_title, stated_level
from ingestion.eligibility import title_names_elsewhere
from ingestion.record import SALARY_PERIODS, Vacancy

NAME = 'himalayas'
SEARCH_URL = 'https://himalayas.app/jobs/api/search'
MAX_PAGES = 200  # 20 jobs a page; Kazakhstan had ~2,100 jobs (~106 pages) in December 2026
COUNTRY_NAMES = {'KZ': 'Kazakhstan'}


def fetch(client: httpx.Client, country: str, pause: float = 1.0) -> Iterator[dict]:
    """Every job a resident of `country` may apply to, worldwide ones included, newest first."""
    for page in range(1, MAX_PAGES + 1):
        response = client.get(SEARCH_URL, params={'country': country, 'sort': 'recent', 'page': page})
        if response.status_code == 429:
            time.sleep(float(response.headers.get('Retry-After') or 30))
            response = client.get(SEARCH_URL, params={'country': country, 'sort': 'recent', 'page': page})
        response.raise_for_status()
        jobs = response.json().get('jobs') or []
        for job in jobs:
            yield {**job, '_searched_country': country}
        if len(jobs) < 20:
            return
        time.sleep(pause)


def parse(job: dict) -> Vacancy | None:
    title = (job.get('title') or '').strip()
    profession = profession_for_title(title)
    url = job.get('applicationLink') or job.get('guid')
    if not profession or not url or not job.get('guid') or title_names_elsewhere(title):
        return None
    restrictions = job.get('locationRestrictions') or []
    searched = job.get('_searched_country')
    eligible = {searched} if searched else set()
    eligible |= {code for code, name in COUNTRY_NAMES.items() if name in restrictions}
    seniority = job.get('seniority') or []
    period = str(job.get('salaryPeriod') or '').lower()
    published = job.get('pubDate')
    skills, nice_skills = extract_skill_sections(title, job.get('description'), company=job.get('companyName'))
    return Vacancy(
        source=NAME,
        source_id=job['guid'],
        title=title,
        company=job.get('companyName'),
        url=url,
        profession=profession,
        skills=skills,
        nice_skills=nice_skills,
        is_remote=True,
        worldwide=not restrictions,
        work_format='remote',
        eligible_countries=tuple(sorted(eligible)),
        seniority=stated_level(title, seniority[0] if seniority else None),
        salary_min=_int(job.get('minSalary')),
        salary_max=_int(job.get('maxSalary')),
        salary_currency=job.get('currency') or None,
        salary_period=SALARY_PERIODS.get(period, period or None),
        description=text_of(job.get('description')) or None,
        published_at=datetime.fromtimestamp(published, timezone.utc) if published else None,
    )


def _int(value) -> int | None:
    return int(value) if isinstance(value, (int, float)) and value > 0 else None
