"""The market page: daily history of open vacancies, per profession and per required skill.

The history comes from `vacancy_daily` (written by the collector each morning). Days before the table
existed are reconstructed from stored vacancies and flagged, because they undercount vacancies already
purged. A profession's or skill's change compares the last day with the first day of the window. The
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

from domain.postings import distinct_postings, is_fresh, is_junior, is_junior_or_early
from ingestion.history import TOTAL, daily_counts

SKILLS_TOP = 15
SKILL_MIN_SHARE = 0.02  # skills in fewer open vacancies than this are left out of the skill table
CACHE_SECONDS = 1800


PLACES = ('country', 'remote')
LEVELS = ('junior', 'junior-1-3')


def segment(rows: list[dict], country: str, profession: str | None, place: str | None, level: str | None) -> list[dict]:
    """Postings of one profession (or all), place and level; None keeps every posting for that filter."""
    level_match = is_junior_or_early if level == 'junior-1-3' else is_junior
    return [row for row in rows
            if (profession is None or row['profession'] == profession)
            and (place is None or (row['location_country'] == country) == (place == 'country'))
            and (level is None or level_match(row))]


def counted_tables(rows: list[dict], country: str, since: date, today: date) -> tuple[list[dict], list[dict], dict]:
    """The (totals, skills, snapshot) that `list_market` reads from `vacancy_daily`, counted from postings."""
    totals: list[dict] = []
    skills: dict[tuple[date, str], int] = defaultdict(int)
    listed_days = [row['last_seen_at'].date() for row in rows]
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
    latest = max(row['last_seen_at'] for row in rows if row['last_seen_at'].date() <= day)
    current = [row for row in rows if row['last_seen_at'].date() == day and is_fresh(row, latest)]
    for row in distinct_postings(current):
        snapshot['open'] += 1
        snapshot['country' if row['location_country'] == country else 'remote'] += 1
        snapshot['sources'][row['source']] = snapshot['sources'].get(row['source'], 0) + 1
    return snapshot


def build(totals: list[dict], skills: list[dict], snapshot: dict, days: int) -> dict:
    """`totals`: rows (day, profession, open_vacancies, new_vacancies, reconstructed) with skill ''.
    `skills`: rows (day, skill, open_vacancies) summed over the professions asked for."""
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
        return {'days': days, 'updated': None, 'counted_since': None, 'series': [], 'professions': [], 'skills': [],
                'snapshot': snapshot}
    first, last = series[0]['day'], series[-1]['day']
    counted = [point['day'] for point in series if not point['reconstructed']]
    return {
        'days': days,
        'updated': last,
        'counted_since': counted[0] if counted else None,
        'series': series,
        'professions': _professions(professions, [point['day'] for point in series]),
        'skills': _skills(skills, first, last, by_day[first]['open'], by_day[last]['open']),
        'snapshot': snapshot,
    }


def _professions(professions: dict[str, dict[date, int]], days: list[date]) -> list[dict]:
    rows = []
    for name, counts in professions.items():
        values = [counts.get(day, 0) for day in days]
        if not values[-1]:
            continue
        rows.append({'profession': name, 'open': values[-1], 'change': values[-1] - values[0], 'series': values})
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


class MarketHistory:
    """`get(profession, days, place, level)` built from the loaders, kept for CACHE_SECONDS per arguments.

    Unfiltered views read the daily table through `load`; filtered ones count `load_postings(since)`."""

    def __init__(self, load: Callable[[str | None, date], tuple[list[dict], list[dict], dict]],
                 today: Callable[[], date], clock: Callable[[], float] = time.monotonic,
                 load_postings: Callable[[date], list[dict]] | None = None, country: str = 'KZ') -> None:
        self._load = load
        self._load_postings = load_postings
        self._country = country
        self._today = today
        self._clock = clock
        self._lock = Lock()
        self._cache: dict[tuple, tuple[float, dict]] = {}

    def get(self, profession: str | None, days: int, place: str | None = None, level: str | None = None) -> dict:
        key = (profession, days, place, level)
        with self._lock:
            cached = self._cache.get(key)
            if cached and cached[0] > self._clock():
                return cached[1]
        today = self._today()
        since = today - timedelta(days=days - 1)
        if (place or level) and self._load_postings is not None:
            rows = segment(self._load_postings(since), self._country, profession, place, level)
            totals, skills, snapshot = counted_tables(rows, self._country, since, today)
        else:
            totals, skills, snapshot = self._load(profession, since)
        result = build(totals, skills, snapshot, days)
        with self._lock:
            self._cache[key] = (self._clock() + CACHE_SECONDS, result)
        return result
