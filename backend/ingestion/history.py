"""Daily market history: how many vacancies were open and new on each day, per profession and skill.

Vacancies are deleted 90 days after they stop appearing, so without this table the history of demand
would be lost. Only current postings count (domain.postings): a posting is open on a day while it is listed
and at most STALE_AFTER old, and reposts of one company and title count once. Each run writes today's counts, overwriting an earlier run of the same day. Days before
the table existed are reconstructed once from the vacancies still stored: a vacancy counts as open on
every day from its first to its last sighting. Those rows are marked `reconstructed` and undercount
vacancies already purged. A stored day is never rewritten, except today's; a day the job missed is
reconstructed by the next run.

Developers of one language (domain.languages) have rows of their own next to the professions', so the rows of all
professions are summed without them. Their history starts with the first run that counts them: hh.kz postings go as soon
as they close, so earlier days counted now would show growth that never was.
"""
from collections import Counter
from collections.abc import Collection, Iterable
from datetime import date, datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from domain.languages import counted_as
from domain.postings import MARKETS, STALE_AFTER, distinct_postings, eligibility, listed_at, market_day, posted_at
from infrastructure.market_store import _open_to, list_place_postings
from infrastructure.tables import PLACE_CODES, POSTING_ORDER, vacancies, vacancy_days

WRITE_LOCK = 0x6361726565  # the advisory lock of the daily tables: any number no other lock of this database uses
TOTAL = ''  # the skill value of a profession's own row
Key = tuple[str, str]  # (profession, skill)


def lock_daily_tables(connection: sa.Connection) -> None:
    """Let one run at a time replace days, until its transaction ends: two of them insert the same rows and one breaks."""
    if connection.dialect.name == 'postgresql':
        connection.execute(sa.select(sa.func.pg_advisory_xact_lock(WRITE_LOCK)))


def open_on(rows: Iterable[dict], day: date) -> list[dict]:
    """The postings listed on `day` and not stale then, reposts once."""
    return distinct_postings(
        row for row in rows if market_day(row['first_seen_at']) <= day <= market_day(row['last_seen_at'])
        and market_day(posted_at(row)) >= day - STALE_AFTER)


PLACES = {'KZ': 'kazakhstan', 'RU': 'russia'}


def place_counts(rows: Iterable[dict], markets: dict[str, list[dict]], day: date) -> dict[str, int]:
    """Postings open on `day`, by place: in Kazakhstan, in Russia, or remote and open to either.

    Each country is counted within its own of the `markets`, as its market page counts it: a job listed in both is one in
    each, not one of whichever copy is newer. The remote ones are counted once for the two."""
    counts = {PLACES[country]: sum(row['location_country'] == country for row in open_on(own, day)) for country, own in markets.items()}
    return {**counts, 'remote': sum(row['location_country'] not in PLACES for row in open_on(rows, day))}


def places_by_day(rows: list[dict], today: date, skip: Collection[date] = ()) -> list[dict]:
    """`place_counts` of every day since the oldest stored posting but those to `skip`, all marked reconstructed but `today`."""
    if not rows:
        return []
    markets = {country: [row for row in rows if eligibility(row, country)] for country in PLACES}
    start = min(market_day(row['first_seen_at']) for row in rows)
    days = [start + timedelta(days=offset) for offset in range((today - start).days + 1)]
    return [{'day': day, **place_counts(rows, markets, day), 'reconstructed': day != today} for day in days if day not in skip]


def record_places(connection: sa.Connection, now: datetime, rebuild: bool = False) -> int:
    """Write today's `place_counts` and those of earlier days that have none. Call it after collecting every market:
    the postings of a market left out were not seen today and would count as closed. Returns rows written."""
    today = market_day(now)
    lock_daily_tables(connection)
    stored = {row.day for row in connection.execute(
        sa.select(vacancy_days.c.day).where(vacancy_days.c.country.in_(PLACE_CODES.values())).distinct())}
    written = 0
    for point in places_by_day(list_place_postings(MARKETS, connection), today, skip=() if rebuild else stored - {today}):
        day = point['day']
        for place, code in PLACE_CODES.items():
            written += _write(connection, code, day, {(TOTAL, TOTAL): (point[place], 0)}, point['reconstructed'])
    return written


def daily_counts(rows: Iterable[dict], day: date) -> dict[Key, tuple[int, int]]:
    """(open, new) per (profession, skill) and per (profession, TOTAL) for one day, languages included."""
    open_count: Counter = Counter()
    new_count: Counter = Counter()
    for row in open_on(rows, day):
        first = market_day(listed_at(row))
        keys = [(name, skill) for name in counted_as(row) for skill in dict.fromkeys((TOTAL, *(row['skills'] or ())))]
        open_count.update(keys)
        if first == day:
            new_count.update(keys)
    return {key: (count, new_count[key]) for key, count in open_count.items()}


def record(connection: sa.Connection, countries: Iterable[str], now: datetime, rebuild: bool = False) -> int:
    """Write today's counts for every country and reconstruct missing earlier days. Returns rows written.

    With `rebuild`, every day back to the oldest stored vacancy is recounted, e.g. after the counting rules change.
    Days older than the stored vacancies keep their rows."""
    today = market_day(now)
    lock_daily_tables(connection)
    written = 0
    for country in countries:
        rows = [dict(row._mapping) for row in connection.execute(
            sa.select(vacancies.c.profession, vacancies.c.skills, vacancies.c.company, vacancies.c.title,
                      vacancies.c.published_at, vacancies.c.first_seen_at, vacancies.c.last_seen_at)
            .where(_open_to(country)).order_by(*POSTING_ORDER))]
        if not rows:
            continue
        stored = {row.day for row in connection.execute(
            sa.select(vacancy_days.c.day).where(vacancy_days.c.country == country).distinct())}
        start = min(market_day(row['first_seen_at']) for row in rows)
        days = [start + timedelta(days=offset) for offset in range((today - start).days + 1)]
        for day in days:
            if day != today and day in stored and not rebuild:
                continue
            counts = daily_counts(rows, day)
            written += _write(connection, country, day, counts, reconstructed=day != today)
    return written


def day_rows(country: str, day: date, counts: dict[Key, tuple[int, int]], reconstructed: bool) -> list[dict]:
    """The stored rows of a day's `daily_counts`: one per profession, its skills inside."""
    rows = {profession: {'country': country, 'day': day, 'profession': profession, 'open_vacancies': open_, 'new_vacancies': new,
                         'reconstructed': reconstructed, 'skills': {}, 'new_skills': {}}
            for (profession, skill), (open_, new) in counts.items() if skill == TOTAL}
    for (profession, skill), (open_, new) in counts.items():
        if skill != TOTAL:
            rows[profession]['skills'][skill] = open_
            if new:
                rows[profession]['new_skills'][skill] = new
    return list(rows.values())


def _write(connection: sa.Connection, country: str, day: date, counts: dict[Key, tuple[int, int]], reconstructed: bool) -> int:
    rows = day_rows(country, day, counts, reconstructed)
    if not rows:
        return 0
    connection.execute(sa.delete(vacancy_days).where(vacancy_days.c.day == day, vacancy_days.c.country == country))
    connection.execute(insert(vacancy_days), rows)
    return len(rows)
