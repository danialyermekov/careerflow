"""Remote OK (https://remoteok.com/api): the latest ~100 remote jobs in one response.

Terms, stated in the response's `legal` field: link back to the job's Remote OK URL (no nofollow) and
name Remote OK as the source, or API access is suspended; do not use the Remote OK logo.
"""
from collections.abc import Iterator
from datetime import datetime

import httpx

from ingestion.classify import extract_skill_sections, level_in_title, profession_for_title
from ingestion.eligibility import title_names_elsewhere
from ingestion.record import Vacancy

NAME = 'remoteok'
API_URL = 'https://remoteok.com/api'
WORLDWIDE = {'', 'worldwide', 'anywhere', 'remote', 'global'}


def fetch(client: httpx.Client) -> Iterator[dict]:
    response = client.get(API_URL)
    response.raise_for_status()
    # The first element is the legal notice, not a job.
    yield from (item for item in response.json() if isinstance(item, dict) and item.get('id'))


def parse(job: dict) -> Vacancy | None:
    title = (job.get('position') or '').strip()
    profession = profession_for_title(title)
    url = job.get('url')
    if not profession or not url or title_names_elsewhere(title):
        return None
    location = (job.get('location') or '').strip()
    worldwide = location.lower() in WORLDWIDE
    published = job.get('date')
    skills, nice_skills = extract_skill_sections(title, job.get('description'), ' '.join(job.get('tags') or []),
                                                 company=job.get('company'))
    return Vacancy(
        source=NAME,
        source_id=str(job['id']),
        title=title,
        company=job.get('company'),
        url=url,
        profession=profession,
        skills=skills,
        nice_skills=nice_skills,
        is_remote=True,
        worldwide=worldwide,
        work_format='remote',
        seniority=level_in_title(title),
        eligible_countries=('KZ',) if 'kazakhstan' in location.lower() else (),
        salary_min=job.get('salary_min') or None,
        salary_max=job.get('salary_max') or None,
        salary_currency='USD' if job.get('salary_min') or job.get('salary_max') else None,
        salary_period='annual' if job.get('salary_min') or job.get('salary_max') else None,
        published_at=datetime.fromisoformat(published) if published else None,
    )
