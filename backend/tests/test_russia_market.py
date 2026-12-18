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
