from datetime import datetime, timedelta, timezone

from api.routes import vacancies as vacancy_routes
from application.junior_market import junior_market

NOW = datetime(2026, 12, 17, 6, tzinfo=timezone.utc)


def posting(n, profession='Data Analyst', company='Kaspi', **extra):
    return {'source': 'hh', 'source_id': str(n), 'title': f'Analyst {n}', 'company': company, 'profession': profession,
            'skills': ['sql'], 'seniority': None, 'experience': None, 'location_country': 'KZ', 'salary_min': None,
            'salary_max': None, 'salary_currency': None, 'salary_period': None, 'published_at': NOW - timedelta(days=2),
            'first_seen_at': NOW - timedelta(days=2), 'last_seen_at': NOW, **extra}


def test_counts_juniors_by_experience_level_and_title():
    rows = [posting(i) for i in range(8)]
    rows += [posting(10, experience='none', skills=['sql', 'excel'], salary_min=300000, salary_currency='KZT', salary_period='month'),
             posting(11, experience='none', company='Halyk', salary_min=350000, salary_currency='KZT', salary_period='month'),
             posting(12, experience='1-3'),
             posting(13, seniority='Entry-level', location_country=None, company='Remote Co', skills=['python']),
             posting(14, title='Junior QA', profession='QA Engineer', company='Kolesa'),
             posting(15, published_at=NOW - timedelta(days=200), experience='none')]  # stale, left out
    summary = junior_market(rows, 'KZ')
    assert (summary['open'], summary['junior'], summary['in_country'], summary['remote']) == (13, 4, 3, 1)
    assert summary['experience'] == {'none': 2, 'one_to_three': 1}
    assert summary['professions'] == [{'profession': 'Data Analyst', 'junior': 3, 'open': 12, 'share': 0.25}]
    assert summary['skills'][0] == {'skill': 'sql', 'share': 0.75}
    assert summary['companies'] == []  # no company hires more than one junior here
    assert summary['salary']['with_salary'] == 2 and summary['salary']['groups'] == []  # too few to summarise
    assert summary['updated'] == '2026-12-17'


def test_empty_market():
    summary = junior_market([], 'KZ')
    assert (summary['open'], summary['junior'], summary['updated'], summary['professions']) == (0, 0, None, [])


def test_route_returns_the_summary(client, monkeypatch):
    monkeypatch.setattr(vacancy_routes.market_vacancies, 'open_postings', lambda profession: [
        posting(1, experience='none'),
        posting(2, experience='1-3', company='Halyk'),
        posting(3, experience='1-3', seniority='Senior', company='Senior Co'),
    ])
    body = client.get('/market/juniors').json()
    assert (body['country'], body['experience_filter'], body['junior'], body['experience']) == (
        'KZ', None, 1, {'none': 1, 'one_to_three': 2})

    plus = client.get('/market/juniors', params={'experience': '1-3'}).json()
    assert (plus['country'], plus['experience_filter'], plus['junior'], plus['in_country']) == ('KZ', '1-3', 2, 2)
    assert client.get('/market/juniors', params={'experience': '3-6'}).status_code == 422


def test_include_one_to_three_adds_early_experience_postings_without_seniors():
    rows = [posting(i) for i in range(8)]
    rows += [
        posting(10, experience='none', skills=['sql']),
        posting(11, experience='1-3', skills=['sql', 'python']),
        posting(12, experience='1-3', seniority='Senior', skills=['python']),
        posting(13, experience='3-6', skills=['go']),
    ]
    strict = junior_market(rows, 'KZ')
    expanded = junior_market(rows, 'KZ', include_one_to_three=True)
    assert strict['junior'] == 1 and expanded['junior'] == 2
    assert expanded['professions'] == [{'profession': 'Data Analyst', 'junior': 2, 'open': 12, 'share': 0.167}]
    assert {row['skill'] for row in expanded['skills']} == {'sql', 'python'}
