"""freehire.me job aggregator (https://freehire.me), searched per candidate country.

Public JSON API, no key. The maintainer allowed CareerFlow to use and show its postings (email reply,
December 2026). We link every posting to its freehire page and credit freehire as the source; the
`/api/v1/go/` redirect is disallowed for robots, so it is not used.

Only the `is_tech=tech` facet is collected: it held about 96% of the postings our title rules accept
(sample of 500 Kazakhstan jobs, December 2026) at a third of the requests, about 60 a run, one second
apart. Postings freehire itself took from Himalayas or Remote OK are skipped, because those sources
are collected directly.
"""
import re
import time
from collections.abc import Collection, Iterator
from datetime import datetime
from hashlib import sha256

import httpx

from application.vacancy_import import text_of
from domain.postings import CITY_ALIASES, RU_CITY_ALIASES, normalize_city
from ingestion.classify import SKILL_PATTERNS, extract_skill_sections, extract_skills, profession_for_title, stated_level
from ingestion.eligibility import title_names_elsewhere
from ingestion.record import Vacancy

NAME = 'freehire'
SEARCH_URL = 'https://freehire.me/api/v1/agent/jobs/search'
FACETS_URL = 'https://freehire.me/api/v1/jobs/facets'
JOB_URL = 'https://freehire.me/jobs/{slug}'
PAGE = 100  # the API's maximum
MAX_PAGES = 20  # per category; Kazakhstan's largest had ~520 tech jobs in December 2026 (~3,800 in 59 pages overall)
COLLECTED_DIRECTLY = {'himalayas', 'remoteok'}
MAX_ID = 200  # vacancies.source_id
SENIORITY = {'intern': 'Intern', 'junior': 'Entry-level', 'middle': 'Mid-level', 'senior': 'Senior',
             'lead': 'Senior', 'staff': 'Senior', 'principal': 'Senior'}
PERIODS = {'year': 'annual', 'yearly': 'annual', 'annual': 'annual', 'month': 'month', 'monthly': 'month',
           'hour': 'hour', 'hourly': 'hour'}


def fetch(client: httpx.Client, country: str, pause: float = 1.0, skip_sources: Collection[str] = ()) -> Iterator[dict]:
    """Every open tech posting freehire lists for `country`, worldwide remote ones included.

    Paging one long result list repeats and skips postings (many share a timestamp, so their order
    shifts between requests), so the list is read one category at a time, each well under a page
    limit's reach; the facet counts say how many pages each needs. A category beyond that reach (Russia's
    largest hold over 3,000) is read one upstream source at a time; `skip_sources` are not read at all.
    """
    params = {'countries': country, 'is_tech': 'tech'}
    categories = _get(client, FACETS_URL, params).json()['data']['facets'].get('category') or {}
    seen: set[str] = set()
    searches: list[tuple[dict, int]] = []
    for category, count in sorted(categories.items()):
        if int(count) <= MAX_PAGES * PAGE:
            searches.append(({'category': category}, int(count)))
            continue
        by_source = _get(client, FACETS_URL, {**params, 'category': category}).json()['data']['facets'].get('source') or {}
        searches += [({'category': category, 'source': source}, int(found)) for source, found in sorted(by_source.items())
                     if source not in skip_sources]
    for narrowed, count in searches:
        for page in range(min(MAX_PAGES, -(-count // PAGE))):
            jobs = _get(client, SEARCH_URL, {**params, **narrowed, 'limit': PAGE, 'offset': page * PAGE,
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
    city = _extract_city(job, str(searched or 'KZ'))
    description = text_of(job.get('description')) or None
    open_to = open_to_searched(job, description or '', str(searched)) if searched and not (remote and title_names_elsewhere(title)) else 'no'
    skills, nice_skills = extract_skill_sections(title, job.get('description'), company=job.get('company'))
    if len(skills) < 2:
        # Short postings (Telegram channels, some hh.ru ads) say little; freehire's own tags fill in.
        tagged = tuple(skill for skill in _canonical(job.get('skills') or []) if skill not in skills)
        skills, nice_skills = skills + tagged, tuple(skill for skill in nice_skills if skill not in tagged)
    seniority = enrichment.get('seniority') or job.get('experience_level')
    return Vacancy(
        source=NAME,
        source_id=_source_id(slug),
        title=title,
        company=job.get('company') or None,
        url=JOB_URL.format(slug=slug),
        profession=profession,
        skills=skills,
        nice_skills=nice_skills,
        is_remote=remote,
        worldwide=open_to == 'anywhere',
        location_country=countries[0] if not remote and len(countries) == 1 and open_to != 'no' else None,
        location_city=city,
        work_format=work_format,
        eligible_countries=(str(searched),) if open_to == 'listed' else (),
        seniority=stated_level(title, SENIORITY.get(str(seniority).lower())),
        salary_min=_int(enrichment.get('salary_min')),
        salary_max=_int(enrichment.get('salary_max')),
        salary_currency=(enrichment.get('salary_currency') or '').upper()[:3] or None,
        salary_period=PERIODS.get(str(enrichment.get('salary_period') or '').lower()),
        published_at=_date(job.get('posted_at')),
    )


def _source_id(slug: str) -> str:
    """The slug, or its start and a hash when it does not fit the column: Russian state postings (trudvsem) carry
    the employer's full name and run past 400 characters. The same slug always gives the same id."""
    if len(slug) <= MAX_ID:
        return slug
    digest = sha256(slug.encode()).hexdigest()[:32]
    return f'{slug[:MAX_ID - len(digest) - 1]}-{digest}'


# freehire answers a country search with every posting whose region covers the country: a remote job "in India" or
# "Warsaw, Poland" comes back for Kazakhstan because freehire expands APAC, CIS or EMEA into dozens of countries.
# The posting's own location text and its wording are what say who may apply (sample of 408 postings, December
# 2026: about a third named only other places), so they decide; an empty or generic location keeps freehire's word.
# City names count only as whole words ("Oral" is in "Doral", "Ufa" in "Manufacturing"), and two of them are also plain
# English words, which mean the city in a location but not in a description ("oral communication", "a perm role").
# Vladimir and Kirov are people there.
PLAIN_WORDS = {'oral', 'perm', 'vladimir', 'владимир', 'kirov', 'киров'}


def _places(words: str, aliases: dict[str, str], in_text: bool = False) -> re.Pattern[str]:
    cities = (re.escape(alias) for alias in aliases if not (in_text and alias in PLAIN_WORDS))
    return re.compile(rf'{words}|\b(?:{"|".join(cities)})\b', re.I)


_KZ_WORDS = r'kazakh|казах|қазақ|\bkz\b|central asia|центральн\w* ази|\bcis\b|\bснг\b'
_RU_WORDS = r'\brussia|росси|\bрф\b|\bru\b|\bcis\b|\bснг\b'
# Where each searched country's candidates are: in a location, and in a description's text.
PLACES = {'KZ': _places(_KZ_WORDS, CITY_ALIASES), 'RU': _places(_RU_WORDS, RU_CITY_ALIASES)}
PLACES_IN_TEXT = {'KZ': _places(_KZ_WORDS, CITY_ALIASES, True), 'RU': _places(_RU_WORDS, RU_CITY_ALIASES, True)}
EVERYWHERE = re.compile(r'\b(?:anywhere|worldwide|global(?:ly)?)\b|по всему миру|из любой страны', re.I)
# Words that say nothing about who may apply, and regions wide enough to include Kazakhstan.
GENERIC_LOCATION = re.compile(r'(?:\(?\s*(?:fully\s+|100%\s+)?remote(?:\s+job)?\s*\)?|home\s?office|wfh|удал[её]нн?о|'
                              r'удал[её]нная работа|emea|asia|europe,? middle east,? (?:and|&) africa|xx)', re.I)
AVAILABLE_FROM = re.compile(r'offer is available from:\s*([^\n.]+)', re.I)
ELSEWHERE_ONLY = re.compile(r"""
    (?:must|should|need\s+to|required\s+to|have\s+to)\s+(?:be\s+)?(?:currently\s+)?
        (?:located|based|resid(?:e|ing)|living)\s+(?:in|within)\s+(?:the\s+)?[A-Z]
  | (?:open|available|limited)\s+(?:only\s+)?to\s+(?:candidates|applicants|residents)\s+(?:currently\s+)?
        (?:residing|based|located|living)\s+in\s+(?:the\s+)?[A-Z]
  | \b(?:US|U\.S\.|USA|UK|EU|LATAM|India|Canada|Brazil|Philippines|Pakistan|Germany|Poland)[-\s]only\b
  | only\s+(?:candidates|applicants|residents)\s+(?:from|in|based\s+in|located\s+in)\s+(?:the\s+)?[A-Z]
  | authori[sz]ed\s+to\s+work\s+in\s+(?:the\s+)?(?:US|U\.S\.|United\s+States|UK|United\s+Kingdom|EU|Canada|Australia|India)\b
  | \b[A-Z][a-z]+(?:\s[A-Z][a-z]+)?-based\s+(?:senior\s+|junior\s+)?(?:candidates|engineers?|developers?|applicants)\b
  | must\s+be\s+an?\s+[A-Z][a-z]+\s+citizen
""", re.X)


def open_to_searched(job: dict, description: str, country: str = 'KZ') -> str:
    """Whether a posting freehire returned for a country search is open there: 'anywhere' (every country),
    'listed' (the country, one of its cities or its region is named, or nothing says otherwise) or 'no'.

    Where the posting says where it is "available from" (Jobgether's wording) that list is read, else the location.
    A place list that names only other places, or wording that limits the job to another country, means 'no'."""
    stated = AVAILABLE_FROM.search(description)
    raw = stated.group(1) if stated else str(job.get('location') or '')
    places = [' '.join(part.split()) for part in re.split(r'[,;|/]|\s-\s', raw)]
    everywhere = any(EVERYWHERE.fullmatch(place) for place in places)
    specific = [place for place in places if place and not GENERIC_LOCATION.fullmatch(place)
                and not EVERYWHERE.fullmatch(place)]
    ours, ours_in_text = PLACES.get(country, PLACES['KZ']), PLACES_IN_TEXT.get(country, PLACES_IN_TEXT['KZ'])
    if specific and not any(ours.search(place) for place in specific):
        return 'no'
    restriction = ELSEWHERE_ONLY.search(description)
    if restriction and not ours_in_text.search(description[max(0, restriction.start() - 200):restriction.end() + 200]):
        return 'no'
    return 'anywhere' if everywhere and not specific else 'listed'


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


def _extract_city(job: dict, country: str = 'KZ') -> str | None:
    """Pick the first recognized city of `country` from `cities` or `location`."""
    for entry in job.get('cities') or []:
        city = normalize_city(str(entry), country)
        if city:
            return city
    for part in str(job.get('location') or '').split(','):
        city = normalize_city(part, country)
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
