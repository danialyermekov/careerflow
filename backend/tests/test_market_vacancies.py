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
    assert page == {'updated': '2026-12-16', 'total': 4, 'sources': {'freehire': 4}, 'sites': {'freehire.me': 4}, 'with_salary': 0, 'no_city': 4, 'offset': 2,
                    'cities': [], 'items': [page['items'][0]]} and page['items'][0]['title'] == 'Junior Analyst'
    assert calls == [None]  # cached


def test_sources_and_salaries_describe_every_counted_posting_not_the_page():
    rows = [posting('Hh month', source='hh', salary_min=300, salary_currency='KZT', salary_period='month', days_ago=1),
            posting('Hourly', salary_max=60, salary_currency='USD', salary_period='hourly', days_ago=2),
            posting('Hh none', source='hh', days_ago=3, skills=['java', 'go', 'rust']),
            posting('Other', source='hh', profession='Backend Developer', days_ago=4)]
    market = MarketVacancies(lambda profession: rows, clock=lambda: 0)
    facts = {'updated': '2026-12-16', 'total': 4, 'sources': {'hh': 3, 'freehire': 1}, 'with_salary': 2}
    for offset, limit in ((0, 1), (0, 20), (3, 1), (20, 5)):
        page = market.get(None, None, None, offset, limit)
        assert {key: page[key] for key in facts} == facts
    assert market.get(None, None, None, 0, 1, has_salary=True)['total'] == facts['with_salary']
    assert market.get(None, None, None, 0, 1, source='hh')['sources'] == {'hh': 3}

    for limit in (1, 20):  # they follow `total`: the postings left by missing_max, not all the filters keep
        matched = market.match(['sql', 'python'], 'Data Analyst', None, None, 0, limit, missing_max=0)
        everything = market.match(['sql', 'python'], 'Data Analyst', None, None, 0, limit)
        assert everything['total'] == sum(everything['sources'].values()) == 3 and everything['updated'] == '2026-12-16'
        assert matched['total'] == sum(matched['sources'].values()) and matched['total'] < everything['total']

    nothing = market.get(None, None, None, 0, 20, q='no such title')
    assert (nothing['total'], nothing['sources'], nothing['with_salary'], nothing['updated']) == (0, {}, 0, '2026-12-16')
    assert MarketVacancies(lambda profession: [], clock=lambda: 0).get(None, None, None, 0, 20)['updated'] is None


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

    # What a new skill opens: only the postings that did not fit without it, whatever the CLI calls the skill.
    what_if = {'skills': ['Python', 'SQL', 'Apache Airflow'], 'unlocked_by': ['Apache Airflow'], 'missing_max': 0}
    assert [item['title'] for item in client.post('/market/vacancies/match', json=what_if).json()['items']] == ['One Away DE']
    known = {**what_if, 'skills': ['Python', 'SQL', 'airflow', 'Apache Airflow']}
    assert client.post('/market/vacancies/match', json=known).json()['items'] == []
    # Django brings Python with it: the vacancy it opens asks for Python alone.
    django = {'skills': ['SQL', 'Django'], 'unlocked_by': ['Django'], 'missing_max': 0}
    assert [item['title'] for item in client.post('/market/vacancies/match', json=django).json()['items']] == ['Exact DS']



def test_city_work_format_all_levels_and_published_after_filters(client, monkeypatch):
    from api.routes import vacancies

    monkeypatch.setattr(vacancies.market_vacancies, 'load', lambda profession: [
        posting('Junior Office Astana', country='KZ', location_city='astana', work_format='office', seniority='Entry-level', days_ago=1),
        posting('Middle Hybrid Almaty', country='KZ', location_city='almaty', work_format='hybrid', seniority='Mid-level', days_ago=2),
        posting('Senior Remote Global', country=None, location_city=None, work_format=None, is_remote=True, seniority='Senior', days_ago=4),
        posting('Team Lead Astana', country='KZ', location_city='astana', work_format='hybrid', seniority='Manager', days_ago=5),
    ])
    monkeypatch.setattr(vacancies.market_vacancies, '_cache', {})

    # City filter normalizes Russian/English names.
    astana = client.get('/market/vacancies', params={'city': 'Астана'}).json()
    assert [i['title'] for i in astana['items']] == ['Junior Office Astana', 'Team Lead Astana']
    # The city picker's options ignore the chosen city but follow every other filter.
    assert astana['cities'] == [{'city': 'astana', 'count': 2}, {'city': 'almaty', 'count': 1}]
    assert client.get('/market/vacancies', params={'work_format': 'hybrid'}).json()['cities'] == [
        {'city': 'almaty', 'count': 1}, {'city': 'astana', 'count': 1}]
    matched = client.post('/market/vacancies/match', json={'skills': ['python'], 'city': 'almaty', 'work_format': 'hybrid'}).json()
    assert [i['title'] for i in matched['items']] == ['Middle Hybrid Almaty']
    assert matched['cities'] == [{'city': 'almaty', 'count': 1}, {'city': 'astana', 'count': 1}]

    # Work format filter (including fallback to 'remote' when DB work_format is None and is_remote=True).
    office = client.get('/market/vacancies', params={'city': 'astana', 'work_format': 'office'}).json()
    assert [i['title'] for i in office['items']] == ['Junior Office Astana']
    hybrid = client.get('/market/vacancies', params={'work_format': 'hybrid'}).json()
    assert [i['title'] for i in hybrid['items']] == ['Middle Hybrid Almaty', 'Team Lead Astana']
    remote = client.get('/market/vacancies', params={'work_format': 'remote'}).json()
    assert [i['title'] for i in remote['items']] == ['Senior Remote Global']
    assert remote['items'][0]['work_format'] == 'remote'

    # Full seniority level filtering.
    assert [i['title'] for i in client.get('/market/vacancies', params={'level': 'middle'}).json()['items']] == ['Middle Hybrid Almaty']
    assert [i['title'] for i in client.get('/market/vacancies', params={'level': 'senior'}).json()['items']] == ['Senior Remote Global']
    assert [i['title'] for i in client.get('/market/vacancies', params={'level': 'lead'}).json()['items']] == ['Team Lead Astana']

    # Incremental published_after filter.
    cutoff = (NOW - timedelta(days=3)).isoformat()
    recent = client.get('/market/vacancies', params={'published_after': cutoff}).json()
    assert [i['title'] for i in recent['items']] == ['Junior Office Astana', 'Middle Hybrid Almaty']

    # Filtered /market/salaries by place and level.
    salary_rows = [
        *[posting(f'KZ Mid {i}', country='KZ', seniority='Mid-level', salary_min=700000, salary_max=700000, salary_currency='KZT', salary_period='month') for i in range(5)],
        *[posting(f'Rem Sen {i}', country=None, seniority='Senior', salary_min=5000, salary_max=5000, salary_currency='USD', salary_period='month') for i in range(5)],
    ]
    monkeypatch.setattr(vacancies.market_vacancies, 'load', lambda profession: salary_rows)
    monkeypatch.setattr(vacancies.market_vacancies, '_cache', {})
    kz_sal = client.get('/market/salaries', params={'profession': 'Data Analyst', 'place': 'country', 'level': 'middle'}).json()
    assert kz_sal['open'] == 5 and kz_sal['place'] == 'country' and kz_sal['level'] == 'middle'
    assert len(kz_sal['groups']) == 1 and kz_sal['groups'][0]['currency'] == 'KZT' and kz_sal['groups'][0]['median'] == 700000
    rem_sal = client.get('/market/salaries', params={'profession': 'Data Analyst', 'place': 'remote', 'level': 'senior'}).json()
    assert rem_sal['open'] == 5 and rem_sal['groups'][0]['currency'] == 'USD' and rem_sal['groups'][0]['median'] == 5000


def test_each_posting_says_why_it_is_open_to_kazakhstan():
    rows = [posting('Office', country='KZ'), posting('World', worldwide=True),
            posting('Listed', eligible_countries=['KZ', 'GE']), posting('Unknown')]
    market = MarketVacancies(lambda profession: rows, clock=lambda: 0)
    by_title = {item['title']: item['eligibility'] for item in market.get(None, None, None, 0, 10)['items']}
    assert by_title == {'Office': 'kz', 'World': 'worldwide', 'Listed': 'kz_listed', 'Unknown': None}
    matched = market.match(['sql'], None, None, None, 0, 10)['items']
    assert {item['title']: item['eligibility'] for item in matched} == by_title


def test_extra_filters_eligibility_fresh_exclude_min_salary_sort_and_missing_max(client, monkeypatch):
    from api.routes import vacancies

    monkeypatch.setattr(vacancies.market_vacancies, 'now', lambda: NOW)
    monkeypatch.setattr(vacancies.market_vacancies, 'load', lambda profession: [
        posting(
            'Junior BI Analyst', company='Kaspi.kz', country='KZ', location_city='almaty',
            skills=['sql', 'python'], salary_min=500000, salary_max=700000, salary_currency='KZT',
            salary_period='month', days_ago=1,
        ),
        posting(
            'Senior Data Analyst', company='Remote Worldwide Inc', country=None, worldwide=True,
            skills=['sql', 'python', 'airflow'], salary_min=24000, salary_max=36000, salary_currency='USD',
            salary_period='annual', days_ago=2,
        ),
        posting(
            'Analytics Engineer', company='EuroTech', country=None, eligible_countries=['KZ', 'GE'],
            skills=['sql', 'python', 'dbt', 'spark'], salary_min=2000, salary_max=2500, salary_currency='EUR',
            salary_period='month', days_ago=5,
        ),
        posting(
            '1C Analyst', company='Russian Corp', country='KZ', location_city='astana',
            skills=['1c', 'sql'], salary_min=150000, salary_max=200000, salary_currency='RUB',
            salary_period='month', days_ago=10,
        ),
        posting(
            'Hourly Consultant', company='Freelance', country=None, worldwide=True,
            skills=['sql', 'python'], salary_min=50, salary_max=70, salary_currency='USD',
            salary_period='hour', days_ago=1,
        ),
        posting(
            'No Salary Role', company='Quiet Co', country='KZ', location_city='almaty',
            skills=['sql', 'python', 'excel'], days_ago=1,
        ),
    ])
    monkeypatch.setattr(vacancies.market_vacancies, '_cache', {})

    # Eligibility filter (also fixes CLI --eligibility).
    assert [i['title'] for i in client.get('/market/vacancies', params={'eligibility': 'worldwide'}).json()['items']] == [
        'Hourly Consultant', 'Senior Data Analyst',
    ]
    assert [i['title'] for i in client.get('/market/vacancies', params={'eligibility': 'kz_listed'}).json()['items']] == [
        'Analytics Engineer',
    ]
    kz = client.get('/market/vacancies', params={'eligibility': 'kz'}).json()
    assert kz['total'] == 3

    # fresh_days filter.
    fresh_3 = client.get('/market/vacancies', params={'fresh_days': 3}).json()
    assert fresh_3['total'] == 4
    assert 'Analytics Engineer' not in [i['title'] for i in fresh_3['items']]
    assert '1C Analyst' not in [i['title'] for i in fresh_3['items']]

    # exclude filter matches title, company and skills (case-insensitive).
    excl = client.get('/market/vacancies', params={'exclude': 'Senior, quiet, 1c'}).json()
    assert [i['title'] for i in excl['items']] == ['Junior BI Analyst', 'Hourly Consultant', 'Analytics Engineer']
    assert excl['total'] == 3

    # min_salary converts USD (500), EUR (540), RUB (5), divides annual by 12, drops hourly and unstated.
    # Monthly upper KZT: Junior BI = 700k, Senior (36k/12*500) = 1.5M, EuroTech (2500*540) = 1.35M, RUB (200k*5) = 1M.
    sal_1m = client.get('/market/vacancies', params={'min_salary': 1_000_000}).json()
    assert sal_1m['total'] == 3
    assert set(i['title'] for i in sal_1m['items']) == {'Senior Data Analyst', 'Analytics Engineer', '1C Analyst'}

    sal_1_4m = client.get('/market/vacancies', params={'min_salary': 1_400_000}).json()
    assert [i['title'] for i in sal_1_4m['items']] == ['Senior Data Analyst']

    # sort=salary puts highest KZT monthly upper bound first and unstated/hourly last.
    by_sal = client.get('/market/vacancies', params={'sort': 'salary'}).json()
    assert [i['title'] for i in by_sal['items'][:4]] == [
        'Senior Data Analyst', 'Analytics Engineer', '1C Analyst', 'Junior BI Analyst',
    ]

    # Combined filters with accurate total and cities.
    combo = client.get('/market/vacancies', params={
        'eligibility': 'kz', 'fresh_days': 7, 'min_salary': 600_000, 'exclude': '1c',
    }).json()
    assert combo['total'] == 1
    assert [i['title'] for i in combo['items']] == ['Junior BI Analyst']
    assert combo['cities'] == [{'city': 'almaty', 'count': 1}]

    # POST /market/vacancies/match supports missing_max, sort='fit', sort='salary', and all new filters.
    mm1 = client.post('/market/vacancies/match', json={
        'skills': ['python', 'sql'], 'missing_max': 1, 'exclude': 'hourly',
    }).json()
    assert mm1['total'] == 4
    assert set(i['title'] for i in mm1['items']) == {
        'Junior BI Analyst', 'Senior Data Analyst', '1C Analyst', 'No Salary Role',
    }

    fit_sorted = client.post('/market/vacancies/match', json={
        'skills': ['python', 'sql'], 'sort': 'fit', 'exclude': 'hourly, 1c',
    }).json()
    assert fit_sorted['items'][0]['title'] == 'Junior BI Analyst'
    assert fit_sorted['items'][-1]['title'] == 'Analytics Engineer'

    sal_match = client.post('/market/vacancies/match', json={
        'skills': ['python', 'sql'], 'sort': 'salary', 'min_salary': 700_000,
    }).json()
    assert [i['title'] for i in sal_match['items']] == ['Senior Data Analyst', 'Analytics Engineer', '1C Analyst', 'Junior BI Analyst']

    # Validation returns 422 on invalid parameter values.
    assert client.get('/market/vacancies', params={'eligibility': 'mars'}).status_code == 422
    assert client.get('/market/vacancies', params={'fresh_days': 0}).status_code == 422
    assert client.get('/market/vacancies', params={'fresh_days': 31}).status_code == 422
    assert client.get('/market/vacancies', params={'min_salary': 0}).status_code == 422
    assert client.get('/market/vacancies', params={'sort': 'fit'}).status_code == 422
    assert client.get('/market/vacancies', params={'exclude': ','.join(f'w{i}' for i in range(11))}).status_code == 422
    assert client.post('/market/vacancies/match', json={'skills': ['sql'], 'missing_max': 4}).status_code == 422
    assert client.post('/market/vacancies/match', json={'skills': ['sql'], 'exclude': ','.join(f'w{i}' for i in range(11))}).status_code == 422


def test_market_companies_aggregates_normalizes_and_filters(client, monkeypatch):
    from api.routes import vacancies

    monkeypatch.setattr(vacancies.market_vacancies, 'load', lambda profession: [
        posting('DA 1', company='Kaspi.kz', country='KZ', location_city='almaty', work_format='office',
                source='hh', skills=['sql', 'python', 'tableau'], salary_min=700000, salary_currency='KZT', salary_period='month'),
        posting('DA 2', company='ТОО Kaspi', country='KZ', location_city='almaty', work_format='office',
                source='freehire', skills=['sql', 'python', 'excel']),
        posting('DA 3', company='KASPI', country='KZ', location_city='astana', work_format='hybrid',
                source='hh', skills=['sql', 'power bi'], salary_min=800000, salary_currency='KZT', salary_period='month'),
        posting('Remote Eng', company='Remote Labs Inc', country=None, worldwide=True, work_format='remote',
                source='himalayas', skills=['python', 'aws', 'docker', 'go'], seniority='Entry-level'),
        posting('Nameless', company='   ', country='KZ', source='hh', skills=['sql']),
    ])
    monkeypatch.setattr(vacancies.market_vacancies, '_cache', {})

    body = client.get('/market/companies').json()
    assert body['country'] == 'KZ'
    assert len(body['items']) == 2
    kaspi = body['items'][0]
    assert kaspi['open'] == 3
    assert kaspi['with_salary'] == 2
    assert kaspi['sources'] == ['freehire', 'hh']
    assert kaspi['top_skills'][:2] == ['sql', 'python']
    assert len(kaspi['top_skills']) == 3

    remote = client.get('/market/companies', params={'place': 'remote', 'eligibility': 'worldwide'}).json()
    assert [row['company'] for row in remote['items']] == ['Remote Labs Inc']
    assert remote['items'][0]['open'] == 1 and remote['items'][0]['with_salary'] == 0

    almaty_office = client.get('/market/companies', params={'city': 'almaty', 'work_format': 'office'}).json()
    assert len(almaty_office['items']) == 1 and almaty_office['items'][0]['open'] == 2

    assert client.get('/market/companies', params={'limit': 51}).status_code == 422
    assert client.get('/market/companies', params={'limit': 0}).status_code == 422


def test_professions_are_read_in_any_case_and_unknown_ones_refused(client, monkeypatch):
    from api.routes import vacancies
    asked = []
    monkeypatch.setattr(vacancies.market_vacancies, 'load', lambda profession: asked.append(profession) or [])
    for name in ('data analyst', 'Data Analyst', 'data-analyst', 'da'):
        assert client.get('/market/vacancies', params={'profession': name}).status_code == 200
    assert asked and set(asked) == {'Data Analyst'}
    for path in ('/market/history', '/market/vacancies', '/market/salaries', '/market/companies', '/market/skills/history'):
        response = client.get(path, params={'profession': 'data analist'})
        assert response.status_code == 404 and 'Data Analyst' in response.json()['detail'], path
    body = {'profession': 'data analist', 'skills': ['sql']}
    assert client.post('/market/vacancies/match', json=body).status_code == 404
    assert client.post('/vacancies/matches', json=body).status_code == 404


def test_the_cities_beside_a_skill_match_count_only_the_chosen_company():
    rows = [{**posting(f'{company} {city}', country='KZ', location_city=city), 'company': company}
            for company, city in (('Kaspi', 'almaty'), ('Kaspi', 'astana'), ('Halyk', 'almaty'))]
    market = MarketVacancies(lambda profession: rows, clock=lambda: 0)
    cities = market.match(['sql'], None, None, None, 0, 10, city='almaty', company='Kaspi')['cities']
    assert {row['city']: row['count'] for row in cities} == {'almaty': 1, 'astana': 1}


def test_annual_salary_is_divided_by_12_for_min_salary_and_sort(client, monkeypatch):
    from api.routes import vacancies

    monkeypatch.setattr(vacancies.market_vacancies, 'now', lambda: NOW)
    monkeypatch.setattr(vacancies.market_vacancies, 'load', lambda profession: [
        posting('Annual 60k USD', salary_min=60_000, salary_max=60_000, salary_currency='USD', salary_period='annual', days_ago=1),
        posting('Monthly 6k USD', salary_min=6_000, salary_max=6_000, salary_currency='USD', salary_period='month', days_ago=1),
    ])
    monkeypatch.setattr(vacancies.market_vacancies, '_cache', {})

    # 10,000 USD/mo == 5,000,000 KZT/mo. 60,000 USD/yr is 5,000 USD/mo (2.5M KZT) and must NOT pass.
    high = client.get('/market/vacancies', params={'min_salary': 5_000_000}).json()
    assert high['total'] == 0
    by_sal = client.get('/market/vacancies', params={'sort': 'salary'}).json()
    assert [i['title'] for i in by_sal['items']] == ['Monthly 6k USD', 'Annual 60k USD']


def test_vacancy_response_includes_salary_gross(client, monkeypatch):
    from api.routes import vacancies

    monkeypatch.setattr(vacancies.market_vacancies, 'now', lambda: NOW)
    monkeypatch.setattr(vacancies.market_vacancies, 'load', lambda profession: [
        posting('Gross Role', salary_min=1_000_000, salary_currency='KZT', salary_period='month', salary_gross=True, days_ago=1),
        posting('Net Role', salary_min=1_000_000, salary_currency='KZT', salary_period='month', salary_gross=False, days_ago=1),
    ])
    monkeypatch.setattr(vacancies.market_vacancies, '_cache', {})

    items = {i['title']: i for i in client.get('/market/vacancies').json()['items']}
    assert items['Gross Role']['salary_gross'] is True
    assert items['Net Role']['salary_gross'] is False

