"""Collect vacancies from every source and store them.

    uv run python -m ingestion.run --dry-run       # fetch and classify, print a summary, write nothing
    uv run python -m ingestion.run                 # also upsert into careerflow.vacancies (needs DATABASE_URL)

A failing source is reported and skipped, so one broken API does not stop the others.
"""
import argparse
import sys
from collections import Counter
from datetime import datetime, timezone

import httpx

from ingestion.record import Vacancy
from ingestion.sources import freehire, himalayas, remoteok
from ingestion.store import merge_duplicates, purge, upsert

COUNTRIES = ('KZ',)  # candidate countries to collect jobs for; extend to add a country
USER_AGENT = 'CareerFlow vacancy collector (+https://careerflow.live)'


def collect(client: httpx.Client, sources: set[str]) -> tuple[list[Vacancy], dict[str, Counter], list[str]]:
    jobs: list[Vacancy] = []
    stats: dict[str, Counter] = {}
    failures: list[str] = []
    feeds = []
    if 'himalayas' in sources:
        feeds += [(himalayas, lambda country=country: himalayas.fetch(client, country)) for country in COUNTRIES]
    if 'freehire' in sources:
        feeds += [(freehire, lambda country=country: freehire.fetch(client, country)) for country in COUNTRIES]
    if 'remoteok' in sources:
        feeds.append((remoteok, lambda: remoteok.fetch(client)))
    for module, fetch in feeds:
        counter = stats.setdefault(module.NAME, Counter())
        try:
            for raw in fetch():
                counter['fetched'] += 1
                item = module.parse(raw)
                if item:
                    counter[item.profession] += 1
                    jobs.append(item)
        except httpx.HTTPError as error:
            failures.append(f'{module.NAME}: {error}')
    return merge_duplicates(jobs), stats, failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--dry-run', action='store_true', help='do not write to the database')
    parser.add_argument('--sources', default='himalayas,remoteok,freehire', help='comma-separated source names')
    parser.add_argument('--rebuild-history', action='store_true',
                        help='recount every stored day of market history from the stored vacancies')
    args = parser.parse_args(argv)

    with httpx.Client(timeout=30, headers={'User-Agent': USER_AGENT}, follow_redirects=True) as client:
        jobs, stats, failures = collect(client, set(args.sources.split(',')))
    for source, counter in stats.items():
        kept = sum(value for key, value in counter.items() if key != 'fetched')
        print(f"{source}: fetched {counter['fetched']}, kept {kept}: "
              + ', '.join(f'{name} {count}' for name, count in sorted(counter.items()) if name != 'fetched'))
    print(f'{len(jobs)} unique vacancies')

    if not args.dry_run and jobs:
        from infrastructure.database import get_connection

        now = datetime.now(timezone.utc)
        with get_connection() as connection:
            written = upsert(connection, jobs, now)
            removed = purge(connection, now)
        print(f'stored {written}, removed {removed} not seen for 90 days')
        from ingestion import courses as ingestion_courses, history
        from sqlalchemy.exc import SQLAlchemyError

        with get_connection() as connection:  # its own transaction: a failure here keeps the vacancies stored
            print(f'market history: {history.record(connection, COUNTRIES, now, rebuild=args.rebuild_history)} daily rows written')
        try:
            with get_connection() as connection:  # skips cleanly if 0007_skill_courses is not migrated yet
                print(f'skill courses: {ingestion_courses.refresh(connection, COUNTRIES, now)} rows written')
        except SQLAlchemyError as error:
            print(f'skill courses skipped ({type(error).__name__})', file=sys.stderr)
        try:
            from application.usage import RETENTION
            from infrastructure.database import purge_usage_events
            with get_connection() as connection:  # skips cleanly if 0008_usage_events is not migrated yet
                print(f'usage events: {purge_usage_events(now - RETENTION, connection)} older than '
                      f'{RETENTION.days} days removed')
        except SQLAlchemyError as error:
            print(f'usage events purge skipped ({type(error).__name__})', file=sys.stderr)
    for failure in failures:
        print(f'FAILED {failure}', file=sys.stderr)
    # Fail the run only when nothing at all could be collected.
    return 1 if failures and not jobs else 0


if __name__ == '__main__':
    raise SystemExit(main())
