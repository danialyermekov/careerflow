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
    monkeypatch.setattr(vacancies.market_vacancies, 'load', lambda profession: [
        posting('Junior A', profession=profession or 'Data Analyst', experience='none', days_ago=1),
        posting('Early B', profession=profession or 'Data Analyst', experience='1-3', days_ago=2),
        posting('Senior C', profession=profession or 'Data Analyst', seniority='Senior', experience='1-3', days_ago=3),
    ])
    monkeypatch.setattr(vacancies.market_vacancies, '_cache', {})
    junior = client.get('/market/vacancies', params={'profession': 'Data Analyst', 'level': 'junior'}).json()
    assert [item['title'] for item in junior['items']] == ['Junior A'] and junior['total'] == 1
    early = client.get('/market/vacancies', params={'profession': 'Data Analyst', 'level': 'junior-1-3'}).json()
    assert [item['title'] for item in early['items']] == ['Junior A', 'Early B'] and early['total'] == 2
    assert client.get('/market/vacancies').json()['total'] == 3
    assert client.get('/market/vacancies', params={'level': 'invalid'}).status_code == 422
    assert client.get('/market/vacancies', params={'limit': 500}).status_code == 422


def test_search_salary_and_source_filters_paginate_on_the_server(client, monkeypatch):
    from api.routes import vacancies
    monkeypatch.setattr(vacancies.market_vacancies, 'load', lambda profession: [
        posting('Senior Data Analyst', company='Kaspi.kz', source='hh', salary_min=800000, salary_max=1000000, salary_currency='KZT', salary_period='month', days_ago=1),
        posting('BI Analyst', company='Kaspi Bank', source='freehire', salary_min=None, salary_max=None, days_ago=2),
        posting('Data Analyst', company='Halyk', source='hh', salary_min=600000, salary_max=None, salary_currency='KZT', salary_period='month', days_ago=3),
        posting('Analytics Engineer', company='Remote Corp', source='himalayas', salary_min=70000, salary_max=90000, salary_currency='USD', salary_period='annual', days_ago=4),
    ])
    monkeypatch.setattr(vacancies.market_vacancies, '_cache', {})

    by_company = client.get('/market/vacancies', params={'q': 'kaspi'}).json()
    assert by_company['total'] == 2
    assert [item['title'] for item in by_company['items']] == ['Senior Data Analyst', 'BI Analyst']

    by_title_and_salary = client.get('/market/vacancies', params={'q': 'analyst', 'has_salary': 'true'}).json()
    assert by_title_and_salary['total'] == 2
    assert [item['company'] for item in by_title_and_salary['items']] == ['Kaspi.kz', 'Halyk']

    by_source_page2 = client.get('/market/vacancies', params={'source': 'hh', 'limit': 1, 'offset': 1}).json()
    assert by_source_page2['total'] == 2
    assert [item['company'] for item in by_source_page2['items']] == ['Halyk']

    assert client.get('/market/vacancies', params={'source': 'unknown'}).status_code == 422


def test_match_postings_by_skills_buckets_and_filters(client, monkeypatch):
    from api.routes import vacancies
    monkeypatch.setattr(vacancies.market_vacancies, 'load', lambda profession: [
        posting('Exact DS', profession='Data Scientist', skills=['python', 'sql'], country='KZ', source='hh', experience='none', days_ago=1),
        posting('One Away DE', profession='Data Engineer', skills=['python', 'sql', 'airflow'], country=None, source='freehire', experience='1-3', days_ago=2),
        posting('Two Away DS', profession='Data Scientist', skills=['python', 'sql', 'spark', 'docker'], country='KZ', source='hh', experience='none', days_ago=3),
        posting('Four Away', profession='Backend Developer', skills=['python', 'go', 'docker', 'kubernetes', 'kafka', 'aws'], country=None, source='himalayas', days_ago=4),
        posting('Sparse Job', profession='Data Scientist', skills=['python'], country='KZ', source='hh', experience='none', days_ago=5),
    ])
    monkeypatch.setattr(vacancies.market_vacancies, '_cache', {})

    all_res = client.post('/market/vacancies/match', json={'skills': ['Python', 'SQL']}).json()
    assert all_res['counts'] == {'all': 5, 'exact': 1, 'one': 1, 'almost': 1, 'matched': 3}
    assert all_res['total'] == 5

    exact = client.post('/market/vacancies/match', json={'skills': ['Python', 'SQL'], 'bucket': 'exact'}).json()
    assert [item['title'] for item in exact['items']] == ['Exact DS']
    assert exact['items'][0]['matched_skills'] == ['python', 'sql']
    assert exact['items'][0]['missing_skills'] == []
    assert exact['items'][0]['matchable'] is True

    one = client.post('/market/vacancies/match', json={'skills': ['Python', 'SQL'], 'bucket': 'one'}).json()
    assert [item['title'] for item in one['items']] == ['One Away DE']
    assert one['items'][0]['missing_skills'] == ['airflow']

    almost = client.post('/market/vacancies/match', json={'skills': ['Python', 'SQL'], 'bucket': 'almost'}).json()
    assert [item['title'] for item in almost['items']] == ['Two Away DS']
    assert almost['items'][0]['missing_skills'] == ['spark', 'docker']

    kz_only = client.post('/market/vacancies/match', json={
        'skills': ['Python', 'SQL'], 'profession': 'Data Scientist', 'place': 'country', 'level': 'junior', 'bucket': 'matched',
    }).json()
    assert kz_only['counts'] == {'all': 3, 'exact': 1, 'one': 0, 'almost': 1, 'matched': 2}
    assert [item['title'] for item in kz_only['items']] == ['Exact DS', 'Two Away DS']

    early = client.post('/market/vacancies/match', json={'skills': ['Python', 'SQL'], 'level': 'junior-1-3', 'bucket': 'one'}).json()
    assert [item['title'] for item in early['items']] == ['One Away DE']

    assert client.post('/market/vacancies/match', json={'skills': ['Python'], 'bucket': 'bad'}).status_code == 422
