"""Daily and weekly market analytics snapshots stored alongside `vacancy_days`.

Survives the 90-day vacancy purge and hh archive deletion by persisting:
1. `salary_daily`: daily monthly-salary quantiles (p25/median/p75 with MIN_SAMPLE=5) and salary transparency.
2. `market_breakdown_daily`: daily open/new counts across level, experience, work_format, eligibility, city, source.
3. `profession_metrics_daily`: daily open/new/closed counts, median vacancy lifespan (days), unique employers.
4. `company_weekly`: weekly top-50 hiring companies with open counts, salary transparency, and top professions.
"""
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from statistics import median

import sqlalchemy as sa

from application.city_pages import CITY_PAGES
from application.employers import employer_key
from application.market_history import SEGMENTS, segment, segment_name
from application.profession_pages import MIN_SAMPLE, _monthly, _quantile
from domain.languages import counted_as
from domain.postings import (
    STALE_AFTER,
    VACANCY_LEVELS,
    distinct_postings,
    effective_work_format,
    eligibility,
    every_city,
    is_junior,
    is_lead,
    is_middle,
    is_senior,
    market_day,
    matches_level,
    normalize_city,
    posted_at,
)
from infrastructure.market_store import list_analytics_postings
from infrastructure.tables import company_weekly, market_breakdown_daily, profession_metrics_daily, salary_daily
from ingestion.classify import profession_for_title
from ingestion.history import lock_daily_tables, open_on

ALL_MARKET = ''
ALL_LEVELS = ''
ALL_CURRENCIES = ''
BREAKDOWN_DIMENSIONS = ('level', 'experience', 'work_format', 'eligibility', 'city', 'source')
# Rows of `market_breakdown_daily` behind the market page's filters. Unlike the dimensions above, the levels overlap
# ("Senior Lead" is both), so these are not offered as a breakdown.
SEGMENT_DIMENSION = 'segment'
HOURLY_PERIODS = frozenset({'hour', 'hourly'})
CLOSE_GRACE_DAYS = 3
TOP_CITIES = 15
TOP_COMPANIES_WEEKLY = 50


def week_monday(day: date) -> date:
    """Monday of the ISO week containing `day`."""
    return day - timedelta(days=day.weekday())


def _has_positive_salary(row: dict) -> bool:
    if not row.get('salary_currency'):
        return False
    return any(v is not None and v > 0 for v in (row.get('salary_min'), row.get('salary_max')))


def _is_hourly_salary(row: dict) -> bool:
    return _has_positive_salary(row) and str(row.get('salary_period') or '').lower() in HOURLY_PERIODS


def _primary_level(row: dict) -> str:
    """Mutually exclusive seniority bucket so level breakdown shares sum to 100%."""
    if is_lead(row):
        return 'lead'
    if is_senior(row):
        return 'senior'
    if is_middle(row):
        return 'middle'
    if is_junior(row):
        return 'junior'
    return 'unspecified'


def _salary_rows_for_slice(
    rows: list[dict],
    day: date,
    country: str,
    profession: str,
    level: str,
    reconstructed: bool,
) -> list[dict]:
    open_count = len(rows)
    if open_count == 0:
        return []
    by_currency: dict[str, list[float]] = defaultdict(list)
    hourly_count = 0
    with_salary_count = 0
    for row in rows:
        if _has_positive_salary(row):
            with_salary_count += 1
        if _is_hourly_salary(row):
            hourly_count += 1
        amount = _monthly(row)
        if amount is not None:
            by_currency[str(row['salary_currency']).upper()[:3]].append(amount)

    total_monthly = sum(len(amounts) for amounts in by_currency.values())
    out = [{
        'day': day,
        'country': country,
        'profession': profession,
        'level': level,
        'currency': ALL_CURRENCIES,
        'sample_count': total_monthly,
        'p25': None,
        'median': None,
        'p75': None,
        'hourly_count': hourly_count,
        'with_salary_count': with_salary_count,
        'open_count': open_count,
        'reconstructed': reconstructed,
    }]
    for currency, amounts in sorted(by_currency.items()):
        amounts.sort()
        if len(amounts) >= MIN_SAMPLE:
            p25 = round(_quantile(amounts, 0.25))
            med = round(median(amounts))
            p75 = round(_quantile(amounts, 0.75))
        else:
            p25 = med = p75 = None
        out.append({
            'day': day,
            'country': country,
            'profession': profession,
            'level': level,
            'currency': currency,
            'sample_count': len(amounts),
            'p25': p25,
            'median': med,
            'p75': p75,
            'hourly_count': hourly_count,
            'with_salary_count': with_salary_count,
            'open_count': open_count,
            'reconstructed': reconstructed,
        })
    return out


def compute_salary_daily(open_rows: list[dict], day: date, country: str, reconstructed: bool) -> list[dict]:
    """Daily salary snapshot rows for whole market, each profession and language, overall and per level."""
    if not open_rows:
        return []
    result: list[dict] = []
    by_prof: dict[str, list[dict]] = defaultdict(list)
    for row in open_rows:
        for name in counted_as(row):
            by_prof[name].append(row)

    slices: list[tuple[str, list[dict]]] = [(ALL_MARKET, open_rows), *sorted(by_prof.items())]
    for profession, prof_rows in slices:
        result.extend(_salary_rows_for_slice(prof_rows, day, country, profession, ALL_LEVELS, reconstructed))
        for level in VACANCY_LEVELS:
            lvl_rows = [row for row in prof_rows if matches_level(row, level)]
            if lvl_rows:
                result.extend(_salary_rows_for_slice(lvl_rows, day, country, profession, level, reconstructed))
    return result


def _breakdown_rows_for_slice(
    rows: list[dict],
    day: date,
    country: str,
    profession: str,
    reconstructed: bool,
) -> list[dict]:
    if not rows:
        return []
    open_counts: dict[str, Counter[str]] = {dim: Counter() for dim in BREAKDOWN_DIMENSIONS}
    new_counts: dict[str, Counter[str]] = {dim: Counter() for dim in BREAKDOWN_DIMENSIONS}

    for row in rows:
        is_new = market_day(row['first_seen_at']) == day
        values = {
            'level': _primary_level(row),
            'experience': ((row.get('experience') or '').strip()[:60] or 'unspecified'),
            'work_format': effective_work_format(row) or 'unspecified',
            'eligibility': eligibility(row, country) or 'other',
            'source': ((row.get('source') or 'unknown').strip().lower()[:60] or 'unknown'),
        }
        for dim, val in values.items():
            open_counts[dim][val] += 1
            if is_new:
                new_counts[dim][val] += 1
        for posting in every_city(row):  # a job open in several cities counts in each, so these add up to more than the jobs
            city = normalize_city(posting.get('location_city'), country) or (posting.get('location_city') or '').strip().lower()[:60] or 'unspecified'
            open_counts['city'][city] += 1
            if market_day(posting['first_seen_at']) == day:  # new in this city, wherever the job was open before
                new_counts['city'][city] += 1

    out: list[dict] = []
    for place, level in SEGMENTS:
        chosen = segment(rows, country, None, place, level)
        if chosen:
            out.append({
                'day': day,
                'country': country,
                'profession': profession,
                'dimension': SEGMENT_DIMENSION,
                'value': segment_name(place, level),
                'open_vacancies': len(chosen),
                'new_vacancies': sum(1 for row in chosen if market_day(row['first_seen_at']) == day),
                'reconstructed': reconstructed,
            })

    # Cap city cardinality to TOP_CITIES named cities + 'other' (keeping 'unspecified' separate). A city with a page of its
    # own keeps its row over the whole market whatever its place, or its chart would fall to 0 on the days it is not in the top.
    city_open = open_counts['city']
    city_new = new_counts['city']
    named_cities = sorted(
        ((name, count) for name, count in city_open.items() if name != 'unspecified'),
        key=lambda item: (-item[1], item[0]),
    )
    if len(named_cities) > TOP_CITIES:
        keep = {name for name, _ in named_cities[:TOP_CITIES]} | (set(CITY_PAGES.get(country, ())) if profession == ALL_MARKET else set())
        folded_open: Counter[str] = Counter()
        folded_new: Counter[str] = Counter()
        for name, count in city_open.items():
            bucket = name if (name == 'unspecified' or name in keep) else 'other'
            folded_open[bucket] += count
            folded_new[bucket] += city_new[name]
        open_counts['city'] = folded_open
        new_counts['city'] = folded_new

    for dim in BREAKDOWN_DIMENSIONS:
        for val, count in sorted(open_counts[dim].items()):
            out.append({
                'day': day,
                'country': country,
                'profession': profession,
                'dimension': dim,
                'value': val,
                'open_vacancies': count,
                'new_vacancies': new_counts[dim][val],
                'reconstructed': reconstructed,
            })
    return out


def compute_breakdown_daily(open_rows: list[dict], day: date, country: str, reconstructed: bool) -> list[dict]:
    """Daily market breakdown rows for whole market, each profession and language across all 6 dimensions."""
    if not open_rows:
        return []
    result: list[dict] = []
    by_prof: dict[str, list[dict]] = defaultdict(list)
    for row in open_rows:
        for name in counted_as(row):
            by_prof[name].append(row)

    result.extend(_breakdown_rows_for_slice(open_rows, day, country, ALL_MARKET, reconstructed))
    for profession, prof_rows in sorted(by_prof.items()):
        result.extend(_breakdown_rows_for_slice(prof_rows, day, country, profession, reconstructed))
    return result


def _closed_rows_for_day(
    all_rows: Iterable[dict],
    day: date,
    *,
    is_today: bool,
    hh_complete: bool = False,
) -> list[dict]:
    """Postings considered closed on `day`, deduplicated.

    - Other sources: postings whose `last_seen_at` fell `CLOSE_GRACE_DAYS` days before `day`.
    - hh: only on the day of a complete sweep, the postings it did not list (about to be purged, so each counts once).
      One whose title the rules no longer take has not closed.
    """
    grace_day = day - timedelta(days=CLOSE_GRACE_DAYS)
    closed: list[dict] = []
    for row in all_rows:
        seen_day = market_day(row['last_seen_at'])
        if row.get('source') == 'hh':
            if is_today and hh_complete and seen_day < day and profession_for_title(row['title']):
                closed.append(row)
        elif seen_day == grace_day:
            closed.append(row)
    return distinct_postings(closed)


def _metrics_row(
    open_rows: list[dict],
    closed_rows: list[dict],
    day: date,
    country: str,
    profession: str,
    reconstructed: bool,
) -> dict:
    new_count = sum(1 for row in open_rows if market_day(row['first_seen_at']) == day)
    companies = {
        key for row in open_rows
        if (key := employer_key(row.get('company')))
    }
    # From the day of publication: counted from the first collection, no vacancy could be older than the collection itself, and
    # the median grew by one every day.
    lifespans = [
        max(1, (market_day(row['last_seen_at']) - min(market_day(posted_at(row)), market_day(row['first_seen_at']))).days + 1)
        for row in closed_rows
    ]
    med_days = round(float(median(lifespans)), 1) if len(lifespans) >= MIN_SAMPLE else None
    return {
        'day': day,
        'country': country,
        'profession': profession,
        'open_vacancies': len(open_rows),
        'new_vacancies': new_count,
        'closed_vacancies': len(closed_rows),
        'median_days_open': med_days,
        'unique_companies': len(companies),
        'reconstructed': reconstructed,
    }


def compute_profession_metrics_daily(
    all_rows: list[dict],
    open_rows: list[dict],
    day: date,
    country: str,
    reconstructed: bool,
    *,
    is_today: bool = False,
    hh_complete: bool = False,
) -> list[dict]:
    """Daily velocity and employer-breadth metrics for whole market, each profession and language."""
    closed_rows = _closed_rows_for_day(all_rows, day, is_today=is_today, hh_complete=hh_complete)
    if not open_rows and not closed_rows:
        return []
    open_by_prof: dict[str, list[dict]] = defaultdict(list)
    closed_by_prof: dict[str, list[dict]] = defaultdict(list)
    for row in open_rows:
        for name in counted_as(row):
            open_by_prof[name].append(row)
    for row in closed_rows:
        for name in counted_as(row):
            closed_by_prof[name].append(row)

    out = [_metrics_row(open_rows, closed_rows, day, country, ALL_MARKET, reconstructed)]
    for profession in sorted(set(open_by_prof) | set(closed_by_prof)):
        out.append(_metrics_row(
            open_by_prof.get(profession, []),
            closed_by_prof.get(profession, []),
            day,
            country,
            profession,
            reconstructed,
        ))
    return out


def _company_name(row: dict) -> str:
    """As `company_weekly` stores it: names that differ only after 200 characters are one employer there."""
    return (row.get('company') or '').strip()[:200].strip()


def compute_company_weekly(
    all_rows: list[dict],
    week_start: date,
    country: str,
    reconstructed: bool,
    *,
    today: date | None = None,
    limit: int = TOP_COMPANIES_WEEKLY,
) -> list[dict]:
    """Top hiring companies active during the ISO week starting on `week_start` (Monday)."""
    week_end = week_start + timedelta(days=6)
    if today is not None and week_end > today:
        week_end = today
    active = distinct_postings(
        row for row in all_rows
        if market_day(row['first_seen_at']) <= week_end
        and market_day(row['last_seen_at']) >= week_start
        and market_day(posted_at(row)) >= week_start - STALE_AFTER
    )
    if not active:
        return []

    by_company: dict[str, list[dict]] = defaultdict(list)
    for row in active:
        key = employer_key(_company_name(row))
        if key:
            by_company[key].append(row)

    ranked: list[dict] = []
    for postings in by_company.values():
        names = Counter(name for row in postings if (name := _company_name(row)))
        if not names:
            continue
        display_name = sorted(names.items(), key=lambda item: (-item[1], len(item[0]), item[0]))[0][0]
        professions = Counter(str(row['profession']) for row in postings if row.get('profession'))
        top_profs = [prof for prof, _ in sorted(professions.items(), key=lambda item: (-item[1], item[0]))[:3]]
        with_salary = sum(1 for row in postings if _has_positive_salary(row))
        ranked.append({
            'week_start': week_start,
            'country': country,
            'company': display_name,
            'open_vacancies': len(postings),
            'with_salary_count': with_salary,
            'top_professions_json': top_profs,
            'reconstructed': reconstructed,
        })

    ranked.sort(key=lambda item: (-item['open_vacancies'], item['company']))
    return ranked[:limit]


def _replace_day(connection: sa.Connection, table: sa.Table, country: str, day: date, rows: list[dict]) -> int:
    connection.execute(sa.delete(table).where(table.c.day == day, table.c.country == country))
    if not rows:
        return 0
    connection.execute(sa.insert(table), rows)
    return len(rows)


def _replace_week(connection: sa.Connection, country: str, week_start: date, rows: list[dict]) -> int:
    connection.execute(
        sa.delete(company_weekly).where(
            company_weekly.c.week_start == week_start,
            company_weekly.c.country == country,
        )
    )
    if not rows:
        return 0
    connection.execute(sa.insert(company_weekly), rows)
    return len(rows)


def _keep_closed(connection: sa.Connection, country: str, day: date, rows: list[dict]) -> list[dict]:
    """`rows` with the closures an earlier run of the same day counted: it deleted those postings, so this one cannot."""
    table = profession_metrics_daily
    earlier = {row.profession: row for row in connection.execute(
        sa.select(table.c.profession, table.c.closed_vacancies, table.c.median_days_open)
        .where(table.c.country == country, table.c.day == day))}
    return [{**row, 'closed_vacancies': before.closed_vacancies, 'median_days_open': before.median_days_open}
            if (before := earlier.get(row['profession'])) and before.closed_vacancies > row['closed_vacancies'] else row
            for row in rows]


def _keep_week(connection: sa.Connection, country: str, week_start: date, rows: list[dict]) -> list[dict]:
    """This week's `rows` with the larger numbers of its earlier days: hh postings go as soon as they close."""
    earlier = [dict(row._mapping) for row in connection.execute(
        sa.select(company_weekly).where(company_weekly.c.country == country, company_weekly.c.week_start == week_start))]
    best = {employer_key(row['company']): row for row in earlier}
    for row in rows:
        key = employer_key(row['company'])
        if key not in best or row['open_vacancies'] >= best[key]['open_vacancies']:
            best[key] = row
    return sorted(best.values(), key=lambda row: (-row['open_vacancies'], row['company']))[:TOP_COMPANIES_WEEKLY]


def _stored_days(connection: sa.Connection, table: sa.Table, country: str) -> set[date]:
    result = connection.execute(sa.select(table.c.day).where(table.c.country == country).distinct())
    return {row.day.date() if isinstance(row.day, datetime) else row.day for row in result}


def _stored_weeks(connection: sa.Connection, country: str) -> set[date]:
    result = connection.execute(
        sa.select(company_weekly.c.week_start).where(company_weekly.c.country == country).distinct()
    )
    return {row.week_start.date() if isinstance(row.week_start, datetime) else row.week_start for row in result}


def record_analytics(
    connection: sa.Connection,
    countries: Iterable[str],
    now: datetime,
    *,
    rebuild: bool = False,
    hh_complete: bool = False,
) -> dict[str, int]:
    """Write today's analytics snapshots and reconstruct missing earlier days/weeks from stored vacancies.

    Call BEFORE `purge_unseen` so archived hh postings are accurately counted in today's `closed_vacancies` and
    `median_days_open`. Existing historical days are never overwritten unless `rebuild=True`.
    """
    today = market_day(now)
    current_week = week_monday(today)
    lock_daily_tables(connection)
    totals = {'salary': 0, 'breakdown': 0, 'metrics': 0, 'companies': 0}

    for country in countries:
        all_rows = list_analytics_postings(country, connection)
        if not all_rows:
            continue
        start = min(market_day(row['first_seen_at']) for row in all_rows)
        days = [start + timedelta(days=offset) for offset in range((today - start).days + 1)]

        stored_salary = _stored_days(connection, salary_daily, country)
        stored_breakdown = _stored_days(connection, market_breakdown_daily, country)
        stored_metrics = _stored_days(connection, profession_metrics_daily, country)
        stored_weeks = _stored_weeks(connection, country)

        for day in days:
            need_salary = day == today or rebuild or day not in stored_salary
            need_breakdown = day == today or rebuild or day not in stored_breakdown
            need_metrics = day == today or rebuild or day not in stored_metrics
            if not (need_salary or need_breakdown or need_metrics):
                continue
            reconstructed = day != today
            open_rows = open_on(all_rows, day)
            if need_salary:
                totals['salary'] += _replace_day(
                    connection, salary_daily, country, day,
                    compute_salary_daily(open_rows, day, country, reconstructed),
                )
            if need_breakdown:
                totals['breakdown'] += _replace_day(
                    connection, market_breakdown_daily, country, day,
                    compute_breakdown_daily(open_rows, day, country, reconstructed),
                )
            if need_metrics:
                metrics = compute_profession_metrics_daily(
                    all_rows, open_rows, day, country, reconstructed,
                    is_today=(day == today), hh_complete=hh_complete,
                )
                if day == today:
                    metrics = _keep_closed(connection, country, day, metrics)
                totals['metrics'] += _replace_day(connection, profession_metrics_daily, country, day, metrics)

        first_week = week_monday(start)
        week = first_week
        while week <= current_week:
            if week == current_week or rebuild or week not in stored_weeks:
                reconstructed_week = week != current_week
                rows = compute_company_weekly(all_rows, week, country, reconstructed_week, today=today)
                if week == current_week and not rebuild:
                    rows = _keep_week(connection, country, week, rows)
                totals['companies'] += _replace_week(connection, country, week, rows)
            week += timedelta(days=7)

    return totals
