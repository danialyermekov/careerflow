"""Reads the collected vacancies and the daily market history."""
from datetime import date, datetime
from typing import Any

import sqlalchemy as sa

from domain.languages import LANGUAGES, is_counted_as, professions_of
from domain.postings import STALE_AFTER, day_start, distinct_postings, market_day
from infrastructure import database
from infrastructure.market_rows import MarketPostingRow, VacancyRow
from infrastructure.tables import (
    INDEXED_URL, PLACE_CODES, POSTING_ORDER, company_weekly, market_breakdown_daily, profession_metrics_daily,
    salary_daily, vacancies, vacancy_days,
)


def _open_to(country: str):
    return sa.or_(vacancies.c.worldwide, vacancies.c.location_country == country,
                  sa.cast(vacancies.c.eligible_countries, sa.Text).contains(f'"{country}"'))


def _fresh(at: datetime):
    """Postings that still count on the day of `at`: published at most STALE_AFTER days before it (domain.postings)."""
    day = day_start(market_day(at))
    return sa.func.coalesce(vacancies.c.published_at, vacancies.c.first_seen_at) >= day - STALE_AFTER


def _open_now(conn: sa.Connection, country: str, since: datetime) -> list:
    """Conditions for the postings open now: listed on the latest collected day (and not before `since`) and not
    stale on that day. The market snapshot, the history's last day, vacancy matches, profession pages and the
    junior page all count this same set, so they show one number."""
    latest = conn.scalar(sa.select(sa.func.max(vacancies.c.last_seen_at)).where(_open_to(country)))
    if latest is None:
        return [sa.false()]
    start = day_start(market_day(latest))
    return [vacancies.c.last_seen_at >= max(start, since), _fresh(latest), _open_to(country)]


_OPTIONAL_VACANCY_COLUMNS = frozenset({'location_city', 'work_format', 'skills_partial', 'salary_gross'})


def _execute_vacancy_select(conn: sa.Connection, columns: list, build_query):
    """Run a vacancy SELECT, falling back without newly added optional columns if migration 0017 is not yet applied."""
    try:
        return conn.execute(build_query(columns)).all()
    except (sa.exc.ProgrammingError, sa.exc.OperationalError) as error:
        msg = str(error).lower()
        if not any(col in msg for col in _OPTIONAL_VACANCY_COLUMNS):
            raise
        conn.rollback()
        safe_columns = [c for c in columns if c.name not in _OPTIONAL_VACANCY_COLUMNS]
        return conn.execute(build_query(safe_columns)).all()


_EXCLUDED_RECENT_COLUMNS = frozenset({'description', 'skills_partial'})


def list_recent_vacancies(profession: str | None, country: str, since: datetime) -> list[Any]:
    """Postings of a profession or language (every profession for None) open now (`_open_now`) that a resident of `country`
    can apply to.

    Stale postings are left out and reposts of one company and title count once (domain.postings)."""
    with database.get_engine().connect() as conn:
        conditions = _open_now(conn, country, since)
        if profession is not None:
            conditions.append(vacancies.c.profession.in_(professions_of(profession)))
        columns = [column for column in vacancies.c if column.name not in _EXCLUDED_RECENT_COLUMNS]
        rows = _execute_vacancy_select(
            conn,
            columns,
            lambda cols: sa.select(*cols).where(*conditions)
            .order_by(vacancies.c.published_at.desc().nulls_last(), *POSTING_ORDER).limit(8000 if profession else 40000),
        )
        found = distinct_postings(VacancyRow(row._mapping) for row in rows)
        return [row for row in found if is_counted_as(row, profession)] if profession in LANGUAGES else found


def list_vacancy_skills(country: str, since: datetime) -> list[dict]:
    """Profession and required skills of every posting open now (`_open_now`) that a resident of `country` can apply to."""
    with database.get_engine().connect() as conn:
        query = sa.select(vacancies.c.profession, vacancies.c.skills, vacancies.c.company, vacancies.c.title,
                          vacancies.c.published_at, vacancies.c.first_seen_at).where(
            *_open_now(conn, country, since)).order_by(*POSTING_ORDER)
        return [{'profession': row['profession'], 'skills': row['skills']}
                for row in distinct_postings(dict(row._mapping) for row in conn.execute(query))]


def list_source_first_seen(country: str) -> dict[str, datetime]:
    """When each source was first collected: the earliest stored posting open to `country`, or the first day the daily
    breakdown counts the source, since hh's postings are deleted as they close and the earliest one moves on."""
    query = (sa.select(vacancies.c.source, sa.func.min(vacancies.c.first_seen_at).label('first_seen_at'))
             .where(_open_to(country))
             .group_by(vacancies.c.source))
    with database.get_engine().connect() as conn:
        first = {row['source']: database.aware(row['first_seen_at'])
                 for row in conn.execute(query).mappings() if row['first_seen_at'] is not None}
        table = market_breakdown_daily
        for source, day in conn.execute(sa.select(table.c.value, sa.func.min(table.c.day)).where(
                table.c.country == country, table.c.dimension == 'source', table.c.profession == '').group_by(table.c.value)):
            counted = day_start(_normalize_date(day))
            if source in first and market_day(first[source]) > market_day(counted):
                first[source] = counted
    return first


def list_open_by_place(since: date) -> list[dict]:
    """Open postings of both markets on each day from `since`, by place (PLACE_CODES)."""
    places = {code: place for place, code in PLACE_CODES.items()}
    query = sa.select(vacancy_days.c.day, vacancy_days.c.country, vacancy_days.c.open_vacancies,
                      vacancy_days.c.reconstructed).where(
        vacancy_days.c.country.in_(places), vacancy_days.c.day >= since)
    days: dict[date, dict] = {}
    with database.get_engine().connect() as conn:
        for row in conn.execute(query):
            day = row.day.date() if isinstance(row.day, datetime) else row.day
            point = days.setdefault(day, {'day': day, **dict.fromkeys(PLACE_CODES, 0), 'reconstructed': False})
            point[places[row.country]] = row.open_vacancies
            point['reconstructed'] = point['reconstructed'] or bool(row.reconstructed)
    return [days[day] for day in sorted(days)]


def list_place_postings(countries: tuple[str, ...], conn: sa.Connection | None = None) -> list[dict]:
    """Every stored posting open to one of `countries`, with the fields that decide the days and the place it counts in."""
    query = sa.select(vacancies.c.profession, vacancies.c.company, vacancies.c.title, vacancies.c.location_country,
                      vacancies.c.worldwide, vacancies.c.eligible_countries,
                      vacancies.c.published_at, vacancies.c.first_seen_at, vacancies.c.last_seen_at).where(
        sa.or_(*(_open_to(country) for country in countries))).order_by(*POSTING_ORDER)
    if conn is not None:
        return [dict(row._mapping) for row in conn.execute(query)]
    with database.get_engine().connect() as own:
        return [dict(row._mapping) for row in own.execute(query)]


def market_data_version(country: str) -> tuple:
    """A value that changes whenever the collector writes or deletes postings of `country`, or writes its daily counts."""
    postings = sa.select(sa.func.max(vacancies.c.last_seen_at), sa.func.count()).where(_open_to(country))
    daily = sa.select(sa.func.max(vacancy_days.c.day), sa.func.sum(vacancy_days.c.open_vacancies)).where(
        vacancy_days.c.country.in_((country, *PLACE_CODES.values())))
    with database.get_engine().connect() as conn:
        return (*conn.execute(postings).one(), *conn.execute(daily).one())


def list_market_postings(country: str, since: datetime) -> list[Any]:
    """Every stored posting listed since `since` that a resident of `country` can apply to, with the fields the
    market page filters and counts by. Stale postings are kept: whether one counts depends on the day."""
    columns = [
        vacancies.c.source, vacancies.c.profession, vacancies.c.skills, vacancies.c.company,
        vacancies.c.title, vacancies.c.seniority, vacancies.c.experience, vacancies.c.location_country,
        vacancies.c.published_at, vacancies.c.first_seen_at, vacancies.c.last_seen_at,
    ]
    with database.get_engine().connect() as conn:
        rows = conn.execute(sa.select(*columns).where(vacancies.c.last_seen_at >= since, _open_to(country))
                            .order_by(*POSTING_ORDER)).all()
        return [MarketPostingRow(row._mapping) for row in rows]


def list_market(country: str, profession: str | None, since) -> tuple[list[dict], list[dict], dict]:
    """Market history from `since` (a date) for the market page: per-profession daily totals, per-skill daily open
    counts (summed over professions) and a snapshot of the vacancies open on the latest collected day."""
    totals_query = sa.select(vacancy_days.c.day, vacancy_days.c.profession, vacancy_days.c.open_vacancies,
                             vacancy_days.c.new_vacancies, vacancy_days.c.reconstructed).where(
        vacancy_days.c.country == country, vacancy_days.c.day >= since)
    each = sa.func.jsonb_each_text if database.get_engine().dialect.name == 'postgresql' else sa.func.json_each
    skill = each(vacancy_days.c.skills).table_valued('key', 'value')
    skills_query = sa.select(vacancy_days.c.day, skill.c.key.label('skill'),
                             sa.func.sum(sa.cast(skill.c.value, sa.Integer)).label('open_vacancies')).select_from(
        vacancy_days.join(skill, sa.true())).where(vacancy_days.c.country == country, vacancy_days.c.day >= since)
    open_vacancies = [_open_to(country)]
    if profession:
        totals_query = totals_query.where(vacancy_days.c.profession == profession)
        skills_query = skills_query.where(vacancy_days.c.profession == profession)
        open_vacancies.append(vacancies.c.profession.in_(professions_of(profession)))
    else:  # the languages' postings are counted under their professions already
        totals_query = totals_query.where(vacancy_days.c.profession.not_in(LANGUAGES))
        skills_query = skills_query.where(vacancy_days.c.profession.not_in(LANGUAGES))
    skills_query = skills_query.group_by(vacancy_days.c.day, skill.c.key)
    with database.get_engine().connect() as conn:
        totals = [dict(row._mapping) for row in conn.execute(totals_query)]
        skills = [dict(row._mapping) for row in conn.execute(skills_query)]
        latest = conn.scalar(sa.select(sa.func.max(vacancies.c.last_seen_at)).where(_open_to(country)))
        snapshot = {'open': 0, 'country': 0, 'remote': 0, 'sources': {}}
        if latest is not None:
            start = day_start(market_day(latest))
            rows = conn.execute(sa.select(vacancies.c.location_country, vacancies.c.source, vacancies.c.profession,
                                          *([vacancies.c.skills] if profession in LANGUAGES else ()),
                                          vacancies.c.company, vacancies.c.title, vacancies.c.published_at,
                                          vacancies.c.first_seen_at)
                                .where(*open_vacancies, vacancies.c.last_seen_at >= start, _fresh(latest))
                                .order_by(*POSTING_ORDER))
            for row in distinct_postings(dict(row._mapping) for row in rows):
                if profession in LANGUAGES and not is_counted_as(row, profession):
                    continue
                snapshot['open'] += 1
                snapshot['country' if row['location_country'] == country else 'remote'] += 1
                snapshot['sources'][row['source']] = snapshot['sources'].get(row['source'], 0) + 1
    for row in totals + skills:
        if isinstance(row['day'], datetime):
            row['day'] = row['day'].date()
    return totals, skills, snapshot


def _normalize_date(value: Any) -> date:
    return value.date() if isinstance(value, datetime) else value


def list_analytics_postings(country: str, conn: sa.Connection | None = None) -> list[dict]:
    """Stored postings open to `country` with every column needed for daily/weekly analytics snapshots."""
    query = sa.select(
        vacancies.c.source, vacancies.c.source_id, vacancies.c.profession, vacancies.c.skills, vacancies.c.company, vacancies.c.title,
        vacancies.c.location_country, vacancies.c.location_city, vacancies.c.work_format,
        vacancies.c.is_remote, vacancies.c.worldwide, vacancies.c.eligible_countries,
        vacancies.c.seniority, vacancies.c.experience,
        vacancies.c.salary_min, vacancies.c.salary_max, vacancies.c.salary_currency, vacancies.c.salary_period,
        vacancies.c.published_at, vacancies.c.first_seen_at, vacancies.c.last_seen_at,
    ).where(_open_to(country)).order_by(*POSTING_ORDER)
    if conn is not None:
        return [dict(row._mapping) for row in conn.execute(query)]
    with database.get_engine().connect() as own:
        return [dict(row._mapping) for row in own.execute(query)]


def list_salary_daily(
    country: str,
    profession: str,
    level: str,
    since: date,
    currency: str | None = None,
) -> list[dict]:
    """Daily salary snapshot rows from `since` for one `(country, profession, level)` segment."""
    query = sa.select(salary_daily).where(
        salary_daily.c.country == country,
        salary_daily.c.profession == profession,
        salary_daily.c.level == level,
        salary_daily.c.day >= since,
    ).order_by(salary_daily.c.day.asc(), salary_daily.c.currency.asc())
    if currency:
        query = query.where(salary_daily.c.currency.in_(('', currency.upper())))
    with database.get_engine().connect() as conn:
        rows = [dict(row._mapping) for row in conn.execute(query)]
    for row in rows:
        row['day'] = _normalize_date(row['day'])
    return rows


def list_market_breakdown_daily(
    country: str,
    dimension: str,
    profession: str,
    since: date,
) -> list[dict]:
    """Daily market breakdown rows from `since` for one `(country, dimension, profession)` slice."""
    query = sa.select(market_breakdown_daily).where(
        market_breakdown_daily.c.country == country,
        market_breakdown_daily.c.dimension == dimension,
        market_breakdown_daily.c.profession == profession,
        market_breakdown_daily.c.day >= since,
    ).order_by(market_breakdown_daily.c.day.asc(), market_breakdown_daily.c.value.asc())
    with database.get_engine().connect() as conn:
        rows = [dict(row._mapping) for row in conn.execute(query)]
    for row in rows:
        row['day'] = _normalize_date(row['day'])
    return rows


def list_segment_days(country: str, profession: str | None, segment: str, since: date) -> list[dict]:
    """Daily totals of one filtered view (`application.market_history.segment_name`) from `since`, in the shape
    `list_market` gives: of one profession or language, or of every profession. Empty when they are not kept yet."""
    table = market_breakdown_daily
    names = table.c.profession == profession if profession else table.c.profession.not_in(('', *LANGUAGES))
    query = sa.select(table.c.day, table.c.profession, table.c.open_vacancies, table.c.new_vacancies, table.c.reconstructed).where(
        table.c.country == country, table.c.dimension == 'segment', table.c.value == segment, names, table.c.day >= since)
    with database.get_engine().connect() as conn:
        return [{**row._mapping, 'day': _normalize_date(row.day)} for row in conn.execute(query)]


def list_profession_metrics_daily(country: str, profession: str, since: date) -> list[dict]:
    """Daily velocity and employer-breadth rows from `since` for one `(country, profession)` slice."""
    query = sa.select(profession_metrics_daily).where(
        profession_metrics_daily.c.country == country,
        profession_metrics_daily.c.profession == profession,
        profession_metrics_daily.c.day >= since,
    ).order_by(profession_metrics_daily.c.day.asc())
    with database.get_engine().connect() as conn:
        rows = [dict(row._mapping) for row in conn.execute(query)]
    for row in rows:
        row['day'] = _normalize_date(row['day'])
    return rows


def list_open_days(country: str, profession: str, since: date) -> dict[date, tuple[int, int]]:
    """Open and new vacancies of each day from `since`, of a profession or language ('': of all): the market page's own counts."""
    table = vacancy_days
    names = table.c.profession == profession if profession else table.c.profession.not_in(LANGUAGES)
    query = sa.select(table.c.day, sa.func.sum(table.c.open_vacancies), sa.func.sum(table.c.new_vacancies)).where(
        table.c.country == country, names, table.c.day >= since).group_by(table.c.day)
    with database.get_engine().connect() as conn:
        return {_normalize_date(day): (int(open_), int(new)) for day, open_, new in conn.execute(query)}


def list_company_weekly(country: str, since_week: date) -> list[dict]:
    """Weekly top-hiring-company snapshot rows from `since_week` for `country`."""
    query = sa.select(company_weekly).where(
        company_weekly.c.country == country,
        company_weekly.c.week_start >= since_week,
    ).order_by(company_weekly.c.week_start.asc(), company_weekly.c.open_vacancies.desc(), company_weekly.c.company.asc())
    with database.get_engine().connect() as conn:
        rows = [dict(row._mapping) for row in conn.execute(query)]
    for row in rows:
        row['week_start'] = _normalize_date(row['week_start'])
    return rows


def get_vacancy(source: str, source_id: str) -> dict | None:
    with database.get_connection() as conn:
        row = conn.execute(sa.select(vacancies).where(vacancies.c.source == source, vacancies.c.source_id == source_id)).mappings().first()
    return dict(row) if row else None


def find_vacancy(url: str, hh_id: str | None = None) -> dict | None:
    """A collected posting by its link, with or without the query string, or by its hh id."""
    base = url.split('#')[0].split('?')[0]
    match = sa.and_(sa.func.length(vacancies.c.url) <= INDEXED_URL,
                    sa.or_(vacancies.c.url == url, vacancies.c.url == base, vacancies.c.url.startswith(base + '?', autoescape=True)))
    if hh_id:
        match = sa.or_(match, sa.and_(vacancies.c.source == 'hh', vacancies.c.source_id == hh_id))
    with database.get_connection() as conn:
        row = conn.execute(sa.select(vacancies).where(match).limit(1)).mappings().first()
    return dict(row) if row else None
