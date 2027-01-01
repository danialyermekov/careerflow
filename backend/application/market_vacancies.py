"""The open postings behind the market page's numbers, newest first, with the page's filters.

A posting is listed when it was seen on the latest collected day, like the "open now" count of the snapshot
(application/market_history.py), so the list and the count agree.
"""
import logging
import time
from collections import Counter
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta, timezone
from threading import Lock, Thread
from typing import TypeVar

from application.data_version import STALE_SECONDS
from application.employers import employer_key
from application.market_history import segment
from application.skill_pages import resolve_skill
from application.source_names import source_display
from application.vacancy_matches import ALMOST_MAX_MISSING, MIN_JOB_SKILLS, PUBLIC_FIELDS, known_skills, other_cities
from domain.languages import is_counted_as
from domain.postings import MARKET_CURRENCY, market_day, effective_work_format, eligibility, every_city, in_city, listed_at, normalize_city

T = TypeVar('T')
log = logging.getLogger(__name__)

CACHE_SECONDS = 600
MAX_CACHE_ENTRIES = 64
MAX_VIEWS = 300  # answers kept until the postings change, a few kilobytes each
SKILLS_SHOWN = 6
CURRENCY_TO_KZT: dict[str, float] = {'KZT': 1.0, 'USD': 500.0, 'EUR': 540.0, 'RUB': 5.0}
_ANNUAL_PERIODS = frozenset({'annual', 'year', 'yearly'})
_HOURLY_PERIODS = frozenset({'hour', 'hourly'})


def monthly_upper_kzt(row: dict) -> float | None:
    """Upper bound of a posting's salary converted to monthly KZT, matching CLI rates; None when unstated or hourly."""
    lo_raw = row.get('salary_min')
    hi_raw = row.get('salary_max')
    lo = float(lo_raw) if isinstance(lo_raw, (int, float)) and lo_raw > 0 else None
    hi = float(hi_raw) if isinstance(hi_raw, (int, float)) and hi_raw > 0 else None
    upper = hi if hi is not None else lo
    if upper is None:
        return None
    period = str(row.get('salary_period') or '').strip().lower()
    if period in _HOURLY_PERIODS:
        return None
    if period in _ANNUAL_PERIODS:
        upper /= 12.0
    currency = str(row.get('salary_currency') or '').strip().upper() or 'KZT'
    rate = CURRENCY_TO_KZT.get(currency)
    if rate is None:
        return None
    return upper * rate


def _exclude_terms(raw: str | None) -> list[str]:
    if not raw:
        return []
    seen: set[str] = set()
    terms: list[str] = []
    for part in str(raw).replace(';', ',').split(','):
        cleaned = part.strip().lower()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            terms.append(cleaned)
    return terms


def _matches_any_term(row: dict, terms: list[str]) -> bool:
    title = (row.get('title') or '').lower()
    company = (row.get('company') or '').lower()
    skills = [str(skill).lower() for skill in (row.get('skills') or [])]
    for term in terms:
        if term in title or term in company or any(term in skill for skill in skills):
            return True
    return False


TOP_MISSING = 30  # skills listed in a match's `top_missing`: as many as `careerflow roi` can show
# A profession or language, several of them, or None for the whole market.
Names = str | tuple[str, ...] | None
LOADING = Lock()  # one market list is read from the database at a time: Russia's holds about 20,000 postings


class MarketVacancies:
    def __init__(self, load: Callable[[str | None], list[dict]], country: str = 'KZ',
                 clock: Callable[[], float] = time.monotonic,
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                 version: Callable[[], object | None] | None = None) -> None:
        """`version` tells when the stored data changed (application.data_version). With it, a list older than
        CACHE_SECONDS is kept while the data is the same; when it changed, the old list is served while one thread
        reads the new one, for at most STALE_SECONDS: Russia's takes about ten seconds on the host. Without it, the list is read again."""
        self.load, self.country, self.clock, self.now, self.version = load, country, clock, now, version
        self._versions: dict[str | None, object | None] = {}
        self._refresh_lock = Lock()
        self._refreshing: set[str | None] = set()
        self._cache: dict[str | None, tuple[float, list[dict]]] = {}
        self._derived_lock = Lock()
        self._derived_source: list[dict] | None = None
        self._derived: dict[object, object] = {}

    def cached_view(self, key: object, build: Callable[[list[dict]], T]) -> T:
        """Cache a small aggregate derived from `open_postings(None)` until that snapshot refreshes."""
        rows = self.open_postings(None)
        with self._derived_lock:
            if self._derived_source is not rows:
                self._derived_source = rows
                self._derived.clear()
            if key in self._derived:
                return self._derived[key]  # type: ignore[return-value]
        value = build(rows)
        with self._derived_lock:
            if self._derived_source is rows:
                while len(self._derived) >= MAX_VIEWS:
                    del self._derived[next(iter(self._derived))]
                self._derived[key] = value
        return value

    def open_postings(self, profession: Names) -> list[dict]:
        """Postings seen on the latest collected day, newest first; cached for CACHE_SECONDS. For several names, the
        postings counted under any of them, each once."""
        if isinstance(profession, tuple):
            return [row for row in self.open_postings(None) if is_counted_as(row, profession)]
        cached = self._cached(profession)
        if cached is not None:
            return cached
        with LOADING:
            cached = self._cached(profession)
            return cached if cached is not None else self._read(profession)

    def updated(self, profession: Names) -> str | None:
        """The day the open postings were collected on; None when there are none. They all share it (see _read)."""
        rows = self.open_postings(profession)
        return market_day(rows[0]['last_seen_at']).isoformat() if rows else None

    def collected_at(self) -> datetime | None:
        """The moment of the collection the open postings are from: a later one brings what a visitor of now has not seen."""
        return max((_aware(row['last_seen_at']) for row in self.open_postings(None)), default=None)

    def _prune_cache(self, now: float) -> None:
        expired = [k for k, (stamp, _) in list(self._cache.items()) if now - stamp >= CACHE_SECONDS
                   and not (k is None and self.version)]  # the whole market is checked or replaced, not dropped
        for k in expired:
            self._cache.pop(k, None)
        while len(self._cache) >= MAX_CACHE_ENTRIES:
            victim = next((k for k in self._cache if k is not None), next(iter(self._cache)))
            del self._cache[victim]

    def _cached(self, profession: str | None) -> list[dict] | None:
        """The cached list, or the profession's part of the cached whole market, which shares its rows."""
        now = self.clock()
        for key in dict.fromkeys((profession, None)):
            cached = self._cache.get(key)
            if cached is None:
                continue
            current = now - cached[0] < CACHE_SECONDS
            if not current and key is not None and None in self._cache:
                self._cache.pop(key, None)  # taken again from the whole market below
                continue
            if not current and self._unchanged(key):
                with self._refresh_lock:
                    # While the version was read, another thread may have stored the new list: it must not be replaced.
                    cached = (now, self._cache.get(key, cached)[1])
                    self._cache[key] = cached
                current = True
            if not current and (self._too_old(cached[0], now) or not self._refresh_in_background(key)):
                self._cache.pop(key, None)
                continue
            if key == profession or profession is None:
                return cached[1]
            part = [row for row in cached[1] if is_counted_as(row, profession)]
            if current:
                with self._refresh_lock:
                    if self._cache.get(None) is cached:  # else the part is of a list that was just replaced
                        self._prune_cache(now)
                        self._cache[profession] = (cached[0], part)
                        self._versions[profession] = self._versions.get(None)
            return part
        return None

    def _unchanged(self, key: str | None) -> bool:
        version = self.version() if self.version else None
        return version is not None and version == self._versions.get(key)

    def _too_old(self, stamp: float, now: float) -> bool:
        """Changed so long ago that the old list would be a wrong answer. Not while the database cannot be read."""
        return now - stamp > STALE_SECONDS and self.version is not None and self.version() is not None

    def _refresh_in_background(self, key: str | None) -> bool:
        """Start reading `key` again unless a thread already does. False when the list has no known version."""
        if self.version is None or self._versions.get(key) is None:
            return False
        with self._refresh_lock:
            if key in self._refreshing:
                return True
            self._refreshing.add(key)

        def refresh() -> None:
            try:
                with LOADING:
                    self._read(key)
            except Exception:
                log.exception('Could not refresh the open postings of %s', self.country)
            finally:
                with self._refresh_lock:
                    self._refreshing.discard(key)

        Thread(target=refresh, name=f'postings-refresh-{self.country}', daemon=True).start()
        return True

    def _read(self, profession: str | None) -> list[dict]:
        version = self.version() if self.version else None  # before the rows, so a change in between is noticed
        rows = self.load(profession)
        latest = max((market_day(row['last_seen_at']) for row in rows), default=None)
        current = type(rows)(row for row in rows if market_day(row['last_seen_at']) == latest)  # stays marked as DistinctPostings
        current.sort(key=lambda row: row.get('published_at') or row['first_seen_at'], reverse=True)
        now = self.clock()
        with self._refresh_lock:  # the list and its version change together
            self._prune_cache(now)
            if profession is None:
                self._cache.clear()  # the parts were taken from the previous list
            self._cache[profession] = (now, current)
            self._versions[profession] = version
        return current

    def _filtered(
        self,
        profession: Names,
        place: str | None,
        level: str | None,
        q: str | None = None,
        has_salary: bool = False,
        source: str | None = None,
        city: str | None = None,
        work_format: str | None = None,
        published_after: datetime | None = None,
        eligibility_filter: str | None = None,
        fresh_days: int | None = None,
        exclude: str | None = None,
        min_salary: int | None = None,
        company: str | None = None,
        skill: str | None = None,
        seen_after: datetime | None = None,
        every_city_of_many: bool = False,
    ) -> list[dict]:
        rows = self.open_postings(profession)
        if city:  # first: the filters look at the job's posting in this city
            rows = in_city(rows, normalize_city(city, self.country) or city.strip().lower())
        elif every_city_of_many:
            rows = [posting for row in rows if row.get('elsewhere') for posting in every_city(row)]
        rows = segment(rows, self.country, profession, place, level)
        query = (q or '').strip().lower()
        if query:
            rows = [row for row in rows
                    if query in (row.get('title') or '').lower() or query in (row.get('company') or '').lower()]
        company_q = (company or '').strip().lower()
        if company_q:
            target_key = employer_key(company_q)
            rows = [
                row for row in rows
                if company_q in (row.get('company') or '').lower()
                or (target_key and employer_key(row.get('company')) == target_key)
            ]
        if skill:
            asked = resolve_skill(skill)
            rows = [row for row in rows if asked in (row.get('skills') or ())]
        if seen_after is not None:
            rows = [row for row in rows if listed_at(row) > seen_after]
        if has_salary:
            rows = [row for row in rows if _states_salary(row)]
        if source:
            rows = [row for row in rows if row.get('source') == source]
        if work_format:
            rows = [row for row in rows if effective_work_format(row) == work_format]
        if eligibility_filter:
            rows = [row for row in rows if eligibility(row, self.country) == eligibility_filter]
        if fresh_days is not None:
            cutoff = _aware(self.now()) - timedelta(days=fresh_days)
            rows = [row for row in rows if _aware(row.get('published_at') or row['first_seen_at']) >= cutoff]
        if published_after is not None:
            cutoff = published_after if published_after.tzinfo else published_after.replace(tzinfo=timezone.utc)
            rows = [row for row in rows if _aware(row.get('published_at') or row['first_seen_at']) > cutoff]
        terms = _exclude_terms(exclude)
        if terms:
            rows = [row for row in rows if not _matches_any_term(row, terms)]
        if min_salary is not None:
            # The threshold is in the market's currency (tenge for Kazakhstan, roubles for Russia).
            threshold = min_salary * CURRENCY_TO_KZT[MARKET_CURRENCY.get(self.country, 'KZT')]
            rows = [row for row in rows if (val := monthly_upper_kzt(row)) is not None and val >= threshold]
        return rows

    def cities(self, profession: Names, place: str | None, level: str | None, **filters) -> list[dict]:
        """Cities of the postings matching every filter but the city, most vacancies first: the city picker's
        options, so it never offers a city with nothing to show. A job open in several is asked for its posting in each,
        as the list does once the city is chosen."""
        single = (row for row in self._filtered(profession, place, level, **filters) if not row.get('elsewhere'))
        return _count_cities([*single, *self._filtered(profession, place, level, **filters, every_city_of_many=True)])

    def companies(
        self,
        profession: str | None = None,
        place: str | None = None,
        level: str | None = None,
        city: str | None = None,
        work_format: str | None = None,
        source: str | None = None,
        eligibility_filter: str | None = None,
        limit: int = 20,
        skill: str | None = None,
    ) -> list[dict]:
        """Top hiring companies matching the given filters, with normalized names, salary count, top 3 skills, sources and their sites."""
        def build(_: list[dict]) -> list[dict]:
            return aggregate_companies(self._filtered(
                profession, place, level,
                city=city, work_format=work_format, source=source, eligibility_filter=eligibility_filter, skill=skill,
            ), limit=limit, country=self.country)

        key = ('companies', profession, place, level, city, work_format, source, eligibility_filter, limit, skill)
        return self.cached_view(key, build)

    def count_saved_search(self, filters: dict, since: datetime | None = None) -> tuple[int, int]:
        """Return (open_count, new_count) for a saved search using the cached open postings."""
        published_after = filters.get('published_after')
        if isinstance(published_after, str):  # filters are stored as JSON, which has no datetime
            published_after = datetime.fromisoformat(published_after)
        rows = self._filtered(
            filters.get('profession'),
            filters.get('place'),
            filters.get('level'),
            q=filters.get('q'),
            has_salary=bool(filters.get('has_salary')),
            source=filters.get('source'),
            city=filters.get('city'),
            work_format=filters.get('work_format'),
            published_after=published_after,
            eligibility_filter=filters.get('eligibility'),
            fresh_days=filters.get('fresh_days'),
            exclude=filters.get('exclude'),
            min_salary=filters.get('min_salary'),
            skill=filters.get('skill'),
        )
        if since is None:
            return len(rows), 0
        cutoff = _aware(since)
        new_count = sum(1 for row in rows if listed_at(row) > cutoff)
        return len(rows), new_count

    def get(
        self,
        profession: Names,
        place: str | None,
        level: str | None,
        offset: int,
        limit: int,
        q: str | None = None,
        has_salary: bool = False,
        source: str | None = None,
        city: str | None = None,
        work_format: str | None = None,
        published_after: datetime | None = None,
        eligibility_filter: str | None = None,
        fresh_days: int | None = None,
        exclude: str | None = None,
        min_salary: int | None = None,
        sort: str = 'newest',
        new_since: datetime | None = None,
        company: str | None = None,
        skill: str | None = None,
        only_new: bool = False,
    ) -> dict:
        def build(_: list[dict] | None = None) -> dict:
            return self._list(
                profession, place, level, offset, limit, q=q, has_salary=has_salary, source=source, city=city,
                work_format=work_format, published_after=published_after, eligibility_filter=eligibility_filter,
                fresh_days=fresh_days, exclude=exclude, min_salary=min_salary, sort=sort, new_since=new_since,
                company=company, skill=skill, only_new=only_new)

        # The first page of a list picked with the page's menus is the same for everyone. Typed words are rarely
        # repeated, and dates make the answer depend on the hour. A view needs the whole market in memory; before it is
        # there, one profession is read faster.
        if None not in self._cache or offset or q or company or exclude or min_salary is not None or fresh_days is not None or published_after or new_since:
            return build()
        return self.cached_view(('list', profession, place, level, limit, has_salary, source, city, work_format,
                                 eligibility_filter, sort, skill), build)

    def _list(self, profession: Names, place: str | None, level: str | None, offset: int, limit: int, *,
              has_salary: bool, city: str | None, sort: str, new_since: datetime | None, only_new: bool = False, **filters) -> dict:
        new_cutoff = _aware(new_since) if new_since is not None else None
        filters['seen_after'] = new_cutoff if only_new else None
        rows = self._filtered(profession, place, level, has_salary=has_salary, city=city, **filters)
        if sort == 'salary':
            rows = sorted(rows, key=_salary_sort_key)
        page = rows[offset:offset + limit]
        cities = self.cities(profession, place, level, has_salary=has_salary, **filters)
        return {'updated': self.updated(profession), 'total': len(rows), **_facts(rows, self.country), 'offset': offset, 'cities': cities, 'items': [
            {**{field: row.get(field) for field in PUBLIC_FIELDS}, **other_cities(row),
             'work_format': effective_work_format(row),
             'eligibility': eligibility(row, self.country),
             'experience': row.get('experience'),
             'profession': row['profession'],
             'skills': list(dict.fromkeys(row.get('skills') or []))[:SKILLS_SHOWN],
             'published_at': _iso(row.get('published_at') or row['first_seen_at']),
             **({'is_new': listed_at(row) > new_cutoff} if new_cutoff is not None else {})} for row in page]}

    def match(
        self,
        skills: Iterable[str],
        profession: Names,
        place: str | None,
        level: str | None,
        offset: int,
        limit: int,
        q: str | None = None,
        has_salary: bool = False,
        source: str | None = None,
        bucket: str = 'all',
        city: str | None = None,
        work_format: str | None = None,
        published_after: datetime | None = None,
        eligibility_filter: str | None = None,
        fresh_days: int | None = None,
        exclude: str | None = None,
        min_salary: int | None = None,
        sort: str | None = None,
        missing_max: int | None = None,
        new_since: datetime | None = None,
        company: str | None = None,
        unlocked_by: set[str] | None = None,
        skill: str | None = None,
        only_new: bool = False,
    ) -> dict:
        """`unlocked_by`, canonical names among `skills`, leaves in `items` only the postings that miss more than
        `missing_max` skills, or match none, without them; `total` and `counts` stay those of all `skills`."""
        new_cutoff = _aware(new_since) if new_since is not None else None
        seen_after = new_cutoff if only_new else None
        rows = self._filtered(
            profession, place, level, q=q, has_salary=has_salary, source=source,
            city=city, work_format=work_format, published_after=published_after,
            eligibility_filter=eligibility_filter, fresh_days=fresh_days,
            exclude=exclude, min_salary=min_salary, company=company, skill=skill, seen_after=seen_after,
        )
        known = known_skills(skills)
        # Only compute lightweight counts during the full scan; materialize skill lists for the returned page.
        scored: list[tuple[dict, int, int, bool]] = []
        counts = {'all': len(rows), 'exact': 0, 'one': 0, 'almost': 0, 'matched': 0}
        # Over every close posting the filters keep, whatever bucket or page is asked for: how many lack the skill,
        # how many lack only it, and how many lack it and one more (learning it leaves one missing skill).
        lacking: Counter = Counter()
        only_lacking: Counter = Counter()
        one_of_two: Counter = Counter()
        for row in rows:
            unique = dict.fromkeys(row.get('skills') or ())
            missing = [skill for skill in unique if skill not in known]
            total_skills, gap = len(unique), len(missing)
            matched_count = total_skills - gap
            matchable = total_skills >= MIN_JOB_SKILLS
            if matchable:
                # Also of postings with none of the skills yet: it answers what to learn, not where to apply.
                if 0 < gap <= ALMOST_MAX_MISSING:
                    lacking.update(missing)
                    if gap == 1:
                        only_lacking.update(missing)
                    elif gap == 2:
                        one_of_two.update(missing)
                if gap == 0:
                    counts['exact'] += 1
                    counts['matched'] += 1
                elif gap == 1:
                    counts['one'] += 1
                    counts['matched'] += 1
                elif gap <= ALMOST_MAX_MISSING and matched_count:
                    counts['almost'] += 1
                    counts['matched'] += 1
            scored.append((row, matched_count, gap, matchable))

        # Two missing skills of two is not a close job but one that shares nothing with the person.
        fitting = [entry for entry in scored if entry[3] and entry[1]]
        if bucket == 'exact':
            selected = [entry for entry in fitting if entry[2] == 0]
        elif bucket == 'one':
            selected = [entry for entry in fitting if entry[2] == 1]
        elif bucket == 'almost':
            selected = [entry for entry in fitting if 2 <= entry[2] <= ALMOST_MAX_MISSING]
        elif bucket == 'matched':
            selected = [entry for entry in fitting if entry[2] <= ALMOST_MAX_MISSING]
        else:
            selected = scored

        if missing_max is not None:
            selected = [entry for entry in selected if entry[3] and entry[1] and entry[2] <= missing_max]
        total, facts = len(selected), _facts((entry[0] for entry in selected), self.country)
        if unlocked_by is not None and missing_max is not None:
            tried = frozenset(unlocked_by)

            def unlocked(entry: tuple[dict, int, int, bool]) -> bool:
                gained = len(tried.intersection(entry[0].get('skills') or ()))
                return entry[2] + gained > missing_max or 0 < gained == entry[1]  # without them, too far or nothing in common

            selected = [entry for entry in selected if unlocked(entry)]

        effective_sort = sort if sort is not None else ('fit' if bucket != 'all' else 'newest')
        # The rows come newest first and sorting keeps the order of equals, so the newer of two goes first.
        if effective_sort == 'fit':
            selected = sorted(selected, key=lambda entry: (
                not entry[3],
                entry[2],
                -entry[1],
            ))
        elif effective_sort == 'salary':
            selected = sorted(selected, key=lambda entry: _salary_sort_key(entry[0]))

        page = selected[offset:offset + limit]
        cities = self.cities(
            profession, place, level, q=q, has_salary=has_salary, source=source,
            work_format=work_format, published_after=published_after,
            eligibility_filter=eligibility_filter, fresh_days=fresh_days,
            exclude=exclude, min_salary=min_salary, company=company, skill=skill, seen_after=seen_after,
        )
        items = []
        for row, _, _, matchable in page:
            job_skills = list(dict.fromkeys(row.get('skills') or ()))
            matched = [skill for skill in job_skills if skill in known]
            missing = [skill for skill in job_skills if skill not in known]
            nice = [skill for skill in dict.fromkeys(row.get('nice_skills') or ())
                    if skill not in job_skills and skill not in known]
            items.append({
                **{field: row.get(field) for field in PUBLIC_FIELDS}, **other_cities(row),
                'work_format': effective_work_format(row),
                'eligibility': eligibility(row, self.country),
                'experience': row.get('experience'),
                'profession': row['profession'],
                'skills': job_skills[:SKILLS_SHOWN],
                'matched_skills': matched,
                'missing_skills': missing,
                'nice_skills': nice,
                'matchable': matchable,
                'published_at': _iso(row.get('published_at') or row['first_seen_at']),
                **({'is_new': listed_at(row) > new_cutoff} if new_cutoff is not None else {}),
            })
        return {
            'updated': self.updated(profession),
            'total': total,
            **facts,
            'offset': offset,
            'counts': counts,
            'top_missing': [{'skill': skill, 'count': count, 'only_missing': only_lacking[skill],
                             'one_of_two': one_of_two[skill]}
                            for skill, count in sorted(lacking.items(), key=lambda pair: (-pair[1], pair[0]))[:TOP_MISSING]],
            'cities': cities,
            'items': items,
        }


def _states_salary(row: dict) -> bool:
    return (row.get('salary_min') or 0) > 0 or (row.get('salary_max') or 0) > 0


def _facts(rows: Iterable[dict], country: str) -> dict:
    """Sources and stated salaries of everything `total` counts, not of the returned page. `with_salary` agrees with
    the has_salary filter, so it includes hourly pay; /market/salaries counts only monthly and annual pay. `no_city`: jobs that
    name no city, which cannot be told from `cities`, where a job open in several is in each."""
    sources: Counter = Counter()
    sites: Counter = Counter()  # the same by the site of the link: hh.kz and hh.ru are one source
    with_salary = no_city = 0
    for row in rows:
        sources[row.get('source') or 'unknown'] += 1
        sites[source_display(row.get('source'), row.get('url'), country)] += 1
        with_salary += _states_salary(row)
        no_city += not any(posting.get('location_city') for posting in every_city(row))
    return {'sources': dict(sources.most_common()), 'sites': dict(sites.most_common()), 'with_salary': with_salary, 'no_city': no_city}


def _count_cities(rows: Iterable[dict]) -> list[dict]:
    counts = Counter(row.get('location_city') for row in rows)
    counts.pop(None, None)
    counts.pop('', None)
    return [{'city': city, 'count': count} for city, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))]


def aggregate_companies(rows: Iterable[dict], limit: int = 20, min_open: int = 1, country: str = 'KZ') -> list[dict]:
    """Group postings by normalized company name and return open count, with_salary, top 3 skills, sources and `sites`:
    the sources as people see them, hh.kz and hh.ru apart (application.source_names)."""
    groups: dict[str, dict] = {}
    for row in rows:
        raw = ' '.join(str(row.get('company') or '').split())
        if not raw:
            continue
        key = employer_key(raw) or raw.lower()
        group = groups.setdefault(key, {
            'names': Counter(),
            'open': 0,
            'with_salary': 0,
            'skills': Counter(),
            'sources': set(),
            'sites': set(),
        })
        group['names'][raw] += 1
        group['open'] += 1
        if (row.get('salary_min') or 0) > 0 or (row.get('salary_max') or 0) > 0:
            group['with_salary'] += 1
        for skill in set(row.get('skills') or []):
            if skill:
                group['skills'][skill] += 1
        src = row.get('source')
        if src:
            group['sources'].add(src)
            group['sites'].add(source_display(src, row.get('url'), country))

    items: list[dict] = []
    for group in groups.values():
        if group['open'] < min_open:
            continue
        display = min(group['names'].items(), key=lambda pair: (-pair[1], len(pair[0]), pair[0].lower()))[0]
        top_skills = [skill for skill, _ in sorted(group['skills'].items(), key=lambda pair: (-pair[1], pair[0]))[:3]]
        items.append({
            'company': display,
            'open': group['open'],
            'with_salary': group['with_salary'],
            'top_skills': top_skills,
            'sources': sorted(group['sources']),
            'sites': sorted(group['sites']),
        })
    items.sort(key=lambda item: (-item['open'], -item['with_salary'], item['company'].lower()))
    return items[:limit]


def _salary_sort_key(row: dict) -> tuple[bool, float, float]:
    val = monthly_upper_kzt(row)
    return (val is None, -(val or 0.0), -_timestamp(row.get('published_at') or row['first_seen_at']))


def _aware(value: datetime | None) -> datetime:
    if not isinstance(value, datetime):
        return datetime.min.replace(tzinfo=timezone.utc)
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _timestamp(value: datetime | None) -> float:
    return value.timestamp() if isinstance(value, datetime) else 0.0


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None
