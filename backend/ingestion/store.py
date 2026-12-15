"""Write vacancies to careerflow.vacancies and drop the ones no source has listed for a while."""
from collections.abc import Iterable
from dataclasses import asdict, replace
from datetime import datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from infrastructure.database import vacancies
from ingestion.record import Vacancy

RETENTION = timedelta(days=90)
BATCH = 500


def merge_duplicates(items: Iterable[Vacancy]) -> list[Vacancy]:
    """One row per (source, source_id); a job found by several country searches keeps every country.

    Every run searches all configured countries, so the merged list replaces the stored one.
    """
    merged: dict[tuple[str, str], Vacancy] = {}
    for item in items:
        key = (item.source, item.source_id)
        if key in merged:
            countries = tuple(sorted(set(merged[key].eligible_countries) | set(item.eligible_countries)))
            item = replace(merged[key], eligible_countries=countries)
        merged[key] = item
    return list(merged.values())


def upsert(connection: sa.Connection, items: list[Vacancy], seen_at: datetime) -> int:
    for start in range(0, len(items), BATCH):
        rows = [_row(item, seen_at) for item in items[start:start + BATCH]]
        statement = insert(vacancies)
        updated = {column: statement.excluded[column] for column in rows[0]
                   if column not in {'source', 'source_id', 'first_seen_at'}}
        connection.execute(statement.on_conflict_do_update(index_elements=['source', 'source_id'], set_=updated), rows)
    return len(items)


def purge(connection: sa.Connection, now: datetime) -> int:
    result = connection.execute(sa.delete(vacancies).where(vacancies.c.last_seen_at < now - RETENTION))
    return result.rowcount or 0


def _row(item: Vacancy, seen_at: datetime) -> dict:
    row = asdict(item)
    row['skills'] = list(item.skills)
    row['nice_skills'] = list(item.nice_skills)
    row['eligible_countries'] = list(item.eligible_countries)
    row['first_seen_at'] = seen_at
    row['last_seen_at'] = seen_at
    return row
