"""Fields that careerflow-cli (github.com/danialyermekov/careerflow-cli) reads from the public API.

The CLI is released separately and stays installed on people's machines, so renaming or dropping
one of these fields breaks every copy in use. Add a field here when the CLI starts reading it.
"""
import json
from datetime import timedelta
from pathlib import Path

from api.routes import vacancies as vacancy_routes
from infrastructure import database
from test_junior_market import posting as junior_posting
from test_market_history import add_daily, add_vacancy, fresh_history  # noqa: F401 - fixture
from test_market_vacancies import posting as market_posting
from test_profession_pages import posting as salary_posting
from application.profession_pages import MIN_SAMPLE

HISTORY = {'country', 'updated', 'days', 'snapshot', 'series', 'professions', 'skills'}
SNAPSHOT = {'open', 'country', 'remote', 'sources'}
POINT = {'day', 'open', 'new', 'reconstructed'}
HISTORY_PROFESSION = {'profession', 'open', 'change'}
HISTORY_SKILL = {'skill', 'open', 'share', 'change'}

JUNIORS = {'country', 'updated', 'open', 'junior', 'in_country', 'remote', 'experience', 'professions', 'skills',
           'companies', 'salary'}
JUNIOR_PROFESSION = {'profession', 'junior', 'open', 'share'}

SALARIES = {'profession', 'open', 'with_salary', 'period', 'groups'}
SALARY_GROUP = {'currency', 'count', 'median', 'p25', 'p75'}

VACANCIES = {'total', 'offset', 'items'}
VACANCY = {'title', 'company', 'url', 'source', 'location_country', 'location_city', 'work_format', 'seniority',
           'salary_min', 'salary_max', 'salary_currency', 'salary_period', 'published_at', 'profession', 'skills'}
SKILLS_HISTORY = {'country', 'profession', 'days', 'updated', 'compared_from', 'dates', 'totals', 'reconstructed', 'skills'}
SKILLS_HISTORY_ITEM = {'skill', 'open', 'share', 'change', 'series', 'shares'}


def missing(expected, body):
    return expected - set(body)


def test_market_history_keeps_the_fields_the_cli_reads(client, isolated_db, fresh_history):  # noqa: F811
    today = database.now().date()
    for day, open_ in ((today - timedelta(days=1), 10), (today, 12)):
        add_daily(isolated_db, day, 'Data Analyst', '', open_, new=2)
        add_daily(isolated_db, day, 'Data Analyst', 'sql', open_ // 2)
    add_vacancy(isolated_db, 'kz', database.now(), location_country='KZ', worldwide=False, eligible_countries=['KZ'])

    body = client.get('/market/history').json()
    assert not missing(HISTORY, body)
    assert not missing(SNAPSHOT, body['snapshot'])
    assert body['series'] and not missing(POINT, body['series'][0])
    assert body['professions'] and not missing(HISTORY_PROFESSION, body['professions'][0])
    one = client.get('/market/history', params={'profession': 'Data Analyst', 'days': 7}).json()
    assert one['skills'] and not missing(HISTORY_SKILL, one['skills'][0])
    sh = client.get('/market/skills/history', params={'profession': 'Data Analyst', 'days': 7}).json()
    assert not missing(SKILLS_HISTORY, sh)
    assert sh['skills'] and not missing(SKILLS_HISTORY_ITEM, sh['skills'][0])


def test_market_juniors_keeps_the_fields_the_cli_reads(client, monkeypatch):
    monkeypatch.setattr(vacancy_routes.market_vacancies, 'open_postings', lambda profession: [
        junior_posting(n, experience='none' if n % 2 else '1-3', company=f'Co {n % 3}') for n in range(12)])
    body = client.get('/market/juniors', params={'experience': '1-3'}).json()
    assert not missing(JUNIORS, body)
    assert {'none', 'one_to_three'} <= set(body['experience'])
    assert body['professions'] and not missing(JUNIOR_PROFESSION, body['professions'][0])
    assert body['skills'] and not missing({'skill', 'share'}, body['skills'][0])
    assert body['companies'] and not missing({'company', 'open'}, body['companies'][0])
    assert not missing({'open', 'with_salary', 'period', 'groups'}, body['salary'])


def test_market_salaries_keeps_the_fields_the_cli_reads(client, monkeypatch):
    monkeypatch.setattr(vacancy_routes.market_vacancies, 'load', lambda profession: [
        salary_posting(2000) for _ in range(MIN_SAMPLE)])
    monkeypatch.setattr(vacancy_routes.market_vacancies, '_cache', {})
    body = client.get('/market/salaries', params={'profession': 'Data Analyst', 'place': 'remote'}).json()
    assert not missing(SALARIES | {'updated'}, body)
    assert body['groups'] and not missing(SALARY_GROUP, body['groups'][0])


def test_market_vacancies_keeps_the_fields_and_filters_the_cli_uses(client, monkeypatch):
    monkeypatch.setattr(vacancy_routes.market_vacancies, 'load', lambda profession: [
        market_posting('Junior A', profession=profession or 'Data Analyst', experience='none', salary_min=300000,
                       salary_max=400000, salary_currency='KZT', salary_period='month')])
    monkeypatch.setattr(vacancy_routes.market_vacancies, '_cache', {})
    params = {'profession': 'Data Analyst', 'place': 'country', 'level': 'junior', 'limit': 25, 'offset': 0}
    response = client.get('/market/vacancies', params=params)
    assert response.status_code == 200, response.text
    body = response.json()
    assert not missing(VACANCIES | {'updated', 'sources', 'with_salary'}, body)
    match = client.post('/market/vacancies/match', json={'skills': ['sql', 'python'], 'limit': 1})
    assert match.status_code == 200, match.text
    assert not missing({'updated', 'sources', 'with_salary'}, match.json())
    for level in ('junior', 'junior-1-3', 'middle', 'senior', 'lead'):
        assert client.get('/market/vacancies', params={'level': level}).status_code == 200
    assert client.get('/market/vacancies', params={'city': 'astana', 'work_format': 'office'}).status_code == 200
    items = client.get('/market/vacancies').json()['items']
    assert items and not missing(VACANCY, items[0])


def test_cli_device_login_routes_exist(client):
    assert {'/cli/auth/start', '/cli/auth/poll', '/cli/auth/tokens', '/cli/auth/logout'} <= client.app.openapi()['paths'].keys()
    assert client.app.url_path_for('serve_cli_login_page') == '/cli'


def test_the_rules_shared_with_the_cli_have_not_drifted():
    """The CLI keeps its own copy of these tables and the same contracts/market_rules.json in its tests.

    A failure here means that a table changed: change the file in both repositories, and the CLI with it."""
    from application.market_vacancies import CURRENCY_TO_KZT
    from application.profession_names import LANGUAGE_ALIASES, PROFESSION_ALIASES, PROFESSIONS
    from application.profession_pages import KZT_PER_RUB
    from application.vacancy_matches import IMPLIED
    from domain.languages import LANGUAGES
    from domain.postings import CITY_TABLES

    rules = json.loads((Path(__file__).parent / 'contracts' / 'market_rules.json').read_text(encoding='utf-8'))
    assert rules['professions'] == list(PROFESSIONS)
    assert rules['profession_aliases'] == PROFESSION_ALIASES
    assert rules['languages'] == list(LANGUAGES)
    assert rules['language_aliases'] == LANGUAGE_ALIASES
    assert rules['implied_skills'] == {skill: list(others) for skill, others in IMPLIED.items()}
    assert rules['cities'] == CITY_TABLES
    assert rules['currency_to_kzt'] == CURRENCY_TO_KZT and KZT_PER_RUB == CURRENCY_TO_KZT['RUB']
