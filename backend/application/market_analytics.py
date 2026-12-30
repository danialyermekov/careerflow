"""Cached read-only analytics over daily/weekly market snapshots.

Reads from `salary_daily`, `market_breakdown_daily`, `profession_metrics_daily`, and `company_weekly`.
When a snapshot table has no rows yet (for instance, right after deploy before the next ingestion run),
falls back to reconstructing the window from stored `vacancies` with `reconstructed=True` on prior days.
"""
import time
from collections import defaultdict
from collections.abc import Callable
from datetime import date, timedelta
from threading import Lock

from sqlalchemy.exc import OperationalError, ProgrammingError

from application.data_version import DataVersion
from application.employers import employer_key
from application.market_history import CACHE_SECONDS, MAX_CACHE_ENTRIES, chart_notes, comparable_day, enough_history
from application.profession_pages import MIN_SAMPLE
from domain.postings import market_day
from ingestion.analytics import (
    ALL_CURRENCIES,
    ALL_LEVELS,
    ALL_MARKET,
    BREAKDOWN_DIMENSIONS,
    compute_breakdown_daily,
    compute_company_weekly,
    compute_profession_metrics_daily,
    compute_salary_daily,
    week_monday,
)
from ingestion.history import open_on

# First daily collection including Russia (hh.ru + freehire RU); Russian remote postings open to KZ
# also enter Kazakhstan's market on this date, so trends must not measure growth across this jump.
RUSSIA_SINCE = date(2026, 12, 20)
# The first day whose median age of closed vacancies is counted from their publication. The days before counted from the first
# collection, two weeks earlier at most, so they say how old the collection was and are not shown.
MEDIAN_SINCE = date(2026, 12, 31)


def _history_meta(
    series_days: list[dict],
    *,
    days: int,
    sources_since: dict[str, date] | None = None,
) -> dict:
    """Compute honest history metadata (`updated`, `counted_since`, `compared_from`, `days_counted`, `comparable_days`).

    A trend over `days` needs almost that many non-reconstructed comparable days since `compared_from`
    (`enough_history`).
    """
    if not series_days:
        return {
            'updated': None,
            'counted_since': None,
            'compared_from': None,
            'days_counted': 0,
            'comparable_days': 0,
            'required_days': days,
            'insufficient_history': True,
            'min_sample': MIN_SAMPLE,
        }
    last = series_days[-1]['day']
    counted = [pt['day'] for pt in series_days if not pt['reconstructed']]
    merged_breaks = {**(sources_since or {}), 'russia_expansion': RUSSIA_SINCE}
    base = comparable_day(series_days, merged_breaks)
    comparable_count = sum(1 for pt in series_days if not pt['reconstructed'] and pt['day'] >= base)
    return {
        'updated': last.isoformat(),
        'counted_since': counted[0].isoformat() if counted else None,
        'compared_from': base.isoformat(),
        'days_counted': len(counted),
        'comparable_days': comparable_count,
        'required_days': days,
        'insufficient_history': not enough_history(comparable_count, days),
        'min_sample': MIN_SAMPLE,
        '_base_day': base,
        '_last_day': last,
    }


def build_salary_history(
    rows: list[dict],
    *,
    country: str,
    profession: str | None,
    level: str | None,
    currency: str | None,
    days: int,
    sources_since: dict[str, date] | None = None,
) -> dict:
    """Build `/market/salaries/history` payload from `salary_daily` rows."""
    by_day_summary: dict[date, dict] = {}
    by_currency: dict[str, dict[date, dict]] = defaultdict(dict)

    for row in rows:
        day = row['day']
        cur = str(row.get('currency') or '')
        if cur == ALL_CURRENCIES:
            by_day_summary[day] = row
        else:
            by_currency[cur][day] = row
            if day not in by_day_summary:
                by_day_summary[day] = row

    ordered_days = sorted(by_day_summary)
    series_meta_input = [
        {'day': day, 'reconstructed': bool(by_day_summary[day].get('reconstructed'))}
        for day in ordered_days
    ]
    meta = _history_meta(series_meta_input, days=days, sources_since=sources_since)
    base_day = meta.pop('_base_day', None)
    last_day = meta.pop('_last_day', None)

    transparency: list[dict] = []
    for day in ordered_days:
        summary = by_day_summary[day]
        open_count = int(summary.get('open_count') or 0)
        with_salary = int(summary.get('with_salary_count') or 0)
        hourly = int(summary.get('hourly_count') or 0)
        monthly_sample = int(summary.get('sample_count') or 0) if summary.get('currency') == ALL_CURRENCIES else sum(
            int(by_currency[c][day].get('sample_count') or 0) for c in by_currency if day in by_currency[c]
        )
        pct = round((with_salary / open_count) * 100, 1) if open_count else 0.0
        transparency.append({
            'day': day.isoformat(),
            'open': open_count,
            'with_salary': with_salary,
            'monthly_sample': monthly_sample,
            'hourly': hourly,
            'with_salary_pct': pct,
            'reconstructed': bool(summary.get('reconstructed')),
        })

    currency_items: list[dict] = []
    wanted_cur = currency.upper() if currency else None
    for cur, day_map in by_currency.items():
        if wanted_cur and cur != wanted_cur:
            continue
        cur_days = sorted(day_map)
        if cur_days[-1] != last_day:  # no posting names this currency any more: its last figure is not today's
            continue
        cur_series = []
        for day in cur_days:
            r = day_map[day]
            sample = int(r.get('sample_count') or 0)
            valid = sample >= MIN_SAMPLE and r.get('median') is not None
            cur_series.append({
                'day': day.isoformat(),
                'sample': sample,
                'p25': int(r['p25']) if valid and r.get('p25') is not None else None,
                'median': int(r['median']) if valid else None,
                'p75': int(r['p75']) if valid and r.get('p75') is not None else None,
                'reconstructed': bool(r.get('reconstructed')),
            })
        latest = cur_series[-1]
        comparable_valid = [
            pt for pt in cur_series
            if not pt['reconstructed']
            and pt['median'] is not None
            and (base_day is None or pt['day'] >= base_day.isoformat())
        ]
        if not meta['insufficient_history'] and len(comparable_valid) >= 2:
            base_med = comparable_valid[0]['median']
            last_med = comparable_valid[-1]['median']
            change = last_med - base_med
            change_pct = round((change / base_med) * 100, 1) if base_med else None
        else:
            base_med = None
            change = None
            change_pct = None
        currency_items.append({
            'currency': cur,
            'latest_sample': latest['sample'],
            'latest_p25': latest['p25'],
            'latest_median': latest['median'],
            'latest_p75': latest['p75'],
            'base_median': base_med,
            'change': change,
            'change_pct': change_pct,
            'series': cur_series,
        })
    currency_items.sort(key=lambda item: (-item['latest_sample'], item['currency']))

    return {
        'country': country,
        'profession': profession,
        'level': level,
        'currency': wanted_cur,
        'days': days,
        **meta,
        'period': 'month',
        'transparency': transparency,
        'currencies': currency_items,
    }


COUNTED_ONCE = 'source'  # a dimension that names every job once


def build_breakdown_history(
    rows: list[dict],
    *,
    country: str,
    dimension: str,
    profession: str | None,
    days: int,
    sources_since: dict[str, date] | None = None,
    counted_once: list[dict] | None = None,
) -> dict:
    """Build `/market/breakdown/history` payload from `market_breakdown_daily` rows. `counted_once`: the rows of a dimension that
    names every job once, for the totals and shares of cities, where a job open in several is in each."""
    day_totals: dict[date, int] = defaultdict(int)
    day_reconstructed: dict[date, bool] = {}
    by_value: dict[str, dict[date, tuple[int, int]]] = defaultdict(dict)

    for row in rows:
        day = row['day']
        val = str(row['value'])
        open_v = int(row['open_vacancies'])
        new_v = int(row['new_vacancies'])
        day_totals[day] += open_v
        day_reconstructed[day] = day_reconstructed.get(day, False) or bool(row.get('reconstructed'))
        by_value[val][day] = (open_v, new_v)

    jobs: dict[date, int] = defaultdict(int)
    for row in counted_once or ():
        jobs[row['day']] += int(row['open_vacancies'])
    day_totals.update({day: count for day, count in jobs.items() if day in day_totals})

    ordered_days = sorted(day_totals)
    series_meta_input = [{'day': day, 'reconstructed': day_reconstructed[day]} for day in ordered_days]
    meta = _history_meta(series_meta_input, days=days, sources_since=sources_since)
    base_day = meta.pop('_base_day', None)
    last_day = meta.pop('_last_day', None)

    segments: list[dict] = []
    if ordered_days and last_day is not None and base_day is not None:
        base_total = day_totals.get(base_day, 0)
        last_total = day_totals.get(last_day, 0)
        for val, day_map in by_value.items():
            latest_open, latest_new = day_map.get(last_day, (0, 0))
            base_open, _ = day_map.get(base_day, (0, 0))
            series_open = [day_map.get(d, (0, 0))[0] for d in ordered_days]
            series_shares = [
                round(day_map.get(d, (0, 0))[0] / day_totals[d], 4) if day_totals[d] else 0.0
                for d in ordered_days
            ]
            latest_share = round(latest_open / last_total, 4) if last_total else 0.0
            base_share = round(base_open / base_total, 4) if base_total else 0.0
            if meta['insufficient_history']:
                change_open = None
                change_share = None
            else:
                change_open = latest_open - base_open
                change_share = round(latest_share - base_share, 4)
            segments.append({
                'value': val,
                'latest_open': latest_open,
                'latest_share': latest_share,
                'latest_new': latest_new,
                'base_open': None if meta['insufficient_history'] else base_open,
                'base_share': None if meta['insufficient_history'] else base_share,
                'change_open': change_open,
                'change_share': change_share,
                'series': series_open,
                'shares': series_shares,
            })
        segments.sort(key=lambda seg: (-seg['latest_open'], seg['value']))

    return {
        'country': country,
        'dimension': dimension,
        'profession': profession,
        'days': days,
        **meta,
        'notes': [{**note, 'day': note['day'].isoformat()} for note in chart_notes(ordered_days, sources_since or {})],  # MCP sends this as JSON
        'dates': [d.isoformat() for d in ordered_days],
        'totals': [day_totals[d] for d in ordered_days],
        'reconstructed': [day_reconstructed[d] for d in ordered_days],
        'segments': segments,
    }


def build_metrics_history(
    rows: list[dict],
    *,
    country: str,
    profession: str | None,
    days: int,
    sources_since: dict[str, date] | None = None,
) -> dict:
    """Build `/market/metrics/history` payload from `profession_metrics_daily` rows."""
    ordered = sorted(rows, key=lambda row: row['day'])
    series_meta_input = [{'day': row['day'], 'reconstructed': bool(row.get('reconstructed'))} for row in ordered]
    meta = _history_meta(series_meta_input, days=days, sources_since=sources_since)
    base_day = meta.pop('_base_day', None)
    meta.pop('_last_day', None)

    series = [
        {
            'day': row['day'].isoformat(),
            'open': int(row['open_vacancies']),
            'new': int(row['new_vacancies']),
            'closed': int(row['closed_vacancies']),
            'net': int(row['new_vacancies']) - int(row['closed_vacancies']),
            'median_days_open': float(row['median_days_open']) if row.get('median_days_open') is not None and row['day'] >= MEDIAN_SINCE else None,
            'unique_companies': int(row['unique_companies']),
            'reconstructed': bool(row.get('reconstructed')),
        }
        for row in ordered
    ]

    if not series:
        summary = {
            'latest_open': 0,
            'latest_unique_companies': 0,
            'total_new': 0,
            'total_closed': 0,
            'net_flow': 0,
            'latest_median_days_open': None,
            'change_open': None,
            'change_companies': None,
        }
    else:
        latest = series[-1]
        base_iso = base_day.isoformat() if base_day else latest['day']
        window_pts = [pt for pt in series if not pt['reconstructed'] and pt['day'] >= base_iso] or [latest]
        total_new = sum(pt['new'] for pt in window_pts)
        total_closed = sum(pt['closed'] for pt in window_pts)
        latest_med = next((pt['median_days_open'] for pt in reversed(series) if pt['median_days_open'] is not None), None)
        if meta['insufficient_history'] or len(window_pts) < 2:
            change_open = None
            change_companies = None
        else:
            change_open = window_pts[-1]['open'] - window_pts[0]['open']
            change_companies = window_pts[-1]['unique_companies'] - window_pts[0]['unique_companies']
        summary = {
            'latest_open': latest['open'],
            'latest_unique_companies': latest['unique_companies'],
            'total_new': total_new,
            'total_closed': total_closed,
            'net_flow': total_new - total_closed,
            'latest_median_days_open': latest_med,
            'change_open': change_open,
            'change_companies': change_companies,
        }

    return {
        'country': country,
        'profession': profession,
        'days': days,
        **meta,
        'summary': summary,
        'series': series,
    }


def _one_row_per_employer(rows: list[dict]) -> list[dict]:
    """A week's rows with the names of one employer added up: earlier weeks are stored under each name."""
    merged: dict[str, dict] = {}
    for row in sorted(rows, key=lambda row: (-int(row['open_vacancies']), str(row['company']))):
        key = employer_key(str(row['company'])) or str(row['company'])
        if (first := merged.get(key)) is None:
            merged[key] = dict(row)
        else:
            for count in ('open_vacancies', 'with_salary_count'):
                first[count] = int(first.get(count) or 0) + int(row.get(count) or 0)
    return list(merged.values())


def build_companies_weekly(
    rows: list[dict],
    *,
    country: str,
    weeks: int,
    limit: int,
    today: date | None = None,
) -> dict:
    """Build `/market/companies/weekly` payload from `company_weekly` rows. Their counts are of every posting listed at any time
    of the week, those that have closed since too: more than the employer has open now."""
    by_week: dict[date, list[dict]] = defaultdict(list)
    week_reconstructed: dict[date, bool] = {}
    for row in rows:
        ws = row['week_start']
        by_week[ws].append(row)
        week_reconstructed[ws] = week_reconstructed.get(ws, False) or bool(row.get('reconstructed'))

    by_week = {week: _one_row_per_employer(found) for week, found in by_week.items()}
    all_weeks = sorted(by_week)
    required_weeks = max(2, weeks)
    if not all_weeks:
        return {
            'country': country,
            'weeks': weeks,
            'updated_week': None,
            'weeks_counted': 0,
            'required_weeks': required_weeks,
            'insufficient_history': True,
            'min_sample': MIN_SAMPLE,
            'week_starts': [],
            'reconstructed': [],
            'companies': [],
        }

    cutoff_week = week_monday(RUSSIA_SINCE)
    completed_weeks = [
        w for w in all_weeks
        if not week_reconstructed[w]
        and w >= cutoff_week
        and (today is None or w + timedelta(days=6) <= today)
    ]
    ordered_weeks = completed_weeks[-weeks:] if len(completed_weeks) >= required_weeks else all_weeks[-weeks:]
    counted_weeks = [w for w in completed_weeks if w in ordered_weeks]
    insufficient = len(counted_weeks) < required_weeks
    latest_week = ordered_weeks[-1]
    prev_week = ordered_weeks[-2] if len(ordered_weeks) >= 2 else None

    by_company: dict[str, dict[date, dict]] = defaultdict(dict)
    for ws in ordered_weeks:
        for row in by_week[ws]:
            by_company[employer_key(str(row['company'])) or str(row['company'])][ws] = row

    latest_rows = sorted(
        by_week[latest_week],
        key=lambda r: (-int(r['open_vacancies']), str(r['company'])),
    )[:limit]

    companies: list[dict] = []
    for row in latest_rows:
        name = str(row['company'])
        wmap = by_company[employer_key(name) or name]
        latest_open = int(row['open_vacancies'])
        prev_open = int(wmap[prev_week]['open_vacancies']) if prev_week and prev_week in wmap else None
        change = (latest_open - prev_open) if (not insufficient and prev_open is not None) else None
        companies.append({
            'company': name,
            'latest_open': latest_open,
            'latest_with_salary': int(row.get('with_salary_count') or 0),
            'top_professions': list(row.get('top_professions_json') or []),
            'previous_open': prev_open,
            'change': change,
            'series': [int(wmap[ws]['open_vacancies']) if ws in wmap else 0 for ws in ordered_weeks],
        })

    return {
        'country': country,
        'weeks': weeks,
        'updated_week': latest_week.isoformat(),
        'weeks_counted': len(counted_weeks),
        'required_weeks': required_weeks,
        'insufficient_history': insufficient,
        'min_sample': MIN_SAMPLE,
        'week_starts': [w.isoformat() for w in ordered_weeks],
        'reconstructed': [week_reconstructed[w] for w in ordered_weeks],
        'companies': companies,
    }


def _is_missing_table_error(error: Exception) -> bool:
    msg = str(error).lower()
    return 'no such table' in msg or 'does not exist' in msg or 'undefinedtable' in msg


class MarketAnalytics:
    """Process-cached view of the 4 daily/weekly analytics endpoints for one market."""

    def __init__(
        self,
        country: str,
        *,
        today: Callable[[], date],
        load_salary_daily: Callable[[str, str, date, str | None], list[dict]],
        load_breakdown_daily: Callable[[str, str, date], list[dict]],
        load_metrics_daily: Callable[[str, date], list[dict]],
        load_company_weekly: Callable[[date], list[dict]],
        load_postings: Callable[[], list[dict]] | None = None,
        load_sources: Callable[[], dict[str, date]] | None = None,
        load_open_days: Callable[[str, date], dict[date, tuple[int, int]]] | None = None,
        clock: Callable[[], float] = time.monotonic,
        version: DataVersion | None = None,
    ):
        self._country = country
        self._today = today
        self._load_salary_daily = load_salary_daily
        self._load_breakdown_daily = load_breakdown_daily
        self._load_metrics_daily = load_metrics_daily
        self._load_company_weekly = load_company_weekly
        self._load_postings = load_postings
        self._load_sources = load_sources
        self._load_open_days = load_open_days
        self._clock = clock
        self._version = version or (lambda: None)
        self._lock = Lock()
        self._cache: dict[tuple, tuple[float, dict]] = {}
        self._versions: dict[tuple, object] = {}

    def _cached(self, key: tuple) -> dict | None:
        now = self._clock()
        with self._lock:
            entry = self._cache.get(key)
            if entry is None or entry[0] <= now:
                return None
            cached_version = self._versions.get(key)
        current = self._version() if cached_version is not None else None
        # None: the database did not answer, and the copy is better than an error.
        return entry[1] if current is None or current == cached_version else None

    def _store(self, key: tuple, value: dict, version: object) -> None:
        now = self._clock()
        with self._lock:
            expired = [k for k, (exp, _) in self._cache.items() if exp <= now]
            for k in expired:
                self._cache.pop(k, None)
                self._versions.pop(k, None)
            while len(self._cache) >= MAX_CACHE_ENTRIES and key not in self._cache:
                oldest = next(iter(self._cache))
                self._cache.pop(oldest, None)
                self._versions.pop(oldest, None)
            self._cache[key] = (now + CACHE_SECONDS, value)
            if version is None:
                self._versions.pop(key, None)
            else:
                self._versions[key] = version

    def _sources(self) -> dict[str, date] | None:
        return self._load_sources() if self._load_sources else None

    def _safe_load(self, loader: Callable[[], list[dict]]) -> list[dict]:
        try:
            return loader()
        except (OperationalError, ProgrammingError) as error:
            if _is_missing_table_error(error):
                return []
            raise

    def _fallback_days(self, postings: list[dict], since: date, today: date) -> list[date]:
        if not postings:
            return []
        first = max(since, min(market_day(row['first_seen_at']) for row in postings))
        last = min(today, max(market_day(row['last_seen_at']) for row in postings))
        if first > last:
            return []
        return [first + timedelta(days=offset) for offset in range((last - first).days + 1)]

    def salaries_history(
        self,
        *,
        profession: str | None = None,
        level: str | None = None,
        currency: str | None = None,
        days: int = 30,
    ) -> dict:
        prof_key = profession or ALL_MARKET
        lvl_key = level or ALL_LEVELS
        cur_key = currency.upper() if currency else None
        key = ('salaries', prof_key, lvl_key, cur_key, days)
        if (cached := self._cached(key)) is not None:
            return cached
        version = self._version()
        today = self._today()
        since = today - timedelta(days=days - 1)
        rows = self._safe_load(lambda: self._load_salary_daily(prof_key, lvl_key, since, cur_key))
        if not rows and self._load_postings is not None:
            postings = self._load_postings()
            rebuilt: list[dict] = []
            for day in self._fallback_days(postings, since, today):
                open_rows = open_on(postings, day)
                for r in compute_salary_daily(open_rows, day, self._country, reconstructed=(day != today)):
                    if r['profession'] == prof_key and r['level'] == lvl_key:
                        if not cur_key or r['currency'] in (ALL_CURRENCIES, cur_key):
                            rebuilt.append(r)
            rows = rebuilt
        result = build_salary_history(
            rows,
            country=self._country,
            profession=profession,
            level=level,
            currency=cur_key,
            days=days,
            sources_since=self._sources(),
        )
        self._store(key, result, version)
        return result

    def breakdown_history(
        self,
        *,
        dimension: str,
        profession: str | None = None,
        days: int = 30,
    ) -> dict:
        if dimension not in BREAKDOWN_DIMENSIONS:
            raise ValueError(f'Unknown breakdown dimension: {dimension}')
        prof_key = profession or ALL_MARKET
        key = ('breakdown', dimension, prof_key, days)
        if (cached := self._cached(key)) is not None:
            return cached
        version = self._version()
        today = self._today()
        since = today - timedelta(days=days - 1)
        rows = self._safe_load(lambda: self._load_breakdown_daily(dimension, prof_key, since))
        counted_once = self._safe_load(lambda: self._load_breakdown_daily(COUNTED_ONCE, prof_key, since)) if dimension == 'city' else []
        if not rows and self._load_postings is not None:
            postings = self._load_postings()
            rebuilt: list[dict] = []
            for day in self._fallback_days(postings, since, today):
                open_rows = open_on(postings, day)
                rebuilt += [r for r in compute_breakdown_daily(open_rows, day, self._country, reconstructed=(day != today))
                            if r['profession'] == prof_key]
            rows = [r for r in rebuilt if r['dimension'] == dimension]
            counted_once = [r for r in rebuilt if r['dimension'] == COUNTED_ONCE] if dimension == 'city' else []
        result = build_breakdown_history(
            rows,
            country=self._country,
            dimension=dimension,
            profession=profession,
            days=days,
            sources_since=self._sources(),
            counted_once=counted_once,
        )
        self._store(key, result, version)
        return result

    def metrics_history(
        self,
        *,
        profession: str | None = None,
        days: int = 30,
    ) -> dict:
        prof_key = profession or ALL_MARKET
        key = ('metrics', prof_key, days)
        if (cached := self._cached(key)) is not None:
            return cached
        version = self._version()
        today = self._today()
        since = today - timedelta(days=days - 1)
        rows = self._safe_load(lambda: self._load_metrics_daily(prof_key, since))
        if not rows and self._load_postings is not None:
            postings = self._load_postings()
            rebuilt: list[dict] = []
            for day in self._fallback_days(postings, since, today):
                open_rows = open_on(postings, day)
                for r in compute_profession_metrics_daily(
                    postings, open_rows, day, self._country, reconstructed=(day != today), is_today=(day == today),
                ):
                    if r['profession'] == prof_key:
                        rebuilt.append(r)
            rows = rebuilt
        if self._load_open_days is not None and any(row.get('reconstructed') for row in rows):
            # A day restored from the postings still stored misses those deleted since: 1,944 of the 2,933 open on 16 December.
            # The market page has counted that day when it came.
            counted = self._load_open_days(prof_key, since)
            rows = [{**row, 'open_vacancies': counted[row['day']][0], 'new_vacancies': counted[row['day']][1]}
                    if row.get('reconstructed') and row['day'] in counted else row for row in rows]
        result = build_metrics_history(
            rows,
            country=self._country,
            profession=profession,
            days=days,
            sources_since=self._sources(),
        )
        self._store(key, result, version)
        return result

    def companies_weekly(self, *, weeks: int = 8, limit: int = 20) -> dict:
        key = ('companies_weekly', weeks, limit)
        if (cached := self._cached(key)) is not None:
            return cached
        version = self._version()
        today = self._today()
        current_week = week_monday(today)
        since_week = current_week - timedelta(days=7 * weeks)
        rows = self._safe_load(lambda: self._load_company_weekly(since_week))
        if not rows and self._load_postings is not None:
            postings = self._load_postings()
            rebuilt: list[dict] = []
            if postings:
                first_w = max(since_week, week_monday(min(market_day(r['first_seen_at']) for r in postings)))
                w = first_w
                while w <= current_week:
                    rebuilt.extend(
                        compute_company_weekly(
                            postings, w, self._country, reconstructed=(w != current_week), today=today,
                        )
                    )
                    w += timedelta(days=7)
            rows = rebuilt
        result = build_companies_weekly(rows, country=self._country, weeks=weeks, limit=limit, today=today)
        self._store(key, result, version)
        return result
