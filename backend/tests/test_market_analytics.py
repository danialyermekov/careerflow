"""Tests for daily/weekly market analytics snapshots and the 4 /market/*/history + weekly endpoints."""
from datetime import date, datetime, timedelta, timezone

import pytest
import sqlalchemy as sa

from api.routes import vacancies as vacancy_routes
from application.market_analytics import MarketAnalytics
from infrastructure import database
from ingestion.analytics import (
    CLOSE_GRACE_DAYS,
    compute_breakdown_daily,
    compute_company_weekly,
    compute_profession_metrics_daily,
    compute_salary_daily,
    record_analytics,
    week_monday,
)


def _dt(day: date, hour: int = 10) -> datetime:
    return datetime(day.year, day.month, day.day, hour, 0, tzinfo=timezone.utc)


def _posting(
    source_id: str,
    first_day: date,
    last_day: date | None = None,
    **extra,
) -> dict:
    last_day = last_day or first_day
    return {
        'source': 'freehire',
        'source_id': source_id,
        'title': f'Data Scientist {source_id}',
        'company': f'Company {source_id}',
        'url': f'https://example.com/{source_id}',
        'profession': 'Data Scientist',
        'skills': ['python', 'sql'],
        'nice_skills': [],
        'location_country': 'KZ',
        'location_city': 'almaty',
        'work_format': 'office',
        'is_remote': False,
        'worldwide': False,
        'eligible_countries': ['KZ'],
        'seniority': 'mid-level',
        'experience': '1-3',
        'salary_min': None,
        'salary_max': None,
        'salary_currency': None,
        'salary_period': None,
        'published_at': _dt(first_day),
        'first_seen_at': _dt(first_day),
        'last_seen_at': _dt(last_day),
        **extra,
    }


def _insert_vacancies(engine, rows: list[dict]) -> None:
    with engine.begin() as conn:
        conn.execute(sa.insert(database.vacancies), rows)


@pytest.fixture
def fresh_analytics(monkeypatch):
    service = MarketAnalytics(
        'KZ',
        today=lambda: database.now().date(),
        load_salary_daily=lambda prof, lvl, since, cur: database.list_salary_daily('KZ', prof, lvl, since, cur),
        load_breakdown_daily=lambda dim, prof, since: database.list_market_breakdown_daily('KZ', dim, prof, since),
        load_metrics_daily=lambda prof, since: database.list_profession_metrics_daily('KZ', prof, since),
        load_company_weekly=lambda since_week: database.list_company_weekly('KZ', since_week),
        load_postings=lambda: database.list_analytics_postings('KZ'),
    )
    monkeypatch.setattr(vacancy_routes, 'market_analytics', service)
    monkeypatch.setattr('application.market_history.RULES_SINCE', date(2026, 1, 1))
    return service


def test_compute_salary_daily_enforces_min_sample_and_separates_hourly():
    day = date(2026, 12, 20)
    rows = [
        # 5 KZT monthly postings -> valid quantiles (400k, 500k, 600k, 700k, 800k)
        *[
            _posting(f'kzt-{i}', day, salary_min=val, salary_max=val, salary_currency='KZT', salary_period='month')
            for i, val in enumerate((400_000, 500_000, 600_000, 700_000, 800_000))
        ],
        # 1 annual USD posting -> sample_count=1 (< 5), so median must stay None
        _posting('usd-1', day, salary_min=60_000, salary_max=60_000, salary_currency='USD', salary_period='annual'),
        # 2 hourly USD postings -> counted in hourly_count and with_salary_count, excluded from monthly sample
        _posting('hr-1', day, salary_min=20, salary_max=25, salary_currency='USD', salary_period='hour'),
        _posting('hr-2', day, salary_min=30, salary_max=30, salary_currency='USD', salary_period='hourly'),
        # 2 postings without salary
        _posting('nosal-1', day),
        _posting('nosal-2', day),
    ]
    out = compute_salary_daily(rows, day, 'KZ', reconstructed=False)
    all_market = {r['currency']: r for r in out if r['profession'] == '' and r['level'] == ''}

    assert all_market['']['open_count'] == 10
    assert all_market['']['with_salary_count'] == 8
    assert all_market['']['hourly_count'] == 2
    assert all_market['']['sample_count'] == 6  # 5 KZT + 1 annual USD

    assert all_market['KZT']['sample_count'] == 5
    assert all_market['KZT']['p25'] == 500_000
    assert all_market['KZT']['median'] == 600_000
    assert all_market['KZT']['p75'] == 700_000

    assert all_market['USD']['sample_count'] == 1
    assert all_market['USD']['median'] is None
    assert all_market['USD']['p25'] is None


def test_compute_breakdown_daily_covers_six_dimensions_and_caps_cities():
    day = date(2026, 12, 20)
    rows = [
        _posting(f'c-{i}', day, location_city=f'city-{i:02d}', work_format='remote', is_remote=True,
                 seniority='entry-level', experience='none', source='hh')
        for i in range(18)
    ]
    rows.append(_posting('c-almaty', day, location_city='Алматы', work_format='hybrid', seniority='senior',
                         experience='3-6', source='freehire'))

    out = compute_breakdown_daily(rows, day, 'KZ', reconstructed=False)
    all_rows = [r for r in out if r['profession'] == '']
    dims = {r['dimension'] for r in all_rows}
    assert dims == {'level', 'experience', 'work_format', 'eligibility', 'city', 'source'}

    city_vals = {r['value']: r['open_vacancies'] for r in all_rows if r['dimension'] == 'city'}
    assert 'other' in city_vals
    assert len(city_vals) == 16  # 15 named cities + 'other'
    assert sum(city_vals.values()) == len(rows)

    wf_vals = {r['value']: r['open_vacancies'] for r in all_rows if r['dimension'] == 'work_format'}
    assert wf_vals == {'hybrid': 1, 'remote': 18}


def test_compute_profession_metrics_daily_counts_hh_closures_and_unique_companies():
    today = date(2026, 12, 20)
    # 5 hh postings last seen yesterday (about to be purged) -> closed today with lifespans 2, 4, 6, 8, 10 days
    closed_hh = [
        _posting(
            f'hh-closed-{i}',
            first_day=today - timedelta(days=days_open),
            last_day=today - timedelta(days=1),
            source='hh',
            company=f'ClosedCo {i}',
        )
        for i, days_open in enumerate((2, 4, 6, 8, 10))
    ]
    # 1 non-hh posting unseen for CLOSE_GRACE_DAYS -> also closed today
    closed_fh = [
        _posting(
            'fh-closed',
            first_day=today - timedelta(days=CLOSE_GRACE_DAYS + 5),
            last_day=today - timedelta(days=CLOSE_GRACE_DAYS),
            source='freehire',
            company='OtherCo',
        )
    ]
    # 2 open postings from same employer with different legal forms -> 1 unique company
    open_rows = [
        _posting('open-1', today, today, company='Kaspi.kz', title='ML Engineer 1'),
        _posting('open-2', today, today, company='ТОО Kaspi', title='ML Engineer 2'),
    ]
    all_rows = [*closed_hh, *closed_fh, *open_rows]
    out = compute_profession_metrics_daily(
        all_rows, open_rows, today, 'KZ', reconstructed=False, is_today=True, hh_complete=True,
    )
    market = next(r for r in out if r['profession'] == '')
    assert market['open_vacancies'] == 2
    assert market['new_vacancies'] == 2
    assert market['closed_vacancies'] == 6
    assert market['unique_companies'] == 1
    assert market['median_days_open'] is not None


def test_compute_company_weekly_ranks_and_merges_legal_forms():
    monday = week_monday(date(2026, 12, 20))
    rows = [
        _posting('k-1', monday, monday + timedelta(days=1), company='Kaspi.kz', profession='Backend Developer',
                 salary_min=500_000, salary_max=700_000, salary_currency='KZT', salary_period='month'),
        _posting('k-2', monday, monday + timedelta(days=2), company='ТОО Kaspi', profession='Data Scientist'),
        _posting('k-3', monday, monday + timedelta(days=2), company='Kaspi.kz', profession='Backend Developer'),
        _posting('b-1', monday, monday + timedelta(days=1), company='Beeline', profession='QA Engineer'),
    ]
    out = compute_company_weekly(rows, monday, 'KZ', reconstructed=False, today=monday + timedelta(days=3))
    assert len(out) == 2
    assert out[0]['company'] == 'Kaspi.kz'
    assert out[0]['open_vacancies'] == 3
    assert out[0]['with_salary_count'] == 1
    assert out[0]['top_professions_json'] == ['Backend Developer', 'Data Scientist']


def test_record_analytics_writes_all_four_tables_and_preserves_past_days(isolated_db):
    today = date(2026, 12, 20)
    yesterday = today - timedelta(days=1)
    rows = [
        _posting(f'p-{i}', yesterday, today, salary_min=500_000 + i * 50_000, salary_max=500_000 + i * 50_000,
                 salary_currency='KZT', salary_period='month', company=f'Corp {i}')
        for i in range(6)
    ]
    _insert_vacancies(isolated_db, rows)

    with isolated_db.begin() as conn:
        counts = record_analytics(conn, ('KZ',), _dt(today), hh_complete=True)

    assert counts['salary'] > 0
    assert counts['breakdown'] > 0
    assert counts['metrics'] > 0
    assert counts['companies'] > 0

    sal_rows = database.list_salary_daily('KZ', '', '', yesterday)
    reconstructed_flags = {r['day']: r['reconstructed'] for r in sal_rows if r['currency'] == ''}
    assert reconstructed_flags == {yesterday: True, today: False}


def test_analytics_endpoints_return_snapshots_and_live_fallback(client, isolated_db, fresh_analytics):
    today = database.now().date()
    d1 = today - timedelta(days=2)
    d2 = today - timedelta(days=1)

    # Populate 2 non-reconstructed days in snapshot tables directly for deterministic change assertions.
    with isolated_db.begin() as conn:
        for day, med, open_c, remote_c, closed_c in (
            (d1, 500_000, 10, 4, 2),
            (d2, 550_000, 12, 6, 3),
        ):
            conn.execute(sa.insert(database.salary_daily), [
                {'day': day, 'country': 'KZ', 'profession': '', 'level': '', 'currency': '',
                 'sample_count': 6, 'p25': None, 'median': None, 'p75': None,
                 'hourly_count': 1, 'with_salary_count': 7, 'open_count': open_c, 'reconstructed': False},
                {'day': day, 'country': 'KZ', 'profession': '', 'level': '', 'currency': 'KZT',
                 'sample_count': 6, 'p25': med - 100_000, 'median': med, 'p75': med + 100_000,
                 'hourly_count': 1, 'with_salary_count': 7, 'open_count': open_c, 'reconstructed': False},
            ])
            conn.execute(sa.insert(database.market_breakdown_daily), [
                {'day': day, 'country': 'KZ', 'profession': '', 'dimension': 'work_format', 'value': 'remote',
                 'open_vacancies': remote_c, 'new_vacancies': 2, 'reconstructed': False},
                {'day': day, 'country': 'KZ', 'profession': '', 'dimension': 'work_format', 'value': 'office',
                 'open_vacancies': open_c - remote_c, 'new_vacancies': 1, 'reconstructed': False},
            ])
            conn.execute(sa.insert(database.profession_metrics_daily), {
                'day': day, 'country': 'KZ', 'profession': '', 'open_vacancies': open_c,
                'new_vacancies': 4, 'closed_vacancies': closed_c, 'median_days_open': 9.5,
                'unique_companies': open_c - 2, 'reconstructed': False,
            })
        w1 = week_monday(today) - timedelta(days=7)
        w2 = week_monday(today)
        conn.execute(sa.insert(database.company_weekly), [
            {'week_start': w1, 'country': 'KZ', 'company': 'Kaspi.kz', 'open_vacancies': 20,
             'with_salary_count': 5, 'top_professions_json': ['Backend Developer'], 'reconstructed': False},
            {'week_start': w2, 'country': 'KZ', 'company': 'Kaspi.kz', 'open_vacancies': 25,
             'with_salary_count': 7, 'top_professions_json': ['Backend Developer', 'QA Engineer'], 'reconstructed': False},
        ])

    # 1. /market/salaries/history
    sal = client.get('/market/salaries/history', params={'days': 30})
    assert sal.status_code == 200, sal.text
    sbody = sal.json()
    assert sbody['insufficient_history'] is False
    assert sbody['days_counted'] == 2
    assert sbody['min_sample'] == 5
    assert sbody['currencies'][0]['currency'] == 'KZT'
    assert sbody['currencies'][0]['change'] == 50_000
    assert sbody['currencies'][0]['change_pct'] == 10.0

    # 2. /market/breakdown/history
    brk = client.get('/market/breakdown/history', params={'dimension': 'work_format', 'days': 30})
    assert brk.status_code == 200, brk.text
    bbody = brk.json()
    assert bbody['insufficient_history'] is False
    remote = next(s for s in bbody['segments'] if s['value'] == 'remote')
    assert remote['latest_open'] == 6
    assert remote['change_open'] == 2
    assert remote['change_share'] == 0.1

    # 3. /market/metrics/history
    met = client.get('/market/metrics/history', params={'days': 30})
    assert met.status_code == 200, met.text
    mbody = met.json()
    assert mbody['summary']['latest_open'] == 12
    assert mbody['summary']['total_new'] == 8
    assert mbody['summary']['total_closed'] == 5
    assert mbody['summary']['net_flow'] == 3
    assert mbody['summary']['change_open'] == 2
    assert mbody['summary']['latest_median_days_open'] == 9.5

    # 4. /market/companies/weekly
    comp = client.get('/market/companies/weekly', params={'weeks': 4, 'limit': 10})
    assert comp.status_code == 200, comp.text
    cbody = comp.json()
    assert cbody['weeks_counted'] == 2
    assert cbody['insufficient_history'] is False
    assert cbody['companies'][0]['company'] == 'Kaspi.kz'
    assert cbody['companies'][0]['change'] == 5

    # Validation checks
    assert client.get('/market/breakdown/history', params={'dimension': 'invalid'}).status_code == 422
    assert client.get('/market/salaries/history', params={'currency': 'TOOLONG'}).status_code == 422
    assert client.get('/market/salaries/history', params={'days': 2}).status_code == 422
    assert client.get('/market/companies/weekly', params={'weeks': 100}).status_code == 422


def test_analytics_endpoints_fallback_to_vacancies_when_snapshots_empty(client, isolated_db, fresh_analytics):
    today = database.now().date()
    rows = [
        _posting(f'live-{i}', today, today, salary_min=600_000, salary_max=600_000,
                 salary_currency='KZT', salary_period='month', company=f'LiveCo {i}')
        for i in range(6)
    ]
    _insert_vacancies(isolated_db, rows)

    sal = client.get('/market/salaries/history', params={'days': 14}).json()
    assert sal['days_counted'] == 1
    assert sal['insufficient_history'] is True
    assert sal['currencies'][0]['latest_median'] == 600_000

    met = client.get('/market/metrics/history', params={'days': 14}).json()
    assert met['summary']['latest_open'] == 6
    assert met['summary']['latest_unique_companies'] == 6


def test_analytics_endpoints_report_503_on_database_outage(client, monkeypatch):
    def fail(*args, **kwargs):
        raise sa.exc.OperationalError('select', {}, Exception('connection refused'))

    broken = MarketAnalytics(
        'KZ',
        today=lambda: date(2026, 12, 20),
        load_salary_daily=fail,
        load_breakdown_daily=fail,
        load_metrics_daily=fail,
        load_company_weekly=fail,
    )
    monkeypatch.setattr(vacancy_routes, 'market_analytics', broken)
    assert client.get('/market/salaries/history').status_code == 503
    assert client.get('/market/breakdown/history', params={'dimension': 'level'}).status_code == 503
    assert client.get('/market/metrics/history').status_code == 503
    assert client.get('/market/companies/weekly').status_code == 503
