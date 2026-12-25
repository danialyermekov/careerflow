from datetime import datetime, timezone

import pytest

from api.routes import vacancies
from application import salary_page
from application.salary_page import salaries_overview
from application.seo_summary import summary

NOW = datetime(2026, 12, 24, 6, tzinfo=timezone.utc)


def posting(number, amount, profession='Data Analyst', **extra):
    return {'title': f'Job {number}', 'company': f'Company {number}', 'url': f'https://example.org/{number}', 'source': 'freehire', 'source_id': str(number),
            'profession': profession, 'skills': ['sql'], 'nice_skills': [], 'location_country': 'KZ', 'location_city': 'almaty', 'seniority': None,
            'experience': None, 'work_format': 'office', 'is_remote': False, 'worldwide': False, 'eligible_countries': ['KZ'],
            'published_at': NOW, 'first_seen_at': NOW, 'last_seen_at': NOW,
            'salary_min': amount, 'salary_max': amount, 'salary_currency': 'KZT', 'salary_period': 'month', **extra}


ROWS = [*(posting(i, 400_000 + i * 50_000) for i in range(5)),
        *(posting(20 + i, 900_000, 'Backend Developer', title=f'Middle Java developer {i}', skills=['java'], location_city='astana') for i in range(5)),
        posting(40, 9_000, 'QA Engineer', salary_currency='USD'), posting(41, None, 'QA Engineer')]


def test_professions_levels_skills_and_cities_are_compared_in_one_currency(monkeypatch):
    monkeypatch.setattr(salary_page, 'SKILL_SAMPLE', 5)
    found = salaries_overview([*ROWS, {**ROWS[0], 'source_id': '99'}], 'KZ')  # the last is a repost of the first
    assert (found['currency'], found['open'], found['with_salary']) == ('KZT', 12, 10)
    listed = [(row['profession'], row['salary']['median'], row['salary']['count']) for row in found['professions']]
    assert listed == [('Backend Developer', 900_000, 5), ('Java Developer', 900_000, 5), ('Data Analyst', 500_000, 5)]
    assert found['professions'][0]['levels']['middle']['median'] == 900_000 and found['professions'][0]['levels']['senior'] is None
    assert found['levels']['middle']['count'] == 5 and found['salary']['count'] == 10
    assert [(row['skill'], row['median']) for row in found['skills']] == [('java', 900_000), ('sql', 500_000)]
    assert [(row['city'], row['median']) for row in found['cities']] == [('astana', 900_000), ('almaty', 500_000)]


def test_a_skill_needs_more_salaries_than_a_profession():
    assert salaries_overview(ROWS, 'KZ')['skills'] == []
    empty = salaries_overview([], 'RU')
    assert empty['currency'] == 'RUB' and empty['salary'] is None and empty['professions'] == [] and empty['levels']['lead'] is None


def test_endpoint(client, monkeypatch):
    monkeypatch.setattr(vacancies.market_vacancies, 'load', lambda profession: ROWS)
    monkeypatch.setattr(vacancies.market_vacancies, '_cache', {})
    body = client.get('/market/salaries/overview').json()
    assert body['country'] == 'KZ' and body['professions'][0]['slug'] == 'backend-developer'


@pytest.mark.parametrize('lang', ['', 'ru/', 'kk/'])
def test_page_holds_the_numbers_for_search_engines(lang):
    block, dataset = summary(f'{lang}salaries', ROWS)
    assert '/professions/data-analyst">' in block and 'Middle' in block and '{' not in block and '{' not in dataset['name']
    assert summary(f'{lang}salaries', [])[0].count('<li>') == 0
