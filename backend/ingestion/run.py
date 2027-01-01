"""Collect vacancies from every source and store them.

    uv run python -m ingestion.run --dry-run       # fetch and classify, print a summary, write nothing
    uv run python -m ingestion.run                 # also upsert into careerflow.vacancies (needs DATABASE_URL)
    uv run python -m ingestion.run --countries KZ,RU   # Russia's market too (hh.ru and freehire)

Countries are markets: Kazakhstan's comes from every source; Russia's from hh.ru and freehire only. A Russian
remote posting that is open to Kazakhstan counts in both, so Kazakhstan's market grows with Russia collected.

A failing source is reported and skipped, so one broken API does not stop the others: everything read is stored, and
the run then exits with 1 so that GitHub mails about it. hh needs HH_ACCESS_TOKEN
and HH_CONTACT_EMAIL (see ingestion/sources/hh.py); without them it is skipped and freehire's copies of hh
postings are kept instead.
"""
import argparse
import os
import sys
from collections import Counter
from collections.abc import Collection
from dataclasses import replace
from datetime import datetime, timezone

import httpx

from domain.postings import MARKETS
from ingestion.classify import SKILLS_SINCE, ai_or_ml, is_it_role
from ingestion.record import Vacancy
from ingestion.sources import freehire, hh, himalayas, remoteok
from ingestion.store import (
    carry_over, gross_column, merge_duplicates, partial_column, purge, purge_unseen, read_in_full, stored_before,
    stored_skills, upsert,
)

COUNTRIES = ('KZ',)  # markets collected by default; --countries adds Russia (RU)
SUPPORTED = ('KZ', 'RU')
KZ_ONLY = {'himalayas', 'remoteok'}  # remote boards read for Kazakhstan's candidates only
UNREADABLE_SHARE = 0.05  # more postings than this that cannot be read mean the source changed its format
UNMATCHED_TITLES = 60  # shown in the log for each hh role
HH_NEW_LIMIT = 6000  # postings read in full per run; the rest wait for the next runs (see hh.fetch)
USER_AGENT = 'CareerFlow vacancy collector (+https://careerflow.live)'


def collect(client: httpx.Client, sources: set[str], hh_api: hh.Client | None = None,
            hh_stored: dict | None = None, hh_unmatched: Counter | None = None, countries: tuple[str, ...] = COUNTRIES,
            hh_new_limit: int | None = None, hh_deferred: Counter | None = None, hh_partial: bool = False,
            hh_reread: Collection[str] = ()) -> tuple[list[Vacancy], dict[str, Counter], list[str]]:
    """Vacancies of every source in `sources`. hh is read only with `hh_api`; then freehire's copies of hh
    postings are skipped, since hh's own are more complete."""
    jobs: list[Vacancy] = []
    stats: dict[str, Counter] = {}
    failures: list[str] = []
    feeds = []
    with_hh = 'hh' in sources and hh_api is not None
    if with_hh and hh_api is not None:
        api = hh_api
        feeds.append((hh, hh.parse, lambda: hh.fetch(api, hh_stored, hh_unmatched, countries, hh_new_limit, hh_deferred, hh_partial, hh_reread)))
    if 'himalayas' in sources and 'KZ' in countries:
        feeds.append((himalayas, himalayas.parse, lambda: himalayas.fetch(client, 'KZ')))
    if 'freehire' in sources:
        skip = freehire.COLLECTED_DIRECTLY | ({hh.NAME} if with_hh else set())
        feeds += [(freehire, lambda job, skip=skip: freehire.parse(job, skip),
                   lambda country=country: freehire.fetch(client, country, skip_sources=skip)) for country in countries]
    if 'remoteok' in sources and 'KZ' in countries:
        feeds.append((remoteok, remoteok.parse, lambda: remoteok.fetch(client)))
    for module, parse, fetch in feeds:
        counter = stats.setdefault(module.NAME, Counter())
        before = counter['fetched']
        try:
            for raw in fetch():
                counter['fetched'] += 1
                try:
                    item = parse(raw)
                except (ValueError, KeyError, TypeError, AttributeError):  # one odd posting costs only itself
                    counter['unreadable'] += 1
                    continue
                if item:
                    item = replace(item, profession=ai_or_ml(item.profession, item.title, item.skills))
                if item and not is_it_role(item.profession, item.title, item.skills + item.nice_skills):
                    counter['not IT'] += 1
                    continue
                if item:
                    counter[item.profession] += 1
                    jobs.append(item)
            if counter['fetched'] == before:  # no source is ever empty: it has changed or blocks the collector
                failures.append(f'{module.NAME}: no postings at all')
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as error:
            # A stub page instead of JSON, or an answer of another shape, is that source's failure and nobody else's.
            failures.append(f'{module.NAME}: {type(error).__name__}: {error}')
    for source, counter in stats.items():
        if counter['unreadable'] > UNREADABLE_SHARE * counter['fetched']:
            failures.append(f"{source}: {counter['unreadable']} of {counter['fetched']} postings could not be read")
    return merge_duplicates(jobs), stats, failures


def hh_client(client: httpx.Client) -> hh.Client | None:
    token, contact = os.environ.get('HH_ACCESS_TOKEN', '').strip(), os.environ.get('HH_CONTACT_EMAIL', '').strip()
    return hh.Client(client, token, contact) if token and contact else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--dry-run', action='store_true', help='do not write to the database')
    parser.add_argument('--sources', default='hh,himalayas,remoteok,freehire', help='comma-separated source names')
    parser.add_argument('--countries', default=','.join(COUNTRIES), help=f'comma-separated markets: {", ".join(SUPPORTED)}')
    parser.add_argument('--hh-new-limit', type=int, default=HH_NEW_LIMIT,
                        help='hh postings read in full per run, 0 for no limit (default %(default)s)')
    parser.add_argument('--rebuild-history', action='store_true',
                        help='recount every stored day of market history from the stored vacancies')
    args = parser.parse_args(argv)

    sources = set(args.sources.split(','))
    countries = tuple(dict.fromkeys(code.strip().upper() for code in args.countries.split(',') if code.strip()))
    if not countries or set(countries) - set(SUPPORTED):
        parser.error(f'--countries takes {", ".join(SUPPORTED)}')
    deferred: Counter = Counter()
    with httpx.Client(timeout=30, headers={'User-Agent': USER_AGENT}, follow_redirects=True) as client:
        hh_api = hh_client(client) if 'hh' in sources else None
        if 'hh' in sources and hh_api is None:
            print('hh: skipped, HH_ACCESS_TOKEN or HH_CONTACT_EMAIL is not set')
        stored = {}
        reread: set[str] = set()
        partial = True  # postings beyond the read-in-full limit are still counted (needs 0019_skills_partial)
        has_gross = True  # needs 0025_vacancy_salary_gross
        if not args.dry_run:
            from infrastructure.database import get_connection
            with get_connection() as connection:
                partial = partial_column(connection)
                has_gross = gross_column(connection)
                if hh_api:
                    stored = stored_skills(connection, hh.NAME)
                    reread = stored_before(connection, hh.NAME, SKILLS_SINCE)
        if reread:
            print(f'hh: {len(reread)} stored postings to read again: the rules for skills changed on {SKILLS_SINCE}')
        unmatched: Counter = Counter()
        jobs, stats, failures = collect(client, sources, hh_api, stored, unmatched, countries,
                                        args.hh_new_limit or None, deferred, partial, reread)
    # Closed postings are deleted only after a full read of hh; one that could not be read would look closed.
    hh_complete = (hh_api is not None and not any(failure.startswith(f'{hh.NAME}:') for failure in failures)
                   and not stats.get(hh.NAME, Counter())['unreadable'])
    for source, counter in stats.items():
        kept = sum(value for key, value in counter.items() if key not in ('fetched', 'not IT', 'unreadable'))
        print(f"{source}: fetched {counter['fetched']}, kept {kept}: "
              + ', '.join(f'{name} {count}' for name, count in sorted(counter.items()) if name != 'fetched'))
    print(f'{len(jobs)} unique vacancies; by market: ' + ', '.join(
        f"{country} {sum(1 for job in jobs if job.worldwide or job.location_country == country or country in job.eligible_countries)}"
        for country in countries))
    if deferred:
        print(('hh: counted with skills from the search snippet, read in full by the next runs: ' if partial else
               'hh: left for the next runs (read-in-full limit reached): ')
              + ', '.join(f'{country} {count}' for country, count in deferred.items()))
    if unmatched:  # postings in hh's IT roles that fit no CareerFlow profession: candidates for new professions
        roles: Counter = Counter()
        for (role, _), count in unmatched.items():
            roles[role] += count
        print(f'hh: {sum(unmatched.values())} postings fit no profession; by hh role: '
              + ', '.join(f'{role} {count}' for role, count in roles.most_common()))
        for role, _ in roles.most_common():  # titles of this role that no rule knows: what to add, or to leave out
            titles = Counter({title: count for (named, title), count in unmatched.items() if named == role})
            print(f'hh: {role}: ' + '; '.join(f'{title} {count}' for title, count in titles.most_common(UNMATCHED_TITLES)))
    for source in sorted({job.source for job in jobs}):
        rows = [job for job in jobs if job.source == source]
        skills = Counter(skill for job in rows for skill in job.skills)
        print(f'{source}: {sum(1 for job in rows if job.skills)} with skills, '
              f'{sum(1 for job in rows if job.salary_min or job.salary_max)} with a salary, '
              f'{sum(1 for job in rows if job.location_country)} on-site, {len(skills)} distinct skills; top: '
              + ', '.join(f'{name} {count}' for name, count in skills.most_common(12)))

    if not args.dry_run and jobs:
        from infrastructure.database import get_connection
        from ingestion import history

        now = datetime.now(timezone.utc).replace(microsecond=0)  # see store.carry_over
        with get_connection() as connection:
            written = upsert(connection, jobs, now, partial_column=partial, gross_column=has_gross)
            hh_sites = [f'https://{hh.HOSTS[country]}/' for country in countries]
            if hh_complete and not read_in_full(connection, hh.NAME, now, hh_sites):
                hh_complete = False
                failures.append(f'{hh.NAME}: far fewer postings than last time, so none was deleted as closed')
            for source in sorted({failure.split(':')[0] for failure in failures}):
                carried = carry_over(connection, source, now, SKILLS_SINCE if source == hh.NAME and partial else None)
                print(f'{source}: failed, {carried} postings seen last time are still counted as open')
        if set(MARKETS) <= set(countries):
            with get_connection() as connection:  # before the purge: closed postings still count on their earlier days
                print(f'open by place: {history.record_places(connection, now, rebuild=args.rebuild_history)} rows written')
        from sqlalchemy.exc import SQLAlchemyError
        try:
            from ingestion import analytics as ingestion_analytics
            with get_connection() as connection:  # before purge_unseen: archived hh postings count in closed velocity
                counts = ingestion_analytics.record_analytics(
                    connection, countries, now, rebuild=args.rebuild_history, hh_complete=hh_complete,
                )
                print(
                    'market analytics: '
                    f"{counts['salary']} salary, {counts['breakdown']} breakdown, "
                    f"{counts['metrics']} metrics, {counts['companies']} company-weekly rows written"
                )
        except SQLAlchemyError as error:
            print(f'market analytics skipped ({type(error).__name__})', file=sys.stderr)
        with get_connection() as connection:
            removed = purge(connection, now)
            # hh's terms: postings moved to the archive are deleted. A full read of hh lists every open one.
            archived = purge_unseen(connection, hh.NAME, now, hh_sites) if hh_complete else 0
        print(f'stored {written}, removed {removed} not seen for 90 days, {archived} closed on hh')
        from ingestion import courses as ingestion_courses

        with get_connection() as connection:  # its own transaction: a failure here keeps the vacancies stored
            print(f'market history: {history.record(connection, countries, now, rebuild=args.rebuild_history)} daily rows written')
        try:
            with get_connection() as connection:  # skips cleanly if 0007_skill_courses is not migrated yet
                # Courses are picked for the site's market, Kazakhstan's.
                print(f'skill courses: {ingestion_courses.refresh(connection, COUNTRIES, now)} rows written')
        except SQLAlchemyError as error:
            print(f'skill courses skipped ({type(error).__name__})', file=sys.stderr)
        try:
            from application.usage import RETENTION
            from infrastructure.community_store import purge_usage_events
            with get_connection() as connection:  # skips cleanly if 0008_usage_events is not migrated yet
                print(f'usage events: {purge_usage_events(now - RETENTION, connection)} older than '
                      f'{RETENTION.days} days removed')
        except SQLAlchemyError as error:
            print(f'usage events purge skipped ({type(error).__name__})', file=sys.stderr)
    for failure in failures:
        print(f'FAILED {failure}', file=sys.stderr)
    # Everything collected is already stored; the exit code only makes the failure seen.
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
