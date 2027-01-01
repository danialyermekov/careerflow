"""The market page: daily history of open vacancies, per profession and per required skill.

The history comes from `vacancy_days` (written by the collector each morning). Days before the table
existed are reconstructed from stored vacancies and flagged, because they undercount vacancies already
purged. A profession's or skill's change compares the last day with the first comparable day of the window
(`compared_from`): the first counted day, or the day a new source was first collected if that is later, since
a source joining (hh.kz on 16 December 2026) adds postings without the market growing. The
snapshot splits today's open vacancies by place (in the country or remote) and by source, from the
vacancies table itself. Results are cached in the process: the data changes once a day.

Filtered views (only postings located in the country or only remote ones, only postings open to juniors) are
counted from the stored postings themselves with the same daily rule as `vacancy_days`. hh's postings are deleted as
soon as they close, so only the last day is exact; for the earlier ones the collector keeps the daily totals of each
filter (SEGMENTS, in `market_breakdown_daily`), and days without them are flagged as reconstructed.
"""
import logging
import time
from collections import defaultdict
from collections.abc import Callable
from datetime import date, timedelta
from threading import BoundedSemaphore, Lock, Thread, Timer

from application.data_version import STALE_SECONDS
from core.errors import ServiceError
from domain.languages import LANGUAGES, is_counted_as
from domain.postings import (
    STALE_AFTER, VACANCY_LEVELS, distinct_postings, is_fresh, listed_at, market_day, matches_level, posted_at,
    posting_key,
)
from ingestion.classify import RULES_CHANGES
from ingestion.history import TOTAL

log = logging.getLogger(__name__)

SKILLS_TOP = 15
MISSING_DAYS_SHARE = 0.1  # of a period: a night without a collection must not switch the change over a month off
SKILL_MIN_SHARE = 0.02  # skills in fewer open vacancies than this are left out of the skill table
CACHE_SECONDS = 1800
MAX_CACHE_ENTRIES = 128
# The market page asks for the history and the skill history of one filter together. Their shared counts are kept just
# long enough for the second request, and few at a time: each holds a row per skill and day.
COUNTS_SECONDS = 120
MAX_COUNTS = 4


PLACES = ('country', 'remote')
LEVELS = VACANCY_LEVELS
# The filtered views whose daily numbers the collector keeps (ingestion.analytics); a place and a level together are not kept.
SEGMENTS: tuple[tuple[str | None, str | None], ...] = (*((place, None) for place in PLACES), *((None, level) for level in LEVELS))


def segment_name(place: str | None, level: str | None) -> str:
    return f'place:{place}' if place else f'level:{level}'


def in_segment(row: dict, country: str, place: str | None, level: str | None) -> bool:
    return ((place is None or (row['location_country'] == country) == (place == 'country'))
            and (level is None or matches_level(row, level)))


def segment(rows: list[dict], country: str, profession: str | tuple[str, ...] | None, place: str | None, level: str | None) -> list[dict]:
    """Postings of one profession or language (or all), place and level; None keeps every posting for that filter."""
    return [row for row in rows
            if (profession is None or is_counted_as(row, profession)) and in_segment(row, country, place, level)]


def counted_tables(rows: list[dict], country: str, since: date, today: date,
                   keep: Callable[[dict], bool] = lambda row: True) -> tuple[list[dict], list[dict], dict]:
    """The (totals, skills, snapshot) that `list_market` reads from `vacancy_days`, counted from postings.

    `keep` picks what the filter lets through, after the copies of a posting are merged: which copy stands for them
    must not depend on the filter, or the chart shows more than the list under it. Only the last day is whole: hh postings are deleted as soon as they close, so an earlier day misses those that have
    closed since, and growth measured from it would be made up. Such days are marked `reconstructed`."""
    if not rows:
        return [], [], _snapshot(rows, country, today, keep)

    parsed_days: list[tuple[date, date, date, dict]] = []
    max_seen: date | None = None
    for row in rows:
        first_day = market_day(row['first_seen_at'])
        seen_day = market_day(row['last_seen_at'])
        posted_day = market_day(posted_at(row))
        if max_seen is None or seen_day > max_seen:
            max_seen = seen_day
        parsed_days.append((first_day, seen_day, posted_day, row))

    last_day = min(max_seen, today) if max_seen is not None else today
    if since > last_day:
        return [], [], _snapshot(rows, country, last_day, keep)

    num_days = (last_day - since).days + 1
    days = [since + timedelta(days=offset) for offset in range(num_days)]

    prof_open_diff: dict[str, list[int]] = {}
    prof_new: dict[str, list[int]] = {}
    skill_open_diff: dict[str, list[int]] = {}

    def add_span(profession: str, unique_skills: tuple[str, ...], start_i: int, end_i: int, first_i: int) -> None:
        p_diff = prof_open_diff.get(profession)
        if p_diff is None:
            p_diff = [0] * (num_days + 1)
            prof_open_diff[profession] = p_diff
        p_diff[start_i] += 1
        p_diff[end_i + 1] -= 1
        if start_i <= first_i <= end_i:
            p_new = prof_new.get(profession)
            if p_new is None:
                p_new = [0] * num_days
                prof_new[profession] = p_new
            p_new[first_i] += 1
        for skill in unique_skills:
            if skill == TOTAL:
                p_diff[start_i] += 1
                p_diff[end_i + 1] -= 1
                if start_i <= first_i <= end_i:
                    p_new = prof_new.get(profession)
                    if p_new is None:
                        p_new = [0] * num_days
                        prof_new[profession] = p_new
                    p_new[first_i] += 1
            else:
                s_diff = skill_open_diff.get(skill)
                if s_diff is None:
                    s_diff = [0] * (num_days + 1)
                    skill_open_diff[skill] = s_diff
                s_diff[start_i] += 1
                s_diff[end_i + 1] -= 1

    # Group rows by dedup key; unique keys (~97% of postings) apply in O(1) via difference arrays.
    # Duplicate keys resolve the most-recently-published copy per day identically to distinct_postings.
    groups: dict[tuple[str, str, str], list[tuple[int, int, int, object, str, tuple[str, ...], dict]]] = {}
    for first_day, seen_day, posted_day, row in parsed_days:
        start_day = first_day if first_day > since else since
        end_day = seen_day if seen_day < last_day else last_day
        expiry_day = posted_day + STALE_AFTER
        if expiry_day < end_day:
            end_day = expiry_day
        if start_day > end_day:
            continue
        start_i = (start_day - since).days
        end_i = (end_day - since).days
        first_i = (first_day - since).days
        profession = row['profession']
        unique_skills = tuple(dict.fromkeys(row['skills'] or ()))
        key = posting_key(row)
        if not key[1]:
            if keep(row):
                add_span(profession, unique_skills, start_i, end_i, first_i)
        else:
            pub = row.get('published_at') or row['first_seen_at']
            groups.setdefault(key, []).append((start_i, end_i, first_i, pub, profession, unique_skills, row))

    for items in groups.values():
        if len(items) == 1:
            start_i, end_i, first_i, _, profession, unique_skills, row = items[0]
            if keep(row):
                add_span(profession, unique_skills, start_i, end_i, first_i)
            continue
        g_start = min(item[0] for item in items)
        g_end = max(item[1] for item in items)
        for day_i in range(g_start, g_end + 1):
            active = [item for item in items if item[0] <= day_i <= item[1]]
            if not active:
                continue
            best = active[0]
            for item in active[1:]:
                if item[3] > best[3]:  # type: ignore[operator]
                    best = item
            if keep(best[6]):
                city = best[6].get('location_city')
                listed_i = min(
                    (market_day(listed_at(item[6])) - since).days
                    for item in active if item[6].get('location_city') == city
                )
                add_span(best[4], best[5], day_i, day_i, listed_i)

    totals: list[dict] = []
    for profession, p_diff in prof_open_diff.items():
        p_new = prof_new.get(profession)
        running = 0
        for day_i, day in enumerate(days):
            running += p_diff[day_i]
            if running:
                totals.append({
                    'day': day,
                    'profession': profession,
                    'open_vacancies': running,
                    'new_vacancies': p_new[day_i] if p_new is not None else 0,
                    'reconstructed': day < last_day,
                })

    skill_rows: list[dict] = []
    for skill, s_diff in skill_open_diff.items():
        running = 0
        for day_i, day in enumerate(days):
            running += s_diff[day_i]
            if running:
                skill_rows.append({'day': day, 'skill': skill, 'open_vacancies': running})

    return totals, skill_rows, _snapshot(rows, country, last_day, keep)


def _as_one(totals: list[dict], language: str) -> list[dict]:
    """A language's daily totals under its own name: its postings belong to several professions."""
    days: dict[date, dict] = {}
    for row in totals:
        day = days.setdefault(row['day'], {**row, 'profession': language, 'open_vacancies': 0, 'new_vacancies': 0})
        day['open_vacancies'] += row['open_vacancies']
        day['new_vacancies'] += row['new_vacancies']
    return list(days.values())


def _snapshot(rows: list[dict], country: str, day: date, keep: Callable[[dict], bool] = lambda row: True) -> dict:
    snapshot: dict = {'open': 0, 'country': 0, 'remote': 0, 'sources': {}}
    if not rows:
        return snapshot
    latest = max(row['last_seen_at'] for row in rows if market_day(row['last_seen_at']) <= day)
    current = [row for row in rows if market_day(row['last_seen_at']) == day and is_fresh(row, latest)]
    for row in distinct_postings(current):
        if not keep(row):
            continue
        snapshot['open'] += 1
        snapshot['country' if row['location_country'] == country else 'remote'] += 1
        snapshot['sources'][row['source']] = snapshot['sources'].get(row['source'], 0) + 1
    return snapshot


def build(totals: list[dict], skills: list[dict], snapshot: dict, days: int,
          sources_since: dict[str, date] | None = None, whole_skills: bool = True) -> dict:
    """`totals`: rows (day, profession, open_vacancies, new_vacancies, reconstructed) with skill ''.
    `skills`: rows (day, skill, open_vacancies) summed over the professions asked for.
    `sources_since`: the day each source was first collected.
    `whole_skills`: whether `skills` count every posting of the earlier days; if not, their change is not measured."""
    by_day: dict[date, dict] = {}
    professions: dict[str, dict[date, int]] = defaultdict(dict)
    for row in totals:
        day = by_day.setdefault(row['day'], {'day': row['day'], 'open': 0, 'new': 0, 'reconstructed': False})
        day['open'] += row['open_vacancies']
        day['new'] += row['new_vacancies']
        day['reconstructed'] = day['reconstructed'] or bool(row['reconstructed'])
        professions[row['profession']][row['day']] = row['open_vacancies']
    series = [by_day[day] for day in sorted(by_day)]
    if not series:
        return {'days': days, 'updated': None, 'counted_since': None, 'compared_from': None, 'skills_compared_from': None, 'series': [],
                'professions': [], 'skills': [], 'snapshot': snapshot, 'notes': []}
    last = series[-1]['day']
    counted = [point['day'] for point in series if not point['reconstructed']]
    base = comparable_day(series, sources_since or {})
    skills_base = base if whole_skills else last
    return {
        'days': days,
        'updated': last,
        'counted_since': counted[0] if counted else None,
        'compared_from': base,
        'skills_compared_from': skills_base,
        'series': series,
        'professions': _professions(professions, [point['day'] for point in series], base),
        'skills': _skills(skills, skills_base, last, by_day[skills_base]['open'], by_day[last]['open']),
        'snapshot': snapshot,
        'notes': chart_notes([point['day'] for point in series], sources_since or {}),
    }


def chart_notes(days: list[date], sources_since: dict[str, date]) -> list[dict]:
    """Days inside the series where counts jump for a reason other than the market: a source was first collected
    (kind 'source', with its name) or the counting rules changed (kind 'rules', RULES_CHANGES). Charts mark them."""
    if not days:
        return []
    notes = [{'day': joined, 'kind': 'source', 'source': source}
             for source, joined in sources_since.items() if days[0] < joined <= days[-1]]
    notes += [{'day': changed, 'kind': 'rules', 'source': None} for changed in RULES_CHANGES if days[0] < changed <= days[-1]]
    return sorted(notes, key=lambda note: (note['day'], note['kind'], note['source'] or ''))


def comparable_day(series: list[dict], sources_since: dict[str, date]) -> date:
    """The first day changes are measured from: the first counted (not reconstructed) day, moved to the day a
    source was first collected, or the classification rules changed (RULES_CHANGES), when that falls later in the
    window. The last day when nothing is comparable."""
    days = [point['day'] for point in series]
    counted = [point['day'] for point in series if not point['reconstructed']]
    base = counted[0] if counted else days[-1]
    for joined in [*sources_since.values(), *RULES_CHANGES]:
        if days[0] < joined <= days[-1]:
            base = max(base, joined)
    return min((day for day in days if day >= base), default=days[-1])


def enough_history(comparable_days: int, days: int) -> bool:
    """Whether `comparable_days` counted days can carry a change over `days`. A tenth of them, and at least one, may
    be missing: a failed collection is restored later as reconstructed, and until the morning's collection the
    window ends yesterday. The change itself is always measured from `comparable_day`, never across a break."""
    return comparable_days >= days - max(1, int(days * MISSING_DAYS_SHARE))


def _professions(professions: dict[str, dict[date, int]], days: list[date], base: date) -> list[dict]:
    rows = []
    start = days.index(base)
    for name, counts in professions.items():
        values = [counts.get(day, 0) for day in days]
        if not values[-1]:
            continue
        rows.append({'profession': name, 'open': values[-1], 'change': values[-1] - values[start], 'series': values})
    return sorted(rows, key=lambda row: (-row['open'], row['profession']))


def _skills(rows: list[dict], first: date, last: date, first_total: int, last_total: int) -> list[dict]:
    """Share of open vacancies requiring each skill on the last day, and its change in percentage points."""
    counts: dict[str, dict[date, int]] = defaultdict(dict)
    for row in rows:
        if row['day'] in (first, last):
            counts[row['skill']][row['day']] = row['open_vacancies']
    result = []
    for skill, by_day in counts.items():
        share = by_day.get(last, 0) / last_total if last_total else 0
        if share < SKILL_MIN_SHARE:
            continue
        before = by_day.get(first, 0) / first_total if first_total else 0
        result.append({'skill': skill, 'open': by_day.get(last, 0), 'share': round(share, 4),
                       'change': round(share - before, 4)})
    return sorted(result, key=lambda row: (-row['share'], row['skill']))[:SKILLS_TOP]


# Counting a filtered view loads every posting of a market (about 20,000 in Russia). One at a time across markets:
# several at once neared the host's 512 MB, and a repeated request finds the first one's result in the cache.
BUILDING = Lock()
# A filtered view of Russia takes up to ten seconds to build, so a visitor waits for the one before it. Only a few wait at once:
# each holds a server thread, and one address asking for many views would take all of them.
BUILD_WAIT_SECONDS = 20.0
BUILD_WAITERS = BoundedSemaphore(8)
BUSY_RETRY_AFTER = '5'
POSTINGS_SECONDS = 60.0
_POSTINGS_CACHE: tuple[str, date, object, Callable[[date], list[dict]], date, float, list[dict]] | None = None


def _acquire_build_lock() -> None:
    if BUILDING.acquire(blocking=False):
        return
    if BUILD_WAITERS.acquire(blocking=False):
        try:
            if BUILDING.acquire(timeout=BUILD_WAIT_SECONDS):
                return
        finally:
            BUILD_WAITERS.release()
    raise ServiceError(503, 'Market history is busy. Please retry shortly.', headers={'Retry-After': BUSY_RETRY_AFTER})


def _keep_postings(snapshot: tuple[str, date, object, Callable[[date], list[dict]], date, float, list[dict]]) -> None:
    """Keep the postings for the next filters, and free their memory when they expire."""
    global _POSTINGS_CACHE
    _POSTINGS_CACHE = snapshot
    timer = Timer(POSTINGS_SECONDS, _drop_postings, args=(snapshot,))
    timer.daemon = True
    timer.start()


def _drop_postings(snapshot: tuple) -> None:
    global _POSTINGS_CACHE
    if _POSTINGS_CACHE is snapshot:
        _POSTINGS_CACHE = None


class MarketHistory:
    """`get(profession, days, place, level)` built from the loaders, kept for CACHE_SECONDS per arguments.

    Unfiltered views read the daily table through `load`; filtered ones count `load_postings(since)`."""

    def __init__(self, load: Callable[[str | None, date], tuple[list[dict], list[dict], dict]],
                 today: Callable[[], date], clock: Callable[[], float] = time.monotonic,
                 load_postings: Callable[[date], list[dict]] | None = None, country: str = 'KZ',
                 load_sources: Callable[[], dict[str, date]] | None = None,
                 load_places: Callable[[date, date], list[dict]] | None = None,
                 load_segment: Callable[[str | None, str, date], list[dict]] | None = None,
                 version: Callable[[], object | None] | None = None) -> None:
        """`load_places(since, today)` gives the open postings of all markets by day and place;
        `load_segment(profession, segment_name, since)` the daily totals the collector kept for a filtered view. With `version`
        (application.data_version) an expired result is kept while the data is the same, and served while one thread
        rebuilds it when it changed, for at most STALE_SECONDS."""
        self._load_places = load_places
        self._load_segment = load_segment
        self._data_version = version
        self._versions: dict[tuple, object] = {}
        self._refreshing: set[tuple] = set()
        self._load = load
        self._load_sources = load_sources
        self._load_postings = load_postings
        self._country = country
        self._today = today
        self._clock = clock
        self._lock = Lock()
        self._cache: dict[tuple, tuple[float, dict]] = {}
        self._counts: dict[tuple, tuple[float, tuple[list[dict], list[dict], dict]]] = {}

    def _version(self) -> object | None:
        version = self._data_version() if self._data_version else None
        return None if version is None else (self._today(), version)  # the window moves with the day

    def _cached(self, key: tuple, rebuild: Callable[[], dict] | None = None) -> dict | None:
        now = self._clock()
        with self._lock:
            cached = self._cache.get(key)
            if cached is None:
                return None
            if cached[0] > now:
                return cached[1]
            known = self._versions.get(key)
        version = self._version() if known is not None else None
        with self._lock:
            if self._cache.get(key) is not cached:  # replaced while the version was read
                cached = self._cache.get(key)
                return cached[1] if cached else None
            if known is not None and version == known:
                self._cache[key] = (now + CACHE_SECONDS, cached[1])
                return cached[1]
            too_old = version is not None and now - cached[0] > STALE_SECONDS
            if known is None or rebuild is None or too_old:
                self._cache.pop(key, None)
                self._versions.pop(key, None)
                return None
            if key in self._refreshing:
                return cached[1]
            self._refreshing.add(key)

        def refresh() -> None:
            try:
                with BUILDING:
                    rebuild()
            except Exception:
                log.exception('Could not refresh the market history of %s', self._country)
            finally:
                with self._lock:
                    self._refreshing.discard(key)

        Thread(target=refresh, name=f'history-refresh-{self._country}', daemon=True).start()
        return cached[1]

    def _store(self, key: tuple, result: dict, version: object | None = None) -> None:
        now = self._clock()
        with self._lock:
            # A result with a version can still be served after it expires; MAX_CACHE_ENTRIES bounds them all.
            expired = [k for k, (exp, _) in self._cache.items() if exp <= now and k not in self._versions]
            for k in expired:
                del self._cache[k]
            while len(self._cache) >= MAX_CACHE_ENTRIES and key not in self._cache:
                oldest = next(iter(self._cache))
                self._cache.pop(oldest)
                self._versions.pop(oldest, None)
            self._cache[key] = (now + CACHE_SECONDS, result)
            if version is None:
                self._versions.pop(key, None)
            else:
                self._versions[key] = version

    def _load_filtered_postings(self, today: date, version: object | None, since: date) -> list[dict]:
        """Load filtered postings, reusing one recent in-memory snapshot across distinct filter combinations.
        Call with BUILDING held."""
        global _POSTINGS_CACHE
        assert self._load_postings is not None
        kept = _POSTINGS_CACHE  # read once: the timer may drop it meanwhile
        if (
            version is not None
            and kept is not None
            and kept[0] == self._country
            and kept[1] == today
            and kept[2] == version
            and kept[3] is self._load_postings
            and kept[4] <= since
            and kept[5] > self._clock()
        ):
            return kept[6]
        kept = _POSTINGS_CACHE = None  # not two markets in memory at once
        fetch_since = min(since, today - timedelta(days=29)) if version is not None else since
        postings = self._load_postings(fetch_since)
        if version is not None:
            _keep_postings((self._country, today, version, self._load_postings, fetch_since,
                            self._clock() + POSTINGS_SECONDS, postings))
        return postings

    def get(self, profession: str | None, days: int, place: str | None = None, level: str | None = None) -> dict:
        key = (profession, days, place, level)
        if (cached := self._cached(key, lambda: self._build(key, profession, days, place, level))) is not None:
            return cached
        _acquire_build_lock()
        try:
            if (cached := self._cached(key)) is not None:
                return cached
            return self._build(key, profession, days, place, level)
        finally:
            BUILDING.release()

    def _tables(self, profession: str | None, days: int, place: str | None,
                level: str | None) -> tuple[list[dict], list[dict], dict]:
        """The (totals, skills, snapshot) both histories are built from. Call with BUILDING held; do not change them."""
        today = self._today()
        since = today - timedelta(days=days - 1)
        if not (place or level) or self._load_postings is None:
            return self._load(profession, since)
        now = self._clock()
        self._counts = {key: entry for key, entry in self._counts.items() if entry[0] > now}
        version = self._version()
        key = (today, version, profession, days, place, level)
        if key in self._counts:
            return self._counts[key][1]
        return self._count(key, self._load_filtered_postings(today, version, since))

    def _count(self, key: tuple, postings: list[dict]) -> tuple[list[dict], list[dict], dict]:
        """The tables of one filtered view counted from `postings`, kept for COUNTS_SECONDS. Call with BUILDING held."""
        today, _, profession, days, place, level = key
        since = today - timedelta(days=days - 1)
        rows = segment(postings, self._country, profession, None, None)
        totals, skills, snapshot = counted_tables(rows, self._country, since, today,
                                                  lambda row: in_segment(row, self._country, place, level))
        tables = (_as_one(totals, profession) if profession in LANGUAGES else totals), skills, snapshot
        while len(self._counts) >= MAX_COUNTS:
            del self._counts[next(iter(self._counts))]
        self._counts[key] = (self._clock() + COUNTS_SECONDS, tables)
        return tables

    def warm_up_filters(self, days: int = 30, limit: int = 15) -> None:
        """Build the filtered views of the whole market from one reading of the postings. Reading them is what takes long:
        each view opened by a visitor first would read them again."""
        if self._load_postings is None:
            return
        today, version = self._today(), self._version()
        since = today - timedelta(days=days - 1)
        postings = self._load_postings(since)
        if version is not None:
            with BUILDING:
                _keep_postings((self._country, today, version, self._load_postings, since,
                                self._clock() + POSTINGS_SECONDS, postings))
        for place, level in SEGMENTS:
            with BUILDING:
                self._count((today, version, None, days, place, level), postings)
            self.get(None, days, place, level)
            self.skills_history(None, days, limit=limit, place=place, level=level)

    def _with_kept_days(self, totals: list[dict], profession: str | None, days: int, place: str | None,
                        level: str | None) -> list[dict]:
        """`totals` of a filtered view with the days the collector counted in place of the reconstructed ones."""
        if self._load_segment is None or (place, level) not in SEGMENTS or not totals:
            return totals
        last = max(row['day'] for row in totals)
        kept = [row for row in self._load_segment(profession, segment_name(place, level), self._today() - timedelta(days=days - 1))
                if not row['reconstructed'] and row['day'] < last]
        kept_days = {row['day'] for row in kept}
        return kept + [row for row in totals if row['day'] not in kept_days]

    def _build(self, key: tuple, profession: str | None, days: int, place: str | None, level: str | None) -> dict:
        version = self._version()  # before the data, so a change in between is noticed
        totals, skills, snapshot = self._tables(profession, days, place, level)
        totals = self._with_kept_days(totals, profession, days, place, level)
        result = build(totals, skills, snapshot, days, self._load_sources() if self._load_sources else None,
                       whole_skills=not (place or level))
        if self._load_places and not (profession or place or level):
            today = self._today()
            result['everywhere'] = self._load_places(today - timedelta(days=days - 1), today)
        self._store(key, result, version)
        return result

    def skills_history(
        self,
        profession: str | None,
        days: int = 30,
        skills_filter: tuple[str, ...] = (),
        limit: int = 10,
        place: str | None = None,
        level: str | None = None,
    ) -> dict:
        """Daily open counts and shares per skill from `vacancy_days` (or postings when filtered by place/level)."""
        key = ('skills_history', profession, days, place, level, skills_filter, limit)
        if (cached := self._cached(key, lambda: self._build_skills(
                key, profession, days, skills_filter, limit, place, level))) is not None:
            return cached
        _acquire_build_lock()
        try:
            if (cached := self._cached(key)) is not None:
                return cached
            return self._build_skills(key, profession, days, skills_filter, limit, place, level)
        finally:
            BUILDING.release()

    def _build_skills(self, key: tuple, profession: str | None, days: int, skills_filter: tuple[str, ...], limit: int,
                      place: str | None, level: str | None) -> dict:
        version = self._version()
        totals, skill_rows, _ = self._tables(profession, days, place, level)
        result = build_skills_history(
            totals,
            skill_rows,
            days,
            skills_filter=skills_filter,
            limit=limit,
            sources_since=self._load_sources() if self._load_sources else None,
        )
        self._store(key, result, version)
        return result


def build_skills_history(
    totals: list[dict],
    skill_rows: list[dict],
    days: int,
    *,
    skills_filter: tuple[str, ...] = (),
    limit: int = 10,
    sources_since: dict[str, date] | None = None,
) -> dict:
    """Daily series per skill (counts and share of open postings) from `vacancy_days`."""
    by_day: dict[date, dict] = {}
    for row in totals:
        entry = by_day.setdefault(row['day'], {'day': row['day'], 'open': 0, 'reconstructed': False})
        entry['open'] += row['open_vacancies']
        entry['reconstructed'] = entry['reconstructed'] or bool(row['reconstructed'])
    series = [by_day[day] for day in sorted(by_day)]
    if not series:
        return {
            'days': days,
            'updated': None,
            'counted_since': None,
            'compared_from': None,
            'dates': [],
            'totals': [],
            'reconstructed': [],
            'notes': [],
            'skills': [],
        }

    ordered_days = [pt['day'] for pt in series]
    last = ordered_days[-1]
    counted = [pt['day'] for pt in series if not pt['reconstructed']]
    base = comparable_day(series, sources_since or {})
    first_total = by_day[base]['open']
    last_total = by_day[last]['open']

    counts: dict[str, dict[date, int]] = defaultdict(dict)
    for row in skill_rows:
        counts[str(row['skill']).lower()][row['day']] = int(row['open_vacancies'])

    if skills_filter:
        chosen = [s for s in skills_filter if s in counts]
    else:
        candidates = [
            (skill, by_day_map.get(last, 0) / last_total if last_total else 0.0)
            for skill, by_day_map in counts.items()
        ]
        candidates = [(s, sh) for s, sh in candidates if sh >= SKILL_MIN_SHARE]
        candidates.sort(key=lambda pair: (-pair[1], pair[0]))
        chosen = [s for s, _ in candidates[:limit]]

    items = []
    for skill in chosen:
        by_d = counts[skill]
        day_counts = [by_d.get(d, 0) for d in ordered_days]
        day_shares = [round(by_d.get(d, 0) / by_day[d]['open'], 4) if by_day[d]['open'] else 0.0 for d in ordered_days]
        last_share = by_d.get(last, 0) / last_total if last_total else 0.0
        first_share = by_d.get(base, 0) / first_total if first_total else 0.0
        items.append({
            'skill': skill,
            'open': by_d.get(last, 0),
            'share': round(last_share, 4),
            'change': round(last_share - first_share, 4),
            'series': day_counts,
            'shares': day_shares,
        })

    return {
        'days': days,
        'updated': last,
        'counted_since': counted[0] if counted else None,
        'compared_from': base,
        'dates': ordered_days,
        'totals': [pt['open'] for pt in series],
        'reconstructed': [pt['reconstructed'] for pt in series],
        'notes': chart_notes(ordered_days, sources_since or {}),
        'skills': items,
    }
