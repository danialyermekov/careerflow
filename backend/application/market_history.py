"""The market page: daily history of open vacancies, per profession and per required skill.

The history comes from `vacancy_daily` (written by the collector each morning). Days before the table
existed are reconstructed from stored vacancies and flagged, because they undercount vacancies already
purged. A profession's or skill's change compares the last day with the first day of the window. The
snapshot splits today's open vacancies by place (in the country or remote) and by source, from the
vacancies table itself. Results are cached in the process: the data changes once a day.
"""
import time
from collections import defaultdict
from collections.abc import Callable
from datetime import date, timedelta
from threading import Lock

SKILLS_TOP = 15
SKILL_MIN_SHARE = 0.02  # skills in fewer open vacancies than this are left out of the skill table
CACHE_SECONDS = 1800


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
    """`get(profession, days)` built from the loaders, kept for CACHE_SECONDS per (profession, days)."""

    def __init__(self, load: Callable[[str | None, date], tuple[list[dict], list[dict], dict]],
                 today: Callable[[], date], clock: Callable[[], float] = time.monotonic) -> None:
        self._load = load
        self._today = today
        self._clock = clock
        self._lock = Lock()
        self._cache: dict[tuple[str | None, int], tuple[float, dict]] = {}

    def get(self, profession: str | None, days: int) -> dict:
        key = (profession, days)
        with self._lock:
            cached = self._cache.get(key)
            if cached and cached[0] > self._clock():
                return cached[1]
        since = self._today() - timedelta(days=days - 1)
        totals, skills, snapshot = self._load(profession, since)
        result = build(totals, skills, snapshot, days)
        with self._lock:
            self._cache[key] = (self._clock() + CACHE_SECONDS, result)
        return result
