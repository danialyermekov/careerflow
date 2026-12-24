"""HeadHunter (hh.kz, hh.ru) through its API, with CareerFlow's approved application (December 2026).

Searched: vacancies located in each collected country (Kazakhstan `area=40` on hh.kz, Russia `area=113` on hh.ru)
in the IT professional roles below. A Russian posting counts for Kazakhstan only when it is remote and its text says
a candidate there may take it (ingestion.eligibility). The API needs the
application token (HH_ACCESS_TOKEN; it does not expire) and an `HH-User-Agent` with the developer's contact
(HH_CONTACT_EMAIL); without them the source is skipped, not failed.

Terms of the API (dev.hh.ru developer agreement) that shape what is stored and shown:
- data is used only for job search and labour-market information, and every posting links to hh.kz;
- postings moved to the archive are deleted: a run that read hh in full deletes the hh postings it did not see
  (ingestion.run), instead of keeping them for 90 days like other sources;
- hh data is not passed to third-party services: single hh postings are left out of what the AI assistant
  and the Telegram digest send (domain.postings.SHAREABLE), only aggregate counts include them.

Every run counts every posting of the search list (title, employer, place, format, salary and experience come with
it). Search pages give only a snippet; skills come from the full posting (description and key skills), so a
posting's detail is read once, when it first appears, and its stored skills are reused on later runs. A change of
rules (classify.RULES_SINCE) reads every stored posting once more, or skills would seem to grow for weeks as new
postings replace those read by the old rules.
"""
import time
from collections import Counter
from collections.abc import Callable, Collection, Iterator
from datetime import datetime, timedelta, timezone

import httpx

import re

from domain.postings import normalize_city
from ingestion.eligibility import open_to_kazakhstan
from application.vacancy_import import text_of
from ingestion.classify import extract_skill_sections, extract_skills, profession_for_title, without_company_skills
from ingestion.record import Vacancy

NAME = 'hh'
API = 'https://api.hh.ru'
AREAS = {'KZ': '40', 'RU': '113'}
HOSTS = {'KZ': 'hh.kz', 'RU': 'hh.ru'}  # links (alternate_url) point at the country's own site
AREA, HOST = AREAS['KZ'], HOSTS['KZ']
PER_PAGE = 100
DEPTH = 2000  # the API returns at most this many results of one search
# Professional roles of the "Information technology" category that map to CareerFlow professions; left out:
# art and creative directors, game designers, methodologists, CIO/CTO, heads of analytics, technical writers.
ROLES = ('96', '160', '156', '165', '164', '10', '150', '148', '124', '113', '114', '112', '116', '121', '104', '107',
         '73', '34')
EXPERIENCE = ('noExperience', 'between1And3', 'between3And6', 'moreThan6')
RECENT = timedelta(days=30)  # a search still too deep by experience is split by publication time, newest month first
MIN_WINDOW = timedelta(hours=1)  # narrower windows are not split further
REREAD_SECONDS = 150 * 60  # reading stored postings again after a change of rules; the workflow allows 300 minutes in all
MAX_REFUSED = 5  # full postings hh refuses in a row before the run stops asking for them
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

    def get(self, path: str, params: dict | None = None, host: str = HOST) -> httpx.Response:
        for attempt in range(3):
            try:
                response = self._client.get(f'{API}{path}', params={**(params or {}), 'host': host}, headers=self._headers)
            except httpx.TransportError:  # a dropped connection or a timeout
                if attempt == 2:
                    raise
                self._sleep(5 * (attempt + 1))
                continue
            self._sleep(self._pause)
            if response.status_code != 429 and response.status_code < 500:
                break
            self._sleep(float(response.headers.get('Retry-After') or 5 * (attempt + 1)))
        if response.status_code != 404:
            response.raise_for_status()
        return response


def search(api: Client, country: str = 'KZ') -> Iterator[dict]:
    """Every open posting of the IT roles in `country`, once each, marked with the country as `_country`. A search
    finding more postings than one search can reach (DEPTH) is split by experience level, then by publication time."""
    seen: set[str] = set()
    host = HOSTS[country]
    for role in ROLES:
        base = {'area': AREAS[country], 'professional_role': role, 'per_page': PER_PAGE, 'order_by': 'publication_time'}
        for params, first in _reachable(api, base, host):
            page, pages = 0, None
            while pages is None or page < pages:
                data = first if page == 0 else _found(api, {**params, 'page': page}, host)
                pages = min(data.get('pages') or 0, DEPTH // PER_PAGE)
                for item in data['items']:
                    if item.get('id') and item['id'] not in seen:
                        seen.add(item['id'])
                        yield {**item, '_country': country}
                page += 1
    if not seen:
        raise ValueError(f'no postings at all in {country}')


def _found(api: Client, params: dict, host: str) -> dict:
    """One page of search results. Anything else hh answers with 200 (a captcha, an error) is its failure, not an empty
    market: postings a full read did not list are deleted as closed."""
    data = api.get('/vacancies', params, host=host).json()
    if not isinstance(data, dict) or 'found' not in data or not isinstance(data.get('items'), list):
        raise ValueError(f'not a page of search results: {str(data)[:200]}')
    return data


def _reachable(api: Client, params: dict, host: str,
               window: tuple[datetime | None, datetime] | None = None) -> Iterator[tuple[dict, dict]]:
    """Searches covering `params` that each find at most DEPTH postings, with the first page of each."""
    first = _found(api, {**params, 'page': 0}, host)
    if first['found'] <= DEPTH:
        yield params, first
        return
    if 'experience' not in params:
        for level in EXPERIENCE:
            yield from _reachable(api, {**params, 'experience': level}, host)
        return
    start, end = window or (None, datetime.now(timezone.utc))
    if start is not None and end - start <= MIN_WINDOW:
        yield params, first  # cannot be split further: its first DEPTH postings are read
        return
    middle = end - RECENT if start is None else start + (end - start) / 2
    for part in ((start, middle), (middle, end)):
        dates = {'date_to': _stamp(part[1]), **({'date_from': _stamp(part[0])} if part[0] else {})}
        yield from _reachable(api, {**params, **dates}, host, part)


def _stamp(at: datetime) -> str:
    return at.strftime('%Y-%m-%dT%H:%M:%S%z')


def fetch(api: Client, stored: dict[str, tuple] | None = None, unmatched: Counter | None = None,
          countries: tuple[str, ...] = ('KZ',), new_limit: int | None = None,
          deferred: Counter | None = None, partial: bool = False, reread: Collection[str] = (),
          clock: Callable[[], float] = time.monotonic) -> Iterator[dict]:
    """Search results of every country, each with the skills it needs: stored ones for postings seen before
    (`stored`: source_id -> (skills, nice skills[, countries that may apply])), otherwise the full posting is read.
    Titles no CareerFlow profession matches are counted in `unmatched` as (hh role, title) and skipped.

    At most `new_limit` postings are read in full per run (a first run over Russia meets tens of thousands); the
    rest are counted in `deferred` by country and read by the next runs, newest first. With `partial` they are still
    yielded, marked `_partial`, with skills from the search snippet: the counts stay whole while the texts are read.
    So are postings hh refuses to open; after MAX_REFUSED in a row the run stops opening postings.

    Stored postings in `reread` are read in full again, for REREAD_SECONDS at most and beside `new_limit`: their skills
    were found by older rules. One that cannot be read keeps its stored skills; with `partial` a later run tries again."""
    stored = stored or {}
    budget = new_limit
    refused = 0
    started = clock()
    for country in countries:
        for item in search(api, country):
            if item.get('archived'):
                continue
            if not profession_for_title(_title(item)):
                if unmatched is not None:
                    role = ((item.get('professional_roles') or [{}])[0]).get('name') or '?'
                    unmatched[(role, _title(item).lower())] += 1
                continue
            kept = None
            if item['id'] in stored:
                known = stored[item['id']]
                kept = {**item, '_skills': tuple(known[:2]), **({'_eligible': tuple(known[2])} if len(known) > 2 else {})}
                if item['id'] not in reread:
                    yield kept
                    continue
                kept['_partial'] = partial  # stored as still to be read
                if refused >= MAX_REFUSED or clock() - started > REREAD_SECONDS:
                    if deferred is not None:
                        deferred[country] += 1
                    yield kept
                    continue
            elif budget is not None and budget <= 0:
                if deferred is not None:
                    deferred[country] += 1
                if partial:
                    yield {**item, '_partial': True}
                continue
            if budget is not None and kept is None:
                budget -= 1
            try:
                detail = api.get(f'/vacancies/{item["id"]}', host=HOSTS[country])
            except httpx.HTTPError:
                if not partial and kept is None:
                    raise
                refused += 1
                if refused >= MAX_REFUSED:
                    budget = 0
                if deferred is not None:
                    deferred[country] += 1
                yield kept or {**item, '_partial': True}
                continue
            refused = 0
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
    elif item.get('_partial'):
        snippet = item.get('snippet') or {}
        skills = extract_skills(title, text_of(snippet.get('requirement')), text_of(snippet.get('responsibility')))
        skills, nice_skills = without_company_skills(tuple(skills), company), ()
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
    country = item.get('_country') or 'KZ'
    city = normalize_city((item.get('area') or {}).get('name'), country)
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
        location_country=None if remote else country,
        location_city=city,
        work_format=work_format,
        eligible_countries=_eligible(item, country, remote),
        skills_partial=bool(item.get('_partial')),
        seniority=seniority(title, (item.get('experience') or {}).get('id') or ''),
        experience=YEARS.get((item.get('experience') or {}).get('id') or ''),
        salary_min=_int(salary.get('from')),
        salary_max=_int(salary.get('to')),
        salary_currency=CURRENCIES.get(currency, currency)[:3] or None,
        # Older postings have no mode; hh's salary was monthly before modes existed.
        salary_period=PERIODS.get(mode or 'MONTH') if salary.get('from') or salary.get('to') else None,
        published_at=_date(item.get('published_at')),
    )


def _eligible(item: dict, country: str, remote: bool) -> tuple[str, ...]:
    """Countries whose residents may apply: the posting's own, and Kazakhstan for a remote posting elsewhere whose
    text says so. That is decided once, when the posting is read in full, and kept (`_eligible`) on later runs."""
    if country == 'KZ':
        return ('KZ',)
    if '_eligible' in item:
        return tuple(sorted(set(item['_eligible']) | {country}))
    if remote and open_to_kazakhstan(text_of(item.get('description'))):
        return tuple(sorted({country, 'KZ'}))
    return (country,)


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
