"""Stale postings and reposts are left out of demand counts, the market snapshot and vacancy lists."""
from datetime import date, datetime, timedelta, timezone

from conftest import store_daily
import sqlalchemy as sa

from application.market_vacancies import MarketVacancies
from domain.postings import STALE_AFTER, distinct_postings, every_city, in_city, is_fresh, market_day
from infrastructure import database, market_store, tables
from infrastructure.market_rows import VacancyRow
from ingestion import history

NOW = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)


def row(source_id, company='Acme', title='Data Analyst', published=NOW - timedelta(days=5), **extra):
    return {'source': 'freehire', 'source_id': source_id, 'title': title, 'company': company,
            'url': f'https://example.com/{source_id}', 'profession': 'Data Analyst', 'skills': ['sql'],
            'is_remote': True, 'worldwide': True, 'eligible_countries': [], 'published_at': published,
            'first_seen_at': NOW - timedelta(days=1), 'last_seen_at': NOW, **extra}


def test_reposts_of_one_company_and_title_count_once_as_the_newest_copy():
    old = row('1', published=NOW - timedelta(days=20))
    new = row('2', company=' acme ', title='Data  ANALYST', published=NOW - timedelta(days=2))
    other_title = row('3', title='Senior Data Analyst')
    no_company_a = row('4', company=None)
    no_company_b = row('5', company='')
    kept = distinct_postings([old, new, other_title, no_company_a, no_company_b])
    assert [item['source_id'] for item in kept] == ['2', '3', '4', '5']


def test_age_comes_from_publication_or_first_sighting():
    assert is_fresh(row('1', published=NOW - STALE_AFTER), NOW)
    assert not is_fresh(row('1', published=NOW - STALE_AFTER - timedelta(days=1)), NOW)
    undated = row('1', published=None, first_seen_at=NOW - STALE_AFTER - timedelta(days=1))
    assert not is_fresh(undated, NOW)


def test_daily_history_skips_stale_postings_and_reposts():
    day = NOW.date()
    rows = [row('fresh'), row('repost', published=NOW - timedelta(days=1)),
            row('stale', company='Old Corp', published=NOW - timedelta(days=200))]
    assert history.daily_counts(rows, day)[('Data Analyst', history.TOTAL)] == (1, 0)
    # The posting was still young on an earlier day, so that day counts it.
    young_then = row('then', company='Old Corp', published=datetime(2026, 9, 1, tzinfo=timezone.utc),
                     first_seen_at=datetime(2026, 9, 2, tzinfo=timezone.utc))
    assert history.daily_counts([young_then], date(2026, 9, 10))[('Data Analyst', history.TOTAL)] == (1, 0)
    assert history.daily_counts([young_then], day) == {}


def test_queries_leave_out_stale_postings_and_reposts(isolated_db):
    now = database.now()
    rows = [row('fresh', published=now - timedelta(days=3), first_seen_at=now, last_seen_at=now),
            row('repost', published=now - timedelta(days=30), first_seen_at=now, last_seen_at=now),
            row('stale', company='Evergreen', published=now - timedelta(days=200), first_seen_at=now, last_seen_at=now),
            row('other', company='Beta', first_seen_at=now, last_seen_at=now)]
    with isolated_db.begin() as connection:
        connection.execute(sa.insert(tables.vacancies), rows)

    since = now - timedelta(days=30)
    listed = market_store.list_recent_vacancies('Data Analyst', 'KZ', since)
    assert sorted(item['source_id'] for item in listed) == ['fresh', 'other']
    assert market_store.list_vacancy_skills('KZ', since) == [{'profession': 'Data Analyst', 'skills': ['sql']}] * 2
    _, _, snapshot = market_store.list_market('KZ', None, now.date() - timedelta(days=7))
    assert snapshot['open'] == 2


def test_rebuild_recounts_stored_days(isolated_db):
    now = database.now()
    yesterday = market_day(now) - timedelta(days=1)
    with isolated_db.begin() as connection:
        connection.execute(sa.insert(tables.vacancies), [
            row('a', published=now - timedelta(days=2), first_seen_at=now - timedelta(days=1), last_seen_at=now),
            row('b', company='Evergreen', published=now - timedelta(days=300),
                first_seen_at=now - timedelta(days=1), last_seen_at=now)])
        store_daily(connection, [{
            'day': yesterday, 'country': 'KZ', 'profession': 'Data Analyst', 'skill': '',
            'open_vacancies': 2, 'new_vacancies': 2, 'reconstructed': False}])

    def stored():
        with isolated_db.connect() as connection:
            return connection.scalar(sa.select(tables.vacancy_days.c.open_vacancies).where(
                tables.vacancy_days.c.day == yesterday))

    with isolated_db.begin() as connection:
        history.record(connection, ['KZ'], now)
    assert stored() == 2  # stored days are kept by a normal run
    with isolated_db.begin() as connection:
        history.record(connection, ['KZ'], now, rebuild=True)
    assert stored() == 1


def test_every_count_uses_the_postings_open_on_the_latest_day(isolated_db):
    now = database.now()
    yesterday = now - timedelta(days=1)
    rows = [row('today', published=now - timedelta(days=3), first_seen_at=yesterday, last_seen_at=now),
            # closed yesterday: the 30-day window used to keep it
            row('closed', company='Gone', published=now - timedelta(days=3), first_seen_at=yesterday, last_seen_at=yesterday),
            # an older copy of a posting listed today, published later: it used to win the dedup and hide today's one
            row('old copy', company='Beta', published=now - timedelta(days=1), first_seen_at=yesterday, last_seen_at=yesterday),
            row('beta', company='Beta', published=now - timedelta(days=4), first_seen_at=yesterday, last_seen_at=now)]
    with isolated_db.begin() as connection:
        connection.execute(sa.insert(tables.vacancies), rows)
    since = now - timedelta(days=30)
    listed = sorted(item['source_id'] for item in market_store.list_recent_vacancies(None, 'KZ', since))
    assert listed == ['beta', 'today']
    assert len(market_store.list_vacancy_skills('KZ', since)) == 2
    _, _, snapshot = market_store.list_market('KZ', 'Data Analyst', market_day(now) - timedelta(days=7))
    assert snapshot['open'] == 2
    counts = history.daily_counts([dict(item) for item in rows], market_day(now))
    assert counts[('Data Analyst', history.TOTAL)][0] == 2


def test_a_collect_after_midnight_in_kazakhstan_counts_for_the_day_that_started():
    from datetime import date
    from domain.postings import day_start
    night = datetime(2026, 12, 18, 22, 50, tzinfo=timezone.utc)  # 03:50 on the 19th in Almaty
    assert market_day(night) == date(2026, 12, 19)
    assert day_start(date(2026, 12, 19)) == datetime(2026, 12, 18, 19, tzinfo=timezone.utc)
    assert market_day(datetime(2026, 12, 18, 18, 59)) == date(2026, 12, 18)  # a time without a zone is UTC


def test_reposts_are_looked_for_once_however_many_pages_ask():
    rows = [row('1', company='Kaspi'), row('2', company='ТОО Kaspi', title='Data  analyst')]
    kept = distinct_postings(rows)
    assert len(kept) == 1 and distinct_postings(kept) is kept and distinct_postings([*kept, *rows]) == kept
    market = MarketVacancies(load=lambda _: distinct_postings(rows))
    assert market.cached_view('same', lambda found: distinct_postings(found) is found)


def test_a_job_open_in_two_cities_is_one_job_and_each_city_has_it():
    now = datetime(2026, 12, 24, tzinfo=timezone.utc)
    job = {'profession': 'DevOps / Cloud Engineer', 'company': 'Kaspi', 'title': 'DevOps', 'first_seen_at': now, 'last_seen_at': now}
    rows = [{**job, 'source_id': 'old', 'location_city': 'almaty', 'published_at': now - timedelta(days=9)},
            {**job, 'source_id': 'almaty', 'location_city': 'almaty', 'published_at': now - timedelta(days=2)},
            {**job, 'source_id': 'astana', 'location_city': 'astana', 'published_at': now},
            {**job, 'source_id': 'nowhere', 'location_city': None, 'published_at': now - timedelta(days=1)}]
    for given in (rows, rows[::-1], [VacancyRow({**dict.fromkeys(VacancyRow._FIELDS), **row}) for row in rows]):
        listed = distinct_postings(given)
        assert [row['source_id'] for row in listed] == ['astana']
        assert [row['source_id'] for row in in_city(listed, 'almaty')] == ['almaty']
        assert [row['source_id'] for row in in_city(listed, 'astana')] == ['astana'] and in_city(listed, 'oral') == []
        assert [row['source_id'] for row in every_city(listed[0])] == ['astana', 'almaty']
    assert 'elsewhere' not in rows[2]  # counted again for another day
    assert 'elsewhere' not in distinct_postings(rows[:2])[0]


def test_every_count_keeps_the_same_of_two_copies_published_at_one_moment(isolated_db):
    now = database.now()
    copies = [row(name, published=now - timedelta(days=3), first_seen_at=now, last_seen_at=now, skills=[skill])
              for name, skill in (('second', 'python'), ('first', 'sql'))]  # stored in the other order
    with isolated_db.begin() as connection:
        connection.execute(sa.insert(tables.vacancies), copies)
        history.record(connection, ['KZ'], now)
    since = now - timedelta(days=30)
    _, daily, _ = market_store.list_market('KZ', None, market_day(now))
    assert [item['skill'] for item in daily] == ['sql']
    for listed in (market_store.list_recent_vacancies(None, 'KZ', since), market_store.list_vacancy_skills('KZ', since),
                   distinct_postings(market_store.list_market_postings('KZ', since)),
                   distinct_postings(market_store.list_analytics_postings('KZ'))):
        assert [list(item['skills']) for item in listed] == [['sql']]


def test_repost_is_not_counted_as_new_in_pages_history_or_analytics():
    from application.profession_pages import newly_posted
    from application.weekly_summary import weekly_summary
    from ingestion import analytics

    now = datetime(2026, 12, 30, 22, tzinfo=timezone.utc)
    today = market_day(now)
    old_copy = row('old', published=now - timedelta(days=30), first_seen_at=now - timedelta(days=30), last_seen_at=now, location_country='KZ')
    repost = row('new', published=now, first_seen_at=now, last_seen_at=now, location_country='KZ')
    distinct = distinct_postings([old_copy, repost])
    assert len(distinct) == 1
    assert newly_posted(distinct, now) == 0
    assert history.daily_counts([old_copy, repost], today)[('Data Analyst', history.TOTAL)] == (1, 0)
    breakdown = analytics.compute_breakdown_daily(distinct, today, 'KZ', False)
    assert all(item['new_vacancies'] == 0 for item in breakdown)
    metrics = analytics.compute_profession_metrics_daily([old_copy, repost], distinct, today, 'KZ', False)
    assert all(item['new_vacancies'] == 0 for item in metrics)
    assert weekly_summary(distinct, 'Data Analyst', ['sql'])['new'] == 0


def test_company_key_does_not_merge_short_dot_prefixes():
    from domain.postings import company_key

    assert company_key('Dr. Web') != company_key('Dr. Reddy')
    assert company_key('А. Иванов') != company_key('А. Петров')
    assert company_key('М. Видео') != company_key('М. Тест')
    assert company_key('St. Petersburg Bank') != company_key('St. George Bank')
    assert company_key('ТОО. Kaspi') == company_key('Kaspi')
    assert company_key('1С. Франчайзи') != company_key('1С. Рарус')
    assert company_key('А. О. Smith') != company_key('А. О. Jones')
    assert company_key('И.П. Ким') != company_key('И.П. Ли')
    assert company_key('Заммлер Казахстан. ИТ Департамент') == company_key('Заммлер Казахстан')
    assert company_key('BI Group. BI Service') == company_key('BI Group')
    assert company_key('Beeline, ТМ') == company_key('Beeline')

