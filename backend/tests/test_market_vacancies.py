from datetime import datetime, timedelta, timezone

from application.market_vacancies import MarketVacancies

NOW = datetime(2026, 12, 16, 6, tzinfo=timezone.utc)


def posting(title, profession='Data Analyst', country=None, seniority=None, days_ago=1, seen=NOW, **extra):
    return {'title': title, 'company': f'Co {title}', 'url': f'https://example.org/{title}', 'source': 'freehire',
            'profession': profession, 'skills': ['sql', 'python', 'sql'], 'location_country': country,
            'seniority': seniority, 'published_at': NOW - timedelta(days=days_ago), 'first_seen_at': NOW,
            'last_seen_at': seen, 'is_remote': country is None, 'worldwide': False, **extra}


def test_lists_postings_open_on_the_latest_day_newest_first_with_filters():
    rows = [posting('Old', days_ago=9), posting('Junior Analyst', country='KZ', days_ago=2),
            posting('Intern', seniority='intern', days_ago=1), posting('Closed', seen=NOW - timedelta(days=3)),
            posting('Backend', profession='Backend Developer')]
    calls = []
    market = MarketVacancies(lambda profession: calls.append(profession) or rows, clock=lambda: 0)
    everything = market.get(None, None, None, 0, 20)
    assert everything['total'] == 4
    assert [item['title'] for item in everything['items']] == ['Intern', 'Backend', 'Junior Analyst', 'Old']
    assert everything['items'][0]['skills'] == ['sql', 'python'] and everything['items'][0]['url'] == 'https://example.org/Intern'
    assert [item['title'] for item in market.get(None, 'country', None, 0, 20)['items']] == ['Junior Analyst']
    assert [item['title'] for item in market.get(None, None, 'junior', 0, 20)['items']] == ['Intern', 'Junior Analyst']
    assert market.get(None, 'remote', 'junior', 0, 20)['total'] == 1
    page = market.get(None, None, None, 2, 1)
    assert page == {'total': 4, 'offset': 2, 'items': [page['items'][0]]} and page['items'][0]['title'] == 'Junior Analyst'
    assert calls == [None]  # cached


def test_endpoint(client, monkeypatch):
    from api.routes import vacancies
    monkeypatch.setattr(vacancies.market_vacancies, 'load', lambda profession: [posting('A', profession=profession or 'Data Analyst')])
    monkeypatch.setattr(vacancies.market_vacancies, '_cache', {})
    body = client.get('/market/vacancies', params={'profession': 'Data Analyst', 'level': 'junior'}).json()
    assert body == {'total': 0, 'offset': 0, 'items': []}
    assert client.get('/market/vacancies').json()['total'] == 1
    assert client.get('/market/vacancies', params={'limit': 500}).status_code == 422
