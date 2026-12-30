"""Tests for daily/weekly market analytics snapshots and the 4 /market/*/history + weekly endpoints."""
from datetime import date, datetime, timedelta, timezone

import pytest
import sqlalchemy as sa

from api.routes import vacancies as vacancy_routes
from application.market_analytics import MarketAnalytics
from infrastructure import database, market_store, tables
from ingestion.analytics import (
    CLOSE_GRACE_DAYS,
    compute_breakdown_daily,
    compute_company_weekly,
    compute_profession_metrics_daily,
    compute_salary_daily,
    record_analytics,
    week_monday,
)


@pytest.fixture(autouse=True)
def medians_from_the_start(monkeypatch):
    monkeypatch.setattr('application.market_analytics.MEDIAN_SINCE', date(2026, 1, 1))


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
        conn.execute(sa.insert(tables.vacancies), rows)


@pytest.fixture
def fresh_analytics(monkeypatch):
    service = MarketAnalytics(
        'KZ',
        today=lambda: database.now().date(),
        load_salary_daily=lambda prof, lvl, since, cur: market_store.list_salary_daily('KZ', prof, lvl, since, cur),
        load_breakdown_daily=lambda dim, prof, since: market_store.list_market_breakdown_daily('KZ', dim, prof, since),
        load_metrics_daily=lambda prof, since: market_store.list_profession_metrics_daily('KZ', prof, since),
        load_company_weekly=lambda since_week: market_store.list_company_weekly('KZ', since_week),
        load_postings=lambda: market_store.list_analytics_postings('KZ'),
    )
    monkeypatch.setattr(vacancy_routes, 'market_analytics', service)
    monkeypatch.setattr('application.market_history.RULES_CHANGES', (date(2026, 1, 1),))
    monkeypatch.setattr('application.market_analytics.RUSSIA_SINCE', date(2026, 1, 1))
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
    assert dims == {'level', 'experience', 'work_format', 'eligibility', 'city', 'source', 'segment'}

    city_vals = {r['value']: r['open_vacancies'] for r in all_rows if r['dimension'] == 'city'}
    assert 'other' in city_vals
    assert len(city_vals) == 16  # 15 named cities + 'other'
    assert sum(city_vals.values()) == len(rows)
    # A city with a page keeps its row outside the top; within a profession, which has no city pages, it does not.
    rows += [_posting(f'd-{i}-{n}', day, location_city=f'city-{i:02d}') for i in range(18) for n in range(2)] + [_posting('c-taraz', day, location_city='Тараз')]
    out = [r for r in compute_breakdown_daily(rows, day, 'KZ', reconstructed=False) if r['dimension'] == 'city']
    assert {'almaty', 'taraz', 'other'} <= {r['value'] for r in out if r['profession'] == ''} and sum(r['open_vacancies'] for r in out if r['profession'] == '') == len(rows)
    assert not {'almaty', 'taraz'} & {r['value'] for r in out if r['profession'] != ''}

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

    sal_rows = market_store.list_salary_daily('KZ', '', '', yesterday)
    reconstructed_flags = {r['day']: r['reconstructed'] for r in sal_rows if r['currency'] == ''}
    assert reconstructed_flags == {yesterday: True, today: False}


def test_analytics_endpoints_enforce_requested_days_threshold_and_return_snapshots(client, isolated_db, fresh_analytics):
    today = database.now().date()
    # Populate 7 consecutive non-reconstructed days so days=7 is sufficient, while days=30 must stay insufficient!
    with isolated_db.begin() as conn:
        for offset in range(6, -1, -1):
            day = today - timedelta(days=offset)
            step = 6 - offset  # 0..6
            med = 500_000 if step == 0 else (550_000 if step == 6 else 520_000)
            open_c = 10 if step == 0 else (12 if step == 6 else 11)
            remote_c = 4 if step == 0 else (6 if step == 6 else 5)
            closed_c = 2
            conn.execute(sa.insert(tables.salary_daily), [
                {'day': day, 'country': 'KZ', 'profession': '', 'level': '', 'currency': '',
                 'sample_count': 6, 'p25': None, 'median': None, 'p75': None,
                 'hourly_count': 1, 'with_salary_count': 7, 'open_count': open_c, 'reconstructed': False},
                {'day': day, 'country': 'KZ', 'profession': '', 'level': '', 'currency': 'KZT',
                 'sample_count': 6, 'p25': med - 100_000, 'median': med, 'p75': med + 100_000,
                 'hourly_count': 1, 'with_salary_count': 7, 'open_count': open_c, 'reconstructed': False},
            ])
            conn.execute(sa.insert(tables.market_breakdown_daily), [
                {'day': day, 'country': 'KZ', 'profession': '', 'dimension': 'work_format', 'value': 'remote',
                 'open_vacancies': remote_c, 'new_vacancies': 2, 'reconstructed': False},
                {'day': day, 'country': 'KZ', 'profession': '', 'dimension': 'work_format', 'value': 'office',
                 'open_vacancies': open_c - remote_c, 'new_vacancies': 1, 'reconstructed': False},
            ])
            conn.execute(sa.insert(tables.profession_metrics_daily), {
                'day': day, 'country': 'KZ', 'profession': '', 'open_vacancies': open_c,
                'new_vacancies': 4, 'closed_vacancies': closed_c, 'median_days_open': 9.5,
                'unique_companies': open_c - 2, 'reconstructed': False,
            })
        # Two completed weeks (ending <= today)
        w1 = week_monday(today) - timedelta(days=14)
        w2 = week_monday(today) - timedelta(days=7)
        conn.execute(sa.insert(tables.company_weekly), [
            {'week_start': w1, 'country': 'KZ', 'company': 'Kaspi.kz', 'open_vacancies': 20,
             'with_salary_count': 5, 'top_professions_json': ['Backend Developer'], 'reconstructed': False},
            {'week_start': w2, 'country': 'KZ', 'company': 'Kaspi.kz', 'open_vacancies': 25,
             'with_salary_count': 7, 'top_professions_json': ['Backend Developer', 'QA Engineer'], 'reconstructed': False},
        ])

    # 1. /market/salaries/history: 7d is sufficient; 30d must be insufficient (7 < 30)!
    sal7 = client.get('/market/salaries/history', params={'days': 7})
    assert sal7.status_code == 200, sal7.text
    s7 = sal7.json()
    assert s7['insufficient_history'] is False
    assert s7['comparable_days'] == 7
    assert s7['required_days'] == 7
    assert s7['currencies'][0]['change'] == 50_000
    assert s7['currencies'][0]['change_pct'] == 10.0

    sal30 = client.get('/market/salaries/history', params={'days': 30}).json()
    assert sal30['insufficient_history'] is True
    assert sal30['comparable_days'] == 7
    assert sal30['required_days'] == 30
    assert sal30['currencies'][0]['change'] is None
    assert sal30['currencies'][0]['change_pct'] is None

    # 2. /market/breakdown/history: 7d sufficient, 30d insufficient
    b7 = client.get('/market/breakdown/history', params={'dimension': 'work_format', 'days': 7}).json()
    assert b7['insufficient_history'] is False
    remote7 = next(s for s in b7['segments'] if s['value'] == 'remote')
    assert remote7['latest_open'] == 6
    assert remote7['change_open'] == 2
    assert remote7['change_share'] == 0.1

    b30 = client.get('/market/breakdown/history', params={'dimension': 'work_format', 'days': 30}).json()
    assert b30['insufficient_history'] is True
    remote30 = next(s for s in b30['segments'] if s['value'] == 'remote')
    assert remote30['change_open'] is None
    assert remote30['change_share'] is None

    # 3. /market/metrics/history: 7d sufficient, 30d insufficient
    m7 = client.get('/market/metrics/history', params={'days': 7}).json()
    assert m7['insufficient_history'] is False
    assert m7['summary']['latest_open'] == 12
    assert m7['summary']['change_open'] == 2
    assert m7['summary']['latest_median_days_open'] == 9.5

    m30 = client.get('/market/metrics/history', params={'days': 30}).json()
    assert m30['insufficient_history'] is True
    assert m30['summary']['change_open'] is None
    assert m30['summary']['change_companies'] is None

    # 4. /market/companies/weekly: 2 completed weeks satisfy weeks=2, not weeks=4
    c2 = client.get('/market/companies/weekly', params={'weeks': 2, 'limit': 10}).json()
    assert c2['weeks_counted'] == 2
    assert c2['insufficient_history'] is False
    assert c2['companies'][0]['change'] == 5

    c4 = client.get('/market/companies/weekly', params={'weeks': 4, 'limit': 10}).json()
    assert c4['weeks_counted'] == 2
    assert c4['required_weeks'] == 4
    assert c4['insufficient_history'] is True
    assert c4['companies'][0]['change'] is None

    # Validation checks
    assert client.get('/market/breakdown/history', params={'dimension': 'invalid'}).status_code == 422
    assert client.get('/market/salaries/history', params={'currency': 'TOOLONG'}).status_code == 422
    assert client.get('/market/salaries/history', params={'days': 2}).status_code == 422
    assert client.get('/market/companies/weekly', params={'weeks': 100}).status_code == 422


def test_russia_expansion_date_resets_comparable_window():
    from application.market_analytics import RUSSIA_SINCE, build_metrics_history

    # 6 days before RUSSIA_SINCE + 2 days from RUSSIA_SINCE onward -> only 2 comparable days, NOT 8!
    rows = []
    for offset in range(-6, 2):
        day = RUSSIA_SINCE + timedelta(days=offset)
        open_c = 100 if offset < 0 else 250  # Russia expansion jump on RUSSIA_SINCE
        rows.append({
            'day': day, 'country': 'KZ', 'profession': '', 'open_vacancies': open_c,
            'new_vacancies': 10, 'closed_vacancies': 5, 'median_days_open': 9.0,
            'unique_companies': 50, 'reconstructed': False,
        })
    res = build_metrics_history(rows, country='KZ', profession=None, days=7)
    assert res['compared_from'] == RUSSIA_SINCE.isoformat()
    assert res['comparable_days'] == 2
    assert res['required_days'] == 7
    assert res['insufficient_history'] is True
    assert res['summary']['change_open'] is None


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


def test_a_missed_collection_does_not_switch_the_monthly_trend_off(monkeypatch):
    from application.market_analytics import RUSSIA_SINCE, build_metrics_history
    monkeypatch.setattr('application.market_history.RULES_CHANGES', (date(2026, 1, 1),))

    def rows(days, reconstructed=()):
        return [{'day': RUSSIA_SINCE + timedelta(days=offset), 'country': 'KZ', 'profession': '', 'open_vacancies': 100 + offset,
                 'new_vacancies': 1, 'closed_vacancies': 0, 'median_days_open': 9.0, 'unique_companies': 50,
                 'reconstructed': offset in reconstructed} for offset in days]
    one_missed = build_metrics_history(rows(range(30), {12}), country='KZ', profession=None, days=30)
    assert one_missed['insufficient_history'] is False and one_missed['comparable_days'] == 29
    assert one_missed['summary']['change_open'] == 29
    before_todays_run = build_metrics_history(rows(range(29)), country='KZ', profession=None, days=30)
    assert before_todays_run['insufficient_history'] is False
    assert build_metrics_history(rows(range(26)), country='KZ', profession=None, days=30)['insufficient_history'] is True
    assert build_metrics_history(rows(range(5)), country='KZ', profession=None, days=7)['insufficient_history'] is True
