"""HeadHunter (hh.kz) through its API, with CareerFlow's approved application (December 2026).

Searched: vacancies located in Kazakhstan (`area=40`) in the IT professional roles below. The API needs the
application token (HH_ACCESS_TOKEN; it does not expire) and an `HH-User-Agent` with the developer's contact
(HH_CONTACT_EMAIL); without them the source is skipped, not failed.

Terms of the API (dev.hh.ru developer agreement) that shape what is stored and shown:
- data is used only for job search and labour-market information, and every posting links to hh.kz;
- postings moved to the archive are deleted: a run that read hh in full deletes the hh postings it did not see
  (ingestion.run), instead of keeping them for 90 days like other sources;
- hh data is not passed to third-party services: single hh postings are left out of what the AI assistant
  and the Telegram digest send (domain.postings.SHAREABLE), only aggregate counts include them.

Search pages give only a snippet; skills come from the full posting (description and key skills), so a
posting's detail is read once, when it first appears, and its stored skills are reused on later runs.
"""
import time
from collections import Counter
from collections.abc import Callable, Iterator
from datetime import datetime

import httpx

import re

from application.vacancy_import import text_of
from domain.postings import normalize_city
from ingestion.classify import extract_skill_sections, extract_skills, profession_for_title, without_company_skills
from ingestion.record import Vacancy

NAME = 'hh'
API = 'https://api.hh.ru'
AREA = '40'  # Kazakhstan
HOST = 'hh.kz'  # links (alternate_url) point at the Kazakhstan site
PER_PAGE = 100
DEPTH = 2000  # the API returns at most this many results of one search
# Professional roles of the "Information technology" category that map to CareerFlow professions; left out:
# art and creative directors, game designers, methodologists, CIO/CTO, heads of analytics, technical writers.
ROLES = ('96', '160', '156', '165', '164', '10', '150', '148', '124', '113', '114', '112', '116', '121', '104', '107',
         '73', '34')
EXPERIENCE = ('noExperience', 'between1And3', 'between3And6', 'moreThan6')
SENIORITY = {'noExperience': 'Entry-level', 'between3And6': 'Mid-level', 'moreThan6': 'Senior'}
# The level a title states wins over the one read from required experience: hh files a "Senior Data Analyst"
# asking for 3-6 years under the same experience as a middle one.
TITLE_LEVELS = (
    ('Senior', re.compile(r'(?<!\w)(?:senior|sr\.?|lead|team\s*lead|tech\s*lead|principal|staff|head|chief|'
                          r'ведущ\w*|старш\w*|главн\w*|тимлид\w*|лид)(?!\w)', re.IGNORECASE)),
    ('Mid-level', re.compile(r'(?<!\w)(?:middle|mid)(?!\w)', re.IGNORECASE)),
    ('Entry-level', re.compile(r'(?<!\w)(?:junior|jr\.?|intern(?:ship)?|trainee|младш\w*|стаж[её]р\w*|джун\w*)(?!\w)',
                               re.IGNORECASE)),
)
YEARS = {'noExperience': 'none', 'between1And3': '1-3', 'between3And6': '3-6', 'moreThan6': '6+'}
PERIODS = {'MONTH': 'month', 'HOUR': 'hour'}
CURRENCIES = {'RUR': 'RUB'}


class Client:
    def __init__(self, client: httpx.Client, token: str, contact: str, pause: float = 0.2,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self._client, self._pause, self._sleep = client, pause, sleep
        self._headers = {'Authorization': f'Bearer {token}', 'HH-User-Agent': f'CareerFlow/1.0 ({contact})'}

    def get(self, path: str, params: dict | None = None) -> httpx.Response:
        for attempt in range(3):
            response = self._client.get(f'{API}{path}', params={**(params or {}), 'host': HOST}, headers=self._headers)
            self._sleep(self._pause)
            if response.status_code != 429 and response.status_code < 500:
                break
            self._sleep(float(response.headers.get('Retry-After') or 5 * (attempt + 1)))
        if response.status_code != 404:
            response.raise_for_status()
        return response


def search(api: Client) -> Iterator[dict]:
    """Every open posting of the IT roles in Kazakhstan, once each. A role with more postings than one search can
    reach is read once per experience level instead."""
    seen: set[str] = set()
    for role in ROLES:
        base = {'area': AREA, 'professional_role': role, 'per_page': PER_PAGE, 'order_by': 'publication_time'}
        first = api.get('/vacancies', {**base, 'page': 0}).json()
        searches = [base] if first.get('found', 0) <= DEPTH else [{**base, 'experience': level} for level in EXPERIENCE]
        for params in searches:
            page, pages = 0, None
            while pages is None or page < pages:
                data = first if params is base and page == 0 else api.get('/vacancies', {**params, 'page': page}).json()
                pages = min(data.get('pages') or 0, DEPTH // PER_PAGE)
                for item in data.get('items') or []:
                    if item.get('id') and item['id'] not in seen:
                        seen.add(item['id'])
                        yield item
                page += 1


def fetch(api: Client, stored: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] | None = None,
          unmatched: Counter | None = None) -> Iterator[dict]:
    """Search results, each with the skills it needs: stored ones for postings seen before (`stored`: source_id ->
    (skills, nice skills)), otherwise the full posting is read. Titles no CareerFlow profession matches are counted
    in `unmatched` as (hh role, title) and skipped."""
    stored = stored or {}
    for item in search(api):
        if item.get('archived'):
            continue
        if not profession_for_title(_title(item)):
            if unmatched is not None:
                role = ((item.get('professional_roles') or [{}])[0]).get('name') or '?'
                unmatched[(role, _title(item).lower())] += 1
            continue
        if item['id'] in stored:
            yield {**item, '_skills': stored[item['id']]}
            continue
        detail = api.get(f'/vacancies/{item["id"]}')
        if detail.status_code == 404:
            continue
        yield {**item, **detail.json()}


def parse(item: dict) -> Vacancy | None:
    title = _title(item)
    profession = profession_for_title(title)
    url = item.get('alternate_url')
    if not profession or not url or item.get('archived'):
        return None
    company = (item.get('employer') or {}).get('name') or None
    if '_skills' in item:
        skills, nice_skills = (without_company_skills(tuple(found), company) for found in item['_skills'])
    else:
        key_skills = ', '.join(str(skill.get('name') or '') for skill in item.get('key_skills') or [])
        skills, nice_skills = extract_skill_sections(title, item.get('description'), company=company)
        tagged = tuple(skill for skill in extract_skills(key_skills) if skill not in skills)
        skills, nice_skills = skills + tagged, tuple(skill for skill in nice_skills if skill not in tagged)
    formats = {str(entry.get('id')) for entry in item.get('work_format') or []}
    schedule_id = (item.get('schedule') or {}).get('id')
    if 'HYBRID' in formats:
        work_format = 'hybrid'
        remote = False
    elif 'REMOTE' in formats or schedule_id == 'remote':
        work_format = 'remote'
        remote = True
    else:
        work_format = 'office'
        remote = False
    city = normalize_city((item.get('area') or {}).get('name'))
    salary = item.get('salary_range') or item.get('salary') or {}
    mode = (salary.get('mode') or {}).get('id')
    currency = str(salary.get('currency') or '').upper()
    return Vacancy(
        source=NAME,
        source_id=str(item['id']),
        title=title,
        company=company,
        url=url,
        profession=profession,
        skills=tuple(skills),
        nice_skills=tuple(nice_skills),
        is_remote=remote,
        worldwide=False,
        location_country=None if remote else 'KZ',
        location_city=city,
        work_format=work_format,
        eligible_countries=('KZ',),
        seniority=seniority(title, (item.get('experience') or {}).get('id') or ''),
        experience=YEARS.get((item.get('experience') or {}).get('id') or ''),
        salary_min=_int(salary.get('from')),
        salary_max=_int(salary.get('to')),
        salary_currency=CURRENCIES.get(currency, currency)[:3] or None,
        # Older postings have no mode; hh's salary was monthly before modes existed.
        salary_period=PERIODS.get(mode or 'MONTH') if salary.get('from') or salary.get('to') else None,
        published_at=_date(item.get('published_at')),
        description=text_of(item.get('description')) or None,
    )


def seniority(title: str, experience: str) -> str | None:
    """The level a title names (the first of TITLE_LEVELS that matches), else the one hh's experience implies.

    A posting asking for no experience stays entry level: "Senior" there is a misnomer, not a requirement."""
    if experience == 'noExperience':
        return SENIORITY[experience]
    named = next((label for label, pattern in TITLE_LEVELS if pattern.search(title)), None)
    return named or SENIORITY.get(experience)


def _title(item: dict) -> str:
    return ' '.join(str(item.get('name') or '').split())


def _int(value) -> int | None:
    return int(value) if isinstance(value, (int, float)) and value > 0 else None


def _date(value) -> datetime | None:
    try:
        return datetime.strptime(value, '%Y-%m-%dT%H:%M:%S%z') if value else None
    except (TypeError, ValueError):
        return None
