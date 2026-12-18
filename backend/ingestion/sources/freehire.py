"""freehire.me job aggregator (https://freehire.me), searched per candidate country.

Public JSON API, no key. The maintainer allowed CareerFlow to use and show its postings (email reply,
December 2026). We link every posting to its freehire page and credit freehire as the source; the
`/api/v1/go/` redirect is disallowed for robots, so it is not used.

Only the `is_tech=tech` facet is collected: it held about 96% of the postings our title rules accept
(sample of 500 Kazakhstan jobs, December 2026) at a third of the requests, about 60 a run, one second
apart. Postings freehire itself took from Himalayas or Remote OK are skipped, because those sources
are collected directly.
"""
import time
from collections.abc import Iterator
from datetime import datetime

import httpx

from application.vacancy_import import text_of
from domain.postings import normalize_city
from ingestion.classify import SKILL_PATTERNS, extract_skill_sections, extract_skills, profession_for_title
from ingestion.record import Vacancy

NAME = 'freehire'
SEARCH_URL = 'https://freehire.me/api/v1/agent/jobs/search'
FACETS_URL = 'https://freehire.me/api/v1/jobs/facets'
JOB_URL = 'https://freehire.me/jobs/{slug}'
PAGE = 100  # the API's maximum
MAX_PAGES = 20  # per category; Kazakhstan's largest had ~520 tech jobs in December 2026 (~3,800 in 59 pages overall)
COLLECTED_DIRECTLY = {'himalayas', 'remoteok'}
SENIORITY = {'intern': 'Intern', 'junior': 'Entry-level', 'middle': 'Mid-level', 'senior': 'Senior',
             'lead': 'Senior', 'staff': 'Senior', 'principal': 'Senior'}
PERIODS = {'year': 'annual', 'yearly': 'annual', 'annual': 'annual', 'month': 'month', 'monthly': 'month',
           'hour': 'hour', 'hourly': 'hour'}


def fetch(client: httpx.Client, country: str, pause: float = 1.0) -> Iterator[dict]:
    """Every open tech posting freehire lists for `country`, worldwide remote ones included.

    Paging one long result list repeats and skips postings (many share a timestamp, so their order
    shifts between requests), so the list is read one category at a time, each well under a page
    limit's reach; the facet counts say how many pages each needs.
    """
    params = {'countries': country, 'is_tech': 'tech'}
    categories = _get(client, FACETS_URL, params).json()['data']['facets'].get('category') or {}
    seen: set[str] = set()
    for category, count in sorted(categories.items()):
        for page in range(min(MAX_PAGES, -(-int(count) // PAGE))):
            jobs = _get(client, SEARCH_URL, {**params, 'category': category, 'limit': PAGE, 'offset': page * PAGE,
                                             'include_description': 'true', 'description_format': 'html'}).json().get('data') or []
            for job in jobs:
                if job.get('public_slug') not in seen:
                    seen.add(job.get('public_slug'))
                    yield {**job, '_searched_country': country}
            time.sleep(pause)
            if not jobs:
                break


def _get(client: httpx.Client, url: str, params: dict) -> httpx.Response:
    for attempt in range(3):
        response = client.get(url, params=params)
        if response.status_code != 429 and response.status_code < 500:
            break
        time.sleep(float(response.headers.get('Retry-After') or 10 * (attempt + 1)))
    response.raise_for_status()
    return response


def parse(job: dict, skip_sources: set[str] = COLLECTED_DIRECTLY) -> Vacancy | None:
    """`skip_sources`: freehire's upstream sources collected directly in this run (hh too, when it is read)."""
    title = ' '.join((job.get('title') or '').split())
    slug = job.get('public_slug')
    profession = profession_for_title(title)
    if not profession or not slug or job.get('closed_at') or job.get('source') in skip_sources:
        return None
    enrichment = job.get('enrichment') or {}
    countries = [code.upper() for code in job.get('countries') or []]
    searched = job.get('_searched_country')
    raw_mode = str(job.get('work_mode') or '').strip().lower()
    if raw_mode == 'hybrid':
        work_format = 'hybrid'
        remote = False
    elif raw_mode == 'remote' or job.get('remote') is True:
        work_format = 'remote'
        remote = True
    elif raw_mode in {'onsite', 'on-site', 'office'}:
        work_format = 'office'
        remote = False
    else:
        work_format = None
        remote = False
    city = _extract_city(job)
    skills, nice_skills = extract_skill_sections(title, job.get('description'), company=job.get('company'))
    if len(skills) < 2:
        # Short postings (Telegram channels, some hh.ru ads) say little; freehire's own tags fill in.
        tagged = tuple(skill for skill in _canonical(job.get('skills') or []) if skill not in skills)
        skills, nice_skills = skills + tagged, tuple(skill for skill in nice_skills if skill not in tagged)
    seniority = enrichment.get('seniority') or job.get('experience_level')
    return Vacancy(
        source=NAME,
        source_id=slug,
        title=title,
        company=job.get('company') or None,
        url=JOB_URL.format(slug=slug),
        profession=profession,
        skills=skills,
        nice_skills=nice_skills,
        is_remote=remote,
        worldwide=False,  # freehire lists the countries a remote job accepts; it never says "anywhere"
        location_country=countries[0] if not remote and len(countries) == 1 else None,
        location_city=city,
        work_format=work_format,
        eligible_countries=tuple(sorted({searched} if searched else set())),
        seniority=SENIORITY.get(str(seniority).lower()) if seniority else None,
        salary_min=_int(enrichment.get('salary_min')),
        salary_max=_int(enrichment.get('salary_max')),
        salary_currency=(enrichment.get('salary_currency') or '').upper()[:3] or None,
        salary_period=PERIODS.get(str(enrichment.get('salary_period') or '').lower()),
        published_at=_date(job.get('posted_at')),
        description=text_of(job.get('description')) or None,
    )


TAG_ALIASES = {'ci-cd': 'ci/cd', 'csharp': 'c#', 'cpp': 'c++', 'plsql': 'oracle', 'nodejs': 'node.js'}


def _canonical(names: list[str]) -> tuple[str, ...]:
    """freehire's tags (lowercase, words joined by hyphens: `ci-cd`, `windows-server`) as our skill names."""
    found: dict[str, None] = {}
    for name in names:
        token = str(name).strip().lower()
        token = TAG_ALIASES.get(token, token.replace('-', ' '))
        for skill in ((token,) if token in SKILL_PATTERNS else extract_skills(token)):
            found[skill] = None
    return tuple(found)


def _extract_city(job: dict) -> str | None:
    """Pick the first recognized KZ city from `cities` or `location`."""
    for entry in job.get('cities') or []:
        city = normalize_city(str(entry))
        if city:
            return city
    for part in str(job.get('location') or '').split(','):
        city = normalize_city(part)
        if city:
            return city
    return None


def _int(value) -> int | None:
    return int(value) if isinstance(value, (int, float)) and value > 0 else None


def _date(value) -> datetime | None:
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00')) if value else None
    except ValueError:
        return None
