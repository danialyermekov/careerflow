"""Expired market views stay while the stored data is the same, and are rebuilt off the request when it changes."""
import threading
import time
from datetime import date, datetime, timedelta, timezone

import pytest

from application import market_history
from application.data_version import DataVersion
from application.market_history import MarketHistory, found_series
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
                         load_new=lambda: {DAY: 1}, version=lambda: version[0])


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


def test_found_totals_only_grow_and_start_from_the_recounted_days():
    new = {date(2026, 12, 15): 3040, date(2026, 12, 17): 890, DAY: 218, DAY + timedelta(days=1): 0, DAY + timedelta(days=2): 5}
    found = found_series(new, 'KZ', 30)
    assert [point['total'] for point in found] == [334, 1948, 2379, 2454, 2672, 2672, 2677]
    assert found_series(new, 'KZ', 2) == found[-2:]  # a shorter window keeps the running total


@pytest.mark.parametrize('filters', [{'profession': 'Data Analyst'}, {'place': 'remote'}, {'level': 'junior'}])
def test_found_totals_are_for_the_whole_market_only(filters):
    market = history([1], [0.0], [])
    assert market.get(None, 30)['found'][-1] == {'day': DAY, 'total': 476}
    assert 'found' not in market.get(filters.get('profession'), 30, filters.get('place'), filters.get('level'))
