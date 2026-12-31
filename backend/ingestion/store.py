"""Write vacancies to careerflow.vacancies and drop the ones no source has listed for a while."""
import sys
from collections.abc import Iterable
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DataError

from domain.postings import day_start, market_day
from infrastructure.tables import vacancies
from ingestion.record import Vacancy

RETENTION = timedelta(days=90)
BATCH = 500
CARRY_DAYS = 3  # as analytics.CLOSE_GRACE_DAYS: a posting unseen for longer is taken for closed


def merge_duplicates(items: Iterable[Vacancy]) -> list[Vacancy]:
    """One row per (source, source_id); a job found by several country searches keeps every country.

    Every run searches all configured countries, so the merged list replaces the stored one.
    """
    merged: dict[tuple[str, str], Vacancy] = {}
    for item in items:
        key = (item.source, item.source_id)
        if key in merged:
            # Each country search judges the posting for its own candidates: a Moscow office job is "not open" to the
            # Kazakhstan search and in Russia to the Russian one. The merged row keeps what any search found.
            first = merged[key]
            item = replace(first, eligible_countries=tuple(sorted(set(first.eligible_countries) | set(item.eligible_countries))),
                           worldwide=first.worldwide or item.worldwide,
                           location_country=first.location_country or item.location_country,
                           location_city=first.location_city or item.location_city)
        merged[key] = item
    return list(merged.values())


def upsert(connection: sa.Connection, items: list[Vacancy], seen_at: datetime, partial_column: bool = True,
           gross_column: bool = True) -> int:
    """Insert new postings and refresh stored ones. A posting stored with a text it no longer carries (the texts
    of sources other than Himalayas are not kept since December 2026) loses it here.

    A posting the database refuses (a value too long or out of range) is reported and left out: a run takes over an
    hour, and one such row used to throw all of it away. Returns the number of rows written."""
    written = 0
    for start in range(0, len(items), BATCH):
        rows = [_row(item, seen_at) for item in items[start:start + BATCH]]
        if not partial_column:  # 0019_skills_partial not migrated yet: the run stores no partial postings then
            for row in rows:
                row.pop('skills_partial', None)
        if not gross_column:  # 0025_vacancy_salary_gross not migrated yet
            for row in rows:
                row.pop('salary_gross', None)
        statement = insert(vacancies)
        updated = {column: statement.excluded[column] for column in rows[0]
                   if column not in {'source', 'source_id', 'first_seen_at'}}
        statement = statement.on_conflict_do_update(index_elements=['source', 'source_id'], set_=updated)
        try:
            with connection.begin_nested():
                connection.execute(statement, rows)
            written += len(rows)
        except DataError:
            for row in rows:
                try:
                    with connection.begin_nested():
                        connection.execute(statement, [row])
                    written += 1
                except DataError as error:
                    print(f"skipped {row['source']} {row['source_id'][:80]}: {str(error.orig).splitlines()[0]}", file=sys.stderr)
    return written


def purge(connection: sa.Connection, now: datetime) -> int:
    result = connection.execute(sa.delete(vacancies).where(vacancies.c.last_seen_at < now - RETENTION))
    return result.rowcount or 0


def purge_unseen(connection: sa.Connection, source: str, seen_at: datetime, url_prefixes: Iterable[str] | None = None) -> int:
    """Delete `source`'s postings this run did not see (for sources whose terms require closed postings to go).
    With `url_prefixes`, only postings whose link starts with one of them: the sites this run read in full."""
    conditions = [vacancies.c.source == source, vacancies.c.last_seen_at < seen_at]
    if url_prefixes is not None:
        conditions.append(sa.or_(*[vacancies.c.url.startswith(prefix) for prefix in url_prefixes]))
    result = connection.execute(sa.delete(vacancies).where(*conditions))
    return result.rowcount or 0


def read_in_full(connection: sa.Connection, source: str, seen_at: datetime, url_prefixes: Iterable[str]) -> bool:
    """Whether this run saw at least half as many postings of every site as were stored before it. A market does not halve
    in a night: fewer means that the source answered in part, and `purge_unseen` would delete postings that are open."""
    for prefix in url_prefixes:
        seen, before = connection.execute(sa.select(
            sa.func.count().filter(vacancies.c.last_seen_at >= seen_at),
            sa.func.count().filter(vacancies.c.first_seen_at < seen_at),
        ).where(vacancies.c.source == source, vacancies.c.url.startswith(prefix))).one()
        if seen < before / 2:
            return False
    return True


def carry_over(connection: sa.Connection, source: str, now: datetime, reread_before: date | None = None) -> int:
    """Count the postings of a `source` that failed today as open for one more day: those of the last day it was read.
    Without this a night of a broken source is stored as a fall of the market, and the site loses its postings for a day.

    At most CARRY_DAYS days in a row. How many have passed is kept in the microseconds of `last_seen_at`: a run writes whole
    seconds, a carried posting has 1, 2 or 3 microseconds on top. Of postings last seen before `reread_before` the text is
    still to be read by newer rules, so they are marked partial. Returns how many were carried."""
    latest = connection.scalar(sa.select(sa.func.max(vacancies.c.last_seen_at)).where(
        vacancies.c.source == source, vacancies.c.last_seen_at < now))
    if latest is None or market_day(latest) == market_day(now):
        return 0
    of_day = (vacancies.c.source == source, vacancies.c.last_seen_at >= day_start(market_day(latest)), vacancies.c.last_seen_at < now)
    carried = 0
    for seen in connection.scalars(sa.select(vacancies.c.last_seen_at).where(*of_day).distinct()).all():
        days = seen.microsecond if seen.microsecond <= CARRY_DAYS else 0
        if days == CARRY_DAYS:
            continue
        values: dict = {'last_seen_at': now + timedelta(microseconds=days + 1)}
        if reread_before and market_day(seen) < reread_before:
            values['skills_partial'] = True
        carried += connection.execute(
            sa.update(vacancies).where(vacancies.c.source == source, vacancies.c.last_seen_at == seen).values(**values)).rowcount or 0
    return carried


def stored_skills(connection: sa.Connection, source: str) -> dict[str, tuple[tuple[str, ...], ...]]:
    """source_id -> (skills, nice skills, countries that may apply) of `source`'s stored postings, so a run reads only
    new postings in full and keeps what was read from the text of the others."""
    query = sa.select(vacancies.c.source_id, vacancies.c.skills, vacancies.c.nice_skills,
                      vacancies.c.eligible_countries).where(vacancies.c.source == source)
    if partial_column(connection):  # postings read from a snippet only are read in full again
        query = query.where(vacancies.c.skills_partial.is_(False))
    return {row.source_id: (tuple(row.skills or ()), tuple(row.nice_skills or ()), tuple(row.eligible_countries or ()))
            for row in connection.execute(query)}


def stored_before(connection: sa.Connection, source: str, day: date) -> set[str]:
    """source_id of `source`'s postings no run has seen since `day`: their skills were found by the rules before it."""
    rows = connection.execute(sa.select(vacancies.c.source_id, vacancies.c.last_seen_at).where(vacancies.c.source == source))
    return {row.source_id for row in rows if market_day(row.last_seen_at) < day}


def _row(item: Vacancy, seen_at: datetime) -> dict:
    row = asdict(item)
    row['skills'] = list(item.skills)
    row['nice_skills'] = list(item.nice_skills)
    row['eligible_countries'] = list(item.eligible_countries)
    row['first_seen_at'] = seen_at
    row['last_seen_at'] = seen_at
    return row


def partial_column(connection: sa.Connection) -> bool:
    """Whether careerflow.vacancies has skills_partial (migration 0019)."""
    return any(column['name'] == 'skills_partial'
               for column in sa.inspect(connection).get_columns('vacancies', schema='careerflow'))


def gross_column(connection: sa.Connection) -> bool:
    """Whether careerflow.vacancies has salary_gross (migration 0025)."""
    return any(column['name'] == 'salary_gross'
               for column in sa.inspect(connection).get_columns('vacancies', schema='careerflow'))
