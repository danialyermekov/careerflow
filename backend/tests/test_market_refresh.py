"""Expired market views stay while the stored data is the same, and are rebuilt off the request when it changes."""
import threading
import time
from datetime import date, datetime, timedelta, timezone

from application import market_history
from application.data_version import DataVersion
from application.market_history import MarketHistory
from application.market_vacancies import CACHE_SECONDS, MarketVacancies

SEEN = datetime(2026, 12, 19, tzinfo=timezone.utc)
DAY = date(2026, 12, 19)


def posting(number, profession='Data Analyst'):
    return {'source': 'hh', 'source_id': str(number), 'title': f'Post {number}', 'company': f'Acme {number}', 'url': '',
            'profession': profession, 'skills': ['sql', 'python'], 'nice_skills': [], 'is_remote': False, 'worldwide': False,
            'location_country': 'RU', 'eligible_countries': [], 'first_seen_at': SEEN, 'last_seen_at': SEEN}


def wait_until(condition):
    end = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < end, 'the background refresh did not finish'
        time.sleep(0.005)


def test_an_unchanged_market_is_not_read_again():
    loads, clock = [], [0.0]
    market = MarketVacancies(lambda p: loads.append(p) or [posting(1)], 'RU', clock=lambda: clock[0], version=lambda: 1)
    rows = market.open_postings(None)
    for _ in range(3):
        clock[0] += CACHE_SECONDS + 1
        assert market.open_postings(None) is rows
        assert len(market.open_postings('Data Analyst')) == 1
    assert loads == [None]


def test_a_changed_market_is_served_old_until_one_thread_has_read_the_new_one():
    version, clock, release, loads = [1], [0.0], threading.Event(), []

    def load(profession):
        loads.append(profession)
        if len(loads) > 1:
            release.wait(5)
        return [posting(number) for number in range(len(loads))]

    market = MarketVacancies(load, 'RU', clock=lambda: clock[0], version=lambda: version[0])
    assert len(market.open_postings(None)) == 1
    version[0], clock[0] = 2, CACHE_SECONDS + 1
    assert [len(market.open_postings(p)) for p in (None, 'Data Analyst', None)] == [1, 1, 1]
    release.set()
    wait_until(lambda: len(market.open_postings(None)) == 2)
    assert len(market.open_postings('Data Analyst')) == 2 and loads == [None, None]


def test_a_failed_refresh_keeps_the_old_list_and_tries_again():
    version, clock, loads = [1], [0.0], []

    def load(profession):
        loads.append(profession)
        if len(loads) == 2:
            raise RuntimeError('database is away')
        return [posting(1)]

    market = MarketVacancies(load, 'RU', clock=lambda: clock[0], version=lambda: version[0])
    rows = market.open_postings(None)
    version[0], clock[0] = None, CACHE_SECONDS + 1  # neither the version nor the rows can be read
    assert market.open_postings(None) is rows
    wait_until(lambda: len(loads) == 2 and not market._refreshing)
    version[0] = 2
    assert market.open_postings(None) is rows
    wait_until(lambda: market.open_postings(None) is not rows)


def test_companies_are_counted_once_per_list(monkeypatch):
    calls = []
    real = MarketVacancies._filtered
    monkeypatch.setattr(MarketVacancies, '_filtered', lambda self, *a, **k: calls.append(a) or real(self, *a, **k))
    market = MarketVacancies(lambda p: [posting(1), posting(2)], 'RU', version=lambda: 1)
    assert market.companies(limit=30) == market.companies(limit=30) and len(calls) == 1
    market.companies(city='moscow', limit=30)
    assert len(calls) == 2


def history(version, clock, loads, today=None):
    def load(profession, since):
        loads.append(profession)
        return ([{'day': DAY, 'profession': 'Data Analyst', 'open_vacancies': len(loads), 'new_vacancies': 1,
                  'reconstructed': False}], [], {'open': len(loads)})
    return MarketHistory(load, lambda: today[0] if today else DAY, clock=lambda: clock[0], country='RU',
                         version=lambda: version[0])


def test_history_is_rebuilt_only_when_the_data_or_the_day_changes():
    version, clock, loads, today = [1], [0.0], [], [DAY]
    market = history(version, clock, loads, today)
    first = market.get(None, 30)
    clock[0] += market_history.CACHE_SECONDS + 1
    assert market.get(None, 30) is first and loads == [None]
    for change in (lambda: version.__setitem__(0, 2), lambda: today.__setitem__(0, DAY + timedelta(days=1))):
        old = market.get(None, 30)
        change()
        clock[0] += market_history.CACHE_SECONDS + 1
        assert market.get(None, 30) is old
        wait_until(lambda: market.get(None, 30) is not old)
    assert len(loads) == 3


def test_the_version_is_read_once_a_minute_and_is_none_when_it_cannot_be_read():
    reads, clock = [], [0.0]
    version = DataVersion(lambda: reads.append(1) or len(reads), clock=lambda: clock[0])
    assert version() == version() == 1
    clock[0] = 61
    assert version() == 2

    def fail():
        raise RuntimeError('no database')
    assert DataVersion(fail)() is None


def test_open_by_place_counts_each_posting_of_both_markets_once_and_keeps_earlier_days(isolated_db):
    from api.routes.vacancies import _open_by_place
    from infrastructure import database, tables
    from ingestion.history import record_places

    def add(number, location, countries=(), first=DAY - timedelta(days=1), **extra):
        seen = datetime(first.year, first.month, first.day, 6, tzinfo=timezone.utc)
        return {'source': 'hh', 'source_id': str(number), 'title': f'Post {number}', 'company': f'Acme {number}', 'url': 'u',
                'profession': 'Data Analyst', 'skills': [], 'nice_skills': [], 'is_remote': location is None, 'worldwide': False,
                'location_country': location, 'eligible_countries': list(countries), 'published_at': seen,
                'first_seen_at': seen, 'last_seen_at': datetime(2026, 12, 19, 6, tzinfo=timezone.utc), **extra}

    now = datetime(2026, 12, 19, 6, tzinfo=timezone.utc)
    rows = [add(1, 'KZ', ['KZ']), add(2, 'RU', ['RU'], first=DAY), add(3, 'RU', ['RU'], first=DAY),
            add(4, None, ['KZ', 'RU']),  # open to both markets: one posting
            add(5, None, ['PL'])]  # open to neither
    with database.get_connection() as conn:
        for row in rows:
            conn.execute(tables.vacancies.insert().values(row))
    before, today = ({'day': DAY - timedelta(days=1), 'kazakhstan': 1, 'russia': 0, 'remote': 1, 'reconstructed': True},
                     {'day': DAY, 'kazakhstan': 1, 'russia': 2, 'remote': 1, 'reconstructed': False})
    assert _open_by_place(DAY - timedelta(days=29), DAY) == [before, today]  # counted from the postings
    with database.get_connection() as conn:
        assert record_places(conn, now) == 6
        conn.execute(tables.vacancies.delete().where(tables.vacancies.c.source_id == '1'))  # closed and deleted
        assert record_places(conn, now) == 3  # today again; the day before keeps its counts
    assert _open_by_place(DAY - timedelta(days=29), DAY) == [before, {**today, 'kazakhstan': 0}]
    assert _open_by_place(DAY, DAY) == [{**today, 'kazakhstan': 0}]


def test_a_view_nobody_opened_for_days_is_not_answered_with_its_old_numbers():
    """An old answer hides the reading of the new one, minutes after a collection. Four days later it is a wrong answer."""
    version, clock, loads = [1], [0.0], []
    market = history(version, clock, loads)
    assert market.get('Data Analyst', 30)['snapshot'] == {'open': 1}
    version[0], clock[0] = 2, 4 * 86400.0
    assert market.get('Data Analyst', 30)['snapshot'] == {'open': 2}

    reads = []
    postings = MarketVacancies(lambda p: reads.append(p) or [posting(number) for number in range(len(reads))], 'RU',
                               clock=lambda: clock[0], version=lambda: version[0])
    assert len(postings.open_postings(None)) == 1
    version[0], clock[0] = 3, 8 * 86400.0
    assert len(postings.open_postings(None)) == 2


def test_an_old_view_is_better_than_none_while_the_database_is_away():
    version, clock, loads = [1], [0.0], []
    market = history(version, clock, loads)
    first = market.get(None, 30)
    version[0], clock[0] = None, 4 * 86400.0
    assert market.get(None, 30) is first


def test_a_list_read_while_the_version_was_checked_is_not_replaced_by_the_old_one():
    """One request asks for the version while another thread stores the new list: the old list came back, marked with the
    new version, and stayed until the next collection."""
    clock, rows, during_check = [0.0], [[posting(1)]], []

    def version():
        if during_check:
            during_check.pop()()
        return len(rows[0])

    market = MarketVacancies(lambda profession: list(rows[0]), 'KZ', clock=lambda: clock[0], version=version)
    assert len(market.open_postings(None)) == 1
    clock[0] = CACHE_SECONDS + 1
    rows[0] = [posting(1), posting(2)]
    during_check.append(lambda: market._read(None))

    assert len(market.open_postings(None)) == 2
    clock[0] += CACHE_SECONDS + 1
    assert len(market.open_postings(None)) == 2
