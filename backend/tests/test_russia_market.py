"""Russia's market on the API: the `country` parameter, its eligibility values, cities and rouble thresholds."""
import pytest
from pydantic import ValidationError

from api.schemas.requests import MarketVacancyFilters
from domain.postings import eligibility, eligibility_values
from test_market_vacancies import posting


def ru_rows(profession=None):
    return [
        posting('Moscow Analyst', country='RU', location_city='moscow', work_format='office', eligible_countries=['RU'],
                salary_min=120000, salary_max=200000, salary_currency='RUB', salary_period='month'),
        posting('Remote RU', eligible_countries=['RU'], salary_max=100000, salary_currency='RUB', salary_period='month',
                work_format='remote'),
        posting('Remote RU open to KZ', eligible_countries=['KZ', 'RU'], work_format='remote', days_ago=2),
    ]


@pytest.fixture
def russia(monkeypatch):
    from api.routes import vacancies
    market = vacancies.MARKETS['RU'][1]
    monkeypatch.setattr(market, 'load', lambda profession: ru_rows(profession))
    monkeypatch.setattr(market, '_cache', {})
    return market


def test_eligibility_values_follow_the_market():
    assert eligibility_values('KZ') == ('kz', 'worldwide', 'kz_listed')
    assert eligibility({'location_country': 'RU'}, 'RU') == 'ru'
    assert eligibility({'eligible_countries': ['KZ', 'RU']}, 'RU') == 'ru_listed'
    assert eligibility({'eligible_countries': ['KZ', 'RU']}, 'KZ') == 'kz_listed'
    assert eligibility({'location_country': 'KZ'}, 'KZ') == 'kz'


def test_russias_vacancies_with_their_cities_and_eligibility(client, russia):
    body = client.get('/market/vacancies', params={'country': 'ru'}).json()
    assert body['total'] == 3 and body['cities'] == [{'city': 'moscow', 'count': 1}]
    assert {item['title']: item['eligibility'] for item in body['items']} == {
        'Moscow Analyst': 'ru', 'Remote RU': 'ru_listed', 'Remote RU open to KZ': 'ru_listed'}
    moscow = client.get('/market/vacancies', params={'country': 'RU', 'city': 'moscow', 'place': 'country'}).json()
    assert [item['title'] for item in moscow['items']] == ['Moscow Analyst']
    assert client.get('/market/companies', params={'country': 'RU'}).json()['country'] == 'RU'
    assert client.get('/market/professions', params={'country': 'RU'}).json()['country'] == 'RU'


def test_russias_salary_threshold_is_in_roubles(client, russia):
    # 150,000 roubles: the 200,000-rouble posting passes, the 100,000-rouble one does not (it would in tenge).
    body = client.get('/market/vacancies', params={'country': 'RU', 'min_salary': 150000}).json()
    assert [item['title'] for item in body['items']] == ['Moscow Analyst']


def test_unknown_markets_and_other_markets_eligibility_are_refused(client, russia):
    assert client.get('/market/vacancies', params={'country': 'US'}).status_code == 422
    assert client.get('/market/vacancies', params={'country': 'RU', 'eligibility': 'kz'}).status_code == 422
    assert client.get('/market/vacancies', params={'country': 'RU', 'eligibility': 'ru'}).json()['total'] == 1
    matched = client.post('/market/vacancies/match', json={'country': 'ru', 'skills': ['sql']})
    assert matched.status_code == 200 and matched.json()['total'] == 3
    assert client.post('/market/vacancies/match', json={'country': 'RU', 'eligibility': 'kz_listed'}).status_code == 422


def test_saved_search_filters_keep_the_market():
    assert MarketVacancyFilters(country='ru', city='moscow').country == 'RU'
    assert MarketVacancyFilters().country == 'KZ'
    with pytest.raises(ValidationError):
        MarketVacancyFilters(country='RU', eligibility='kz')


def test_a_profession_is_taken_from_the_loaded_market_without_another_read():
    from datetime import datetime, timezone
    from application.market_vacancies import MarketVacancies
    seen = datetime(2026, 12, 19, tzinfo=timezone.utc)
    rows = [{'profession': name, 'first_seen_at': seen, 'last_seen_at': seen} for name in ('QA Engineer', 'Data Analyst')]
    loads, clock = [], [0.0]
    market = MarketVacancies(lambda profession: loads.append(profession) or rows, 'RU', clock=lambda: clock[0])
    assert len(market.open_postings(None)) == 2
    part = market.open_postings('Data Analyst')
    assert [row['profession'] for row in part] == ['Data Analyst'] and part[0] is rows[1]
    assert market.open_postings('Data Analyst') is part and loads == [None]
    clock[0] = 10 ** 6  # the part expires with the market it was taken from
    market.open_postings('Data Analyst')
    assert loads == [None, 'Data Analyst']


def test_simultaneous_requests_count_a_filtered_market_once():
    import time
    from concurrent.futures import ThreadPoolExecutor
    from datetime import date
    from application.market_history import MarketHistory
    loads = []

    def load(since):
        loads.append(since)
        time.sleep(0.05)
        return []

    market = MarketHistory(lambda profession, since: ([], [], {}), lambda: date(2026, 12, 19), load_postings=load, country='RU')
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: market.get(None, 30, 'country'), range(4)))
    assert len(loads) == 1 and all(result is results[0] for result in results)


def test_top_missing_skills_cover_every_close_posting_not_the_page_asked_for():
    from datetime import datetime, timezone
    from application.market_vacancies import MarketVacancies
    seen = datetime(2026, 12, 19, tzinfo=timezone.utc)

    def posting(number, skills):
        return {'source': 'freehire', 'source_id': str(number), 'title': f'Data Analyst {number}', 'company': f'Acme {number}',
                'url': f'https://example.com/{number}', 'profession': 'Data Analyst', 'skills': skills, 'nice_skills': [],
                'is_remote': False, 'worldwide': False, 'location_country': 'RU', 'eligible_countries': [],
                'first_seen_at': seen, 'last_seen_at': seen}

    rows = [posting(1, ['python', 'sql', 'docker']), posting(2, ['python', 'sql', 'docker']),
            posting(3, ['python', 'sql', 'airflow', 'docker']), posting(4, ['python', 'sql']),
            posting(5, ['java', 'kafka', 'spring', 'redis', 'go', 'rust'])]  # too far: says nothing about the next skill
    market = MarketVacancies(lambda profession: rows, 'RU')
    expected = [{'skill': 'docker', 'count': 3, 'only_missing': 2}, {'skill': 'airflow', 'count': 1, 'only_missing': 0}]
    for bucket, limit in (('all', 1), ('exact', 20)):
        result = market.match(['python', 'sql'], None, None, None, 0, limit, bucket=bucket)
        assert result['top_missing'] == expected
    assert result['counts'] == {'all': 5, 'exact': 1, 'one': 2, 'almost': 1, 'matched': 4}
