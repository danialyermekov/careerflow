"""Tests for compact __slots__ vacancy rows and bounded TTL-pruned market caches."""
from datetime import date, datetime, timezone

import pytest

from application import market_history as mh_module
from application import market_vacancies as mv_module
from application.market_history import MarketHistory
from application.market_vacancies import MarketVacancies
from infrastructure.market_rows import MarketPostingRow, VacancyRow


def _sample_vacancy(idx: int) -> dict:
    now = datetime(2026, 12, 19, 8, 0, tzinfo=timezone.utc)
    return {
        'source': 'hh',
        'source_id': f'id-{idx}',
        'title': f'Backend Developer #{idx}',
        'company': 'Acme Corp',
        'url': f'https://example.test/{idx}',
        'profession': 'Backend Developer',
        'skills': ['python', 'sql'],
        'nice_skills': ['docker'],
        'location_country': 'RU',
        'location_city': 'moscow',
        'work_format': 'remote',
        'is_remote': True,
        'worldwide': False,
        'eligible_countries': ['RU'],
        'seniority': 'middle',
        'experience': '3-6',
        'salary_min': 200000,
        'salary_max': 300000,
        'salary_currency': 'RUB',
        'salary_period': 'month',
        'published_at': now,
        'first_seen_at': now,
        'last_seen_at': now,
    }


def test_vacancy_row_is_slotted_mapping_with_interned_strings_and_tuples():
    r1 = VacancyRow(_sample_vacancy(1))
    r2 = VacancyRow(_sample_vacancy(2))

    assert not hasattr(r1, '__dict__')
    assert r1['profession'] == 'Backend Developer'
    assert r1.get('missing_key', 'fallback') == 'fallback'
    with pytest.raises(KeyError):
        _ = r1['missing_key']
    assert r1['profession'] is r2['profession']
    assert r1['company'] is r2['company']
    assert r1['skills'] == ('python', 'sql')
    assert r1['skills'][0] is r2['skills'][0]
    assert r1['eligible_countries'] is r2['eligible_countries']
    assert dict(r1)['source_id'] == 'id-1'


def test_market_posting_row_matches_required_fields():
    row = MarketPostingRow(_sample_vacancy(1))
    assert not hasattr(row, '__dict__')
    assert set(row) == {
        'source', 'profession', 'skills', 'company', 'title',
        'seniority', 'experience', 'location_country',
        'published_at', 'first_seen_at', 'last_seen_at',
    }
    assert row['skills'] == ('python', 'sql')


def test_market_history_cache_evicts_expired_and_caps_size(monkeypatch):
    monkeypatch.setattr(mh_module, 'MAX_CACHE_ENTRIES', 3)
    clock = [0.0]
    history = MarketHistory(
        lambda profession, since: ([], [], {'open': 0, 'country': 0, 'remote': 0, 'sources': {}}),
        lambda: date(2026, 12, 19),
        clock=lambda: clock[0],
    )
    for idx in range(5):
        history.get(f'Prof {idx}', 30)
    assert len(history._cache) == 3

    # Advance past TTL: expired entries are pruned on read and write.
    clock[0] = mh_module.CACHE_SECONDS + 10.0
    assert history._cached(('Prof 4', 30, None, None)) is None
    assert ('Prof 4', 30, None, None) not in history._cache
    history.get('Fresh', 30)
    assert list(history._cache.keys()) == [('Fresh', 30, None, None)]


def test_market_vacancies_cache_evicts_expired_and_preserves_whole_market(monkeypatch):
    monkeypatch.setattr(mv_module, 'MAX_CACHE_ENTRIES', 3)
    seen = datetime(2026, 12, 19, tzinfo=timezone.utc)
    clock = [0.0]
    rows = [{'profession': f'P{i}', 'first_seen_at': seen, 'last_seen_at': seen} for i in range(5)]
    market = MarketVacancies(lambda p: rows if p is None else [r for r in rows if r['profession'] == p], 'RU', clock=lambda: clock[0])

    market.open_postings(None)
    for i in range(5):
        market.open_postings(f'P{i}')
    assert len(market._cache) <= 3
    assert None in market._cache

    clock[0] = mv_module.CACHE_SECONDS + 10.0
    market.open_postings('P0')
    assert list(market._cache.keys()) == ['P0']
