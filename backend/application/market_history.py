"""The market page: daily history of open vacancies, per profession and per required skill.

The history comes from `vacancy_daily` (written by the collector each morning). Days before the table
existed are reconstructed from stored vacancies and flagged, because they undercount vacancies already
purged. A profession's or skill's change compares the last day with the first comparable day of the window
(`compared_from`): the first counted day, or the day a new source was first collected if that is later, since
a source joining (hh.kz on 16 December 2026) adds postings without the market growing. The
snapshot splits today's open vacancies by place (in the country or remote) and by source, from the
vacancies table itself. Results are cached in the process: the data changes once a day.

Filtered views (only postings located in the country or only remote ones, only postings open to juniors) are
counted from the stored postings themselves with the same daily rule as `vacancy_daily`. Postings are kept 90
days after they were last seen, so a window of up to 30 days is counted exactly.
"""
import time
from collections import defaultdict
from collections.abc import Callable
from datetime import date, timedelta
from threading import Lock

from domain.postings import VACANCY_LEVELS, distinct_postings, is_fresh, market_day, matches_level
from ingestion.classify import RULES_SINCE
from ingestion.history import TOTAL, daily_counts

SKILLS_TOP = 15
SKILL_MIN_SHARE = 0.02  # skills in fewer open vacancies than this are left out of the skill table
CACHE_SECONDS = 1800
MAX_CACHE_ENTRIES = 128


PLACES = ('country', 'remote')
LEVELS = VACANCY_LEVELS


def segment(rows: list[dict], country: str, profession: str | None, place: str | None, level: str | None) -> list[dict]:
    """Postings of one profession (or all), place and level; None keeps every posting for that filter."""
    return [row for row in rows
            if (profession is None or row['profession'] == profession)
            and (place is None or (row['location_country'] == country) == (place == 'country'))
            and (level is None or matches_level(row, level))]


def counted_tables(rows: list[dict], country: str, since: date, today: date) -> tuple[list[dict], list[dict], dict]:
    """The (totals, skills, snapshot) that `list_market` reads from `vacancy_daily`, counted from postings."""
    totals: list[dict] = []
    skills: dict[tuple[date, str], int] = defaultdict(int)
    listed_days = [market_day(row['last_seen_at']) for row in rows]
    last_day = min(max(listed_days), today) if listed_days else today
    day = since
    while day <= last_day:
        for (profession, skill), (open_, new) in daily_counts(rows, day).items():
            if skill == TOTAL:
                totals.append({'day': day, 'profession': profession, 'open_vacancies': open_,
                               'new_vacancies': new, 'reconstructed': False})
            else:
                skills[(day, skill)] += open_
        day += timedelta(days=1)
    skill_rows = [{'day': day, 'skill': skill, 'open_vacancies': count} for (day, skill), count in skills.items()]
    return totals, skill_rows, _snapshot(rows, country, last_day)


def _snapshot(rows: list[dict], country: str, day: date) -> dict:
    snapshot: dict = {'open': 0, 'country': 0, 'remote': 0, 'sources': {}}
    if not rows:
        return snapshot
    latest = max(row['last_seen_at'] for row in rows if market_day(row['last_seen_at']) <= day)
    current = [row for row in rows if market_day(row['last_seen_at']) == day and is_fresh(row, latest)]
    for row in distinct_postings(current):
        snapshot['open'] += 1
        snapshot['country' if row['location_country'] == country else 'remote'] += 1
        snapshot['sources'][row['source']] = snapshot['sources'].get(row['source'], 0) + 1
    return snapshot


def build(totals: list[dict], skills: list[dict], snapshot: dict, days: int,
          sources_since: dict[str, date] | None = None) -> dict:
    """`totals`: rows (day, profession, open_vacancies, new_vacancies, reconstructed) with skill ''.
    `skills`: rows (day, skill, open_vacancies) summed over the professions asked for.
    `sources_since`: the day each source was first collected."""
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
        return {'days': days, 'updated': None, 'counted_since': None, 'compared_from': None, 'series': [],
                'professions': [], 'skills': [], 'snapshot': snapshot, 'notes': []}
    last = series[-1]['day']
    counted = [point['day'] for point in series if not point['reconstructed']]
    base = comparable_day(series, sources_since or {})
    return {
        'days': days,
        'updated': last,
        'counted_since': counted[0] if counted else None,
        'compared_from': base,
        'series': series,
        'professions': _professions(professions, [point['day'] for point in series], base),
        'skills': _skills(skills, base, last, by_day[base]['open'], by_day[last]['open']),
        'snapshot': snapshot,
        'notes': chart_notes([point['day'] for point in series], sources_since or {}),
    }


def chart_notes(days: list[date], sources_since: dict[str, date]) -> list[dict]:
    """Days inside the series where counts jump for a reason other than the market: a source was first collected
    (kind 'source', with its name) or the counting rules changed (kind 'rules', RULES_SINCE). Charts mark them."""
    if not days:
        return []
    notes = [{'day': joined, 'kind': 'source', 'source': source}
             for source, joined in sources_since.items() if days[0] < joined <= days[-1]]
    if days[0] < RULES_SINCE <= days[-1]:
        notes.append({'day': RULES_SINCE, 'kind': 'rules', 'source': None})
    return sorted(notes, key=lambda note: (note['day'], note['kind'], note['source'] or ''))


def comparable_day(series: list[dict], sources_since: dict[str, date]) -> date:
    """The first day changes are measured from: the first counted (not reconstructed) day, moved to the day a
    source was first collected, or the classification rules changed (RULES_SINCE), when that falls later in the
    window. The last day when nothing is comparable."""
    days = [point['day'] for point in series]
    counted = [point['day'] for point in series if not point['reconstructed']]
    base = counted[0] if counted else days[-1]
    for joined in [*sources_since.values(), RULES_SINCE]:
        if days[0] < joined <= days[-1]:
            base = max(base, joined)
    return min((day for day in days if day >= base), default=days[-1])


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


class MarketHistory:
    """`get(profession, days, place, level)` built from the loaders, kept for CACHE_SECONDS per arguments.

    Unfiltered views read the daily table through `load`; filtered ones count `load_postings(since)`."""

    def __init__(self, load: Callable[[str | None, date], tuple[list[dict], list[dict], dict]],
                 today: Callable[[], date], clock: Callable[[], float] = time.monotonic,
                 load_postings: Callable[[date], list[dict]] | None = None, country: str = 'KZ',
                 load_sources: Callable[[], dict[str, date]] | None = None) -> None:
        self._load = load
        self._load_sources = load_sources
        self._load_postings = load_postings
        self._country = country
        self._today = today
        self._clock = clock
        self._lock = Lock()
        self._cache: dict[tuple, tuple[float, dict]] = {}

    def _cached(self, key: tuple) -> dict | None:
        now = self._clock()
        with self._lock:
            cached = self._cache.get(key)
            if cached is None:
                return None
            if cached[0] > now:
                return cached[1]
            self._cache.pop(key, None)
            return None

    def _store(self, key: tuple, result: dict) -> None:
        now = self._clock()
        with self._lock:
            expired = [k for k, (exp, _) in self._cache.items() if exp <= now]
            for k in expired:
                del self._cache[k]
            while len(self._cache) >= MAX_CACHE_ENTRIES and key not in self._cache:
                self._cache.pop(next(iter(self._cache)))
            self._cache[key] = (now + CACHE_SECONDS, result)

    def get(self, profession: str | None, days: int, place: str | None = None, level: str | None = None) -> dict:
        key = (profession, days, place, level)
        if (cached := self._cached(key)) is not None:
            return cached
        with BUILDING:
            if (cached := self._cached(key)) is not None:
                return cached
            return self._build(key, profession, days, place, level)

    def _build(self, key: tuple, profession: str | None, days: int, place: str | None, level: str | None) -> dict:
        today = self._today()
        since = today - timedelta(days=days - 1)
        if (place or level) and self._load_postings is not None:
            rows = segment(self._load_postings(since), self._country, profession, place, level)
            totals, skills, snapshot = counted_tables(rows, self._country, since, today)
        else:
            totals, skills, snapshot = self._load(profession, since)
        result = build(totals, skills, snapshot, days, self._load_sources() if self._load_sources else None)
        self._store(key, result)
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
        """Daily open counts and shares per skill from `vacancy_daily` (or postings when filtered by place/level)."""
        key = ('skills_history', profession, days, place, level, skills_filter, limit)
        if (cached := self._cached(key)) is not None:
            return cached
        with BUILDING:
            if (cached := self._cached(key)) is not None:
                return cached
            return self._build_skills(key, profession, days, skills_filter, limit, place, level)

    def _build_skills(self, key: tuple, profession: str | None, days: int, skills_filter: tuple[str, ...], limit: int,
                      place: str | None, level: str | None) -> dict:
        today = self._today()
        since = today - timedelta(days=days - 1)
        if (place or level) and self._load_postings is not None:
            rows = segment(self._load_postings(since), self._country, profession, place, level)
            totals, skill_rows, _ = counted_tables(rows, self._country, since, today)
        else:
            totals, skill_rows, _ = self._load(profession, since)
        result = build_skills_history(
            totals,
            skill_rows,
            days,
            skills_filter=skills_filter,
            limit=limit,
            sources_since=self._load_sources() if self._load_sources else None,
        )
        self._store(key, result)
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
    """Daily series per skill (counts and share of open postings) from `vacancy_daily`."""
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
