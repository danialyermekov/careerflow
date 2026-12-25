"""Developers by programming language: which postings count, and that they never count twice in the totals."""
from datetime import timedelta

import pytest
import sqlalchemy as sa

from application.market_vacancies import MarketVacancies
from application.profession_names import resolve_profession
from application.profession_pages import LANGUAGES_BY_SLUG, PAGES_BY_SLUG, languages_overview, profession_slug
from domain.languages import LANGUAGE_MIN_JOBS, LANGUAGES, counted_as, is_counted_as, languages_of, professions_of
from infrastructure import database, market_store, tables
from ingestion import history
from ingestion.analytics import record_analytics
from ingestion.classify import PROFESSION_RULES


@pytest.mark.parametrize('title, expected', [
    ('Java-разработчик', {'Java Developer'}),
    ('JavaScript Developer', set()),
    ('Java Script программист', set()),
    ('Senior Python/Go Engineer', {'Python Developer', 'Go Developer'}),
    ('Питон разработчик', {'Python Developer'}),
    ('Backend-разработчик (Django)', {'Python Developer'}),
    ('GO разработчик', {'Go Developer'}),
    ('Go-разработчик', {'Go Developer'}),
    ('Senior Go-инженер', {'Go Developer'}),
    ('Middle+ Go-developer', {'Go Developer'}),
    ('Go-to-market engineer', set()),
    ('Go-live support engineer', set()),
    ('Программист С# Middle', {'C# Developer'}),  # the letter is Cyrillic
    ('Middle .NET Developer', {'C# Developer'}),
    ('Разработчик C# / C++', {'C# Developer', 'C++ Developer'}),
    ('Инженер-программист С++', {'C++ Developer'}),
    ('Разработчик Битрикс24', {'PHP Developer'}),
    ('Разработчик РНР', {'PHP Developer'}),
])
def test_languages_named_in_the_title(title, expected):
    assert set(languages_of({'profession': 'Software Engineer', 'title': title, 'skills': []})) == expected


@pytest.mark.parametrize('profession, title, skills, expected', [
    ('Software Engineer', 'Инженер-программист', ['linux', 'c++'], ('C++ Developer',)),
    ('Backend Developer', 'Backend Developer', ['sql', 'python'], ('Python Developer',)),
    ('Software Engineer', 'SQL-разработчик', ['c#', 'sql'], ()),  # the title names another technology
    ('Software Engineer', 'Инженер-программист', ['python'], ()),  # any programmer may be asked for some Python
    ('Backend Developer', 'Backend Developer', ['java', 'python'], ()),
    ('Backend Developer', 'Backend Developer', ['java', 'kotlin'], ()),
    ('Backend Developer', 'Backend Developer', [], ()),
    ('Backend Developer', 'Java Developer', ['python'], ('Java Developer',)),
    ('Data Engineer', 'Python Data Engineer', ['python'], ()),
    ('Full-stack Developer', 'Full-stack Java Developer', ['java'], ()),
])
def test_the_only_language_among_the_skills_decides_when_the_title_names_none(profession, title, skills, expected):
    assert languages_of({'profession': profession, 'title': title, 'skills': skills}) == expected


def test_a_posting_counts_under_its_profession_and_each_language():
    row = {'profession': 'Backend Developer', 'title': 'Python/Go Developer', 'skills': []}
    assert counted_as(row) == ('Backend Developer', 'Python Developer', 'Go Developer')
    assert is_counted_as(row, 'Go Developer') and is_counted_as(row, 'Backend Developer')
    assert is_counted_as(row, ('Java Developer', 'Go Developer')) and not is_counted_as(row, 'Java Developer')
    assert professions_of('Data Analyst') == ('Data Analyst',)


def test_names_slugs_and_aliases_do_not_clash_with_professions():
    assert not set(LANGUAGES) & {name for name, _ in PROFESSION_RULES}
    assert len(PAGES_BY_SLUG) == len(PROFESSION_RULES) + len(LANGUAGES)
    assert (profession_slug('C# Developer'), profession_slug('C++ Developer')) == ('csharp-developer', 'cpp-developer')
    assert all(resolve_profession(name) == name and resolve_profession(slug) == name for slug, name in LANGUAGES_BY_SLUG.items())
    assert (resolve_profession('Java'), resolve_profession('.NET'), resolve_profession('c++')) == (
        'Java Developer', 'C# Developer', 'C++ Developer')


def _posting(index, title, now, profession='Backend Developer', **values):
    return {'source': 'freehire', 'source_id': f'v{index}', 'title': title, 'company': f'Company {index}',
            'url': f'https://freehire.me/jobs/{index}', 'profession': profession, 'skills': ['sql'], 'nice_skills': [],
            'location_country': 'KZ', 'location_city': 'almaty', 'work_format': 'office', 'is_remote': False,
            'worldwide': False, 'eligible_countries': ['KZ'], 'salary_min': 1000 + index, 'salary_max': None,
            'salary_currency': 'USD', 'salary_period': 'month', 'published_at': now - timedelta(days=1),
            'first_seen_at': now, 'last_seen_at': now, **values}


@pytest.fixture
def market(isolated_db):
    now = database.now()
    rows = [_posting(index, 'Java Developer', now) for index in range(LANGUAGE_MIN_JOBS)]
    rows += [_posting(100, 'Python/Go Developer', now), _posting(101, 'Backend Developer', now),
             _posting(102, 'C++ Developer', now, 'Software Engineer'), _posting(103, 'Data Analyst', now, 'Data Analyst')]
    with isolated_db.begin() as connection:
        connection.execute(sa.insert(tables.vacancies), rows)
        record_analytics(connection, ['KZ'], now)
        history.record(connection, ['KZ'], now)
    return now, len(rows)


def test_the_history_of_a_language_is_stored_and_the_whole_market_counts_each_posting_once(market):
    now, total = market
    totals, skills, snapshot = market_store.list_market('KZ', None, now.date())
    assert sum(row['open_vacancies'] for row in totals) == snapshot['open'] == total
    assert not {row['profession'] for row in totals} & set(LANGUAGES)
    assert [(row['skill'], row['open_vacancies']) for row in skills] == [('sql', total)]

    for name, count in (('Java Developer', LANGUAGE_MIN_JOBS), ('Python Developer', 1), ('Go Developer', 1), ('C++ Developer', 1)):
        totals, skills, snapshot = market_store.list_market('KZ', name, now.date())
        assert [(row['profession'], row['open_vacancies'], row['reconstructed']) for row in totals] == [(name, count, False)]
        assert (skills[0]['open_vacancies'], snapshot['open']) == (count, count)
        assert len(market_store.list_recent_vacancies(name, 'KZ', now - timedelta(days=30))) == count
        assert market_store.list_profession_metrics_daily('KZ', name, now.date())[0]['open_vacancies'] == count
    assert market_store.list_salary_daily('KZ', 'Java Developer', '', now.date(), 'USD')[-1]['median'] == 1012
    levels = market_store.list_market_breakdown_daily('KZ', 'city', 'Java Developer', now.date())
    assert [(row['value'], row['open_vacancies']) for row in levels] == [('almaty', LANGUAGE_MIN_JOBS)]


def test_stored_days_get_no_language_rows_later(market, isolated_db):
    """hh.kz postings are deleted once closed: earlier days counted from what is left would show false growth."""
    now, _ = market
    with isolated_db.begin() as connection:
        connection.execute(sa.delete(tables.vacancy_days).where(tables.vacancy_days.c.profession.in_(LANGUAGES)))
        history.record(connection, ['KZ'], now + timedelta(days=1))
    totals = market_store.list_market('KZ', 'Java Developer', now.date())[0]
    assert totals == []


def test_languages_with_enough_postings_are_offered(market, client):
    body = client.get('/market/professions').json()
    assert 'Java Developer' not in {item['profession'] for item in body['items']}
    assert [(item['profession'], item['slug'], item['open']) for item in body['languages']] == [
        ('Java Developer', 'java-developer', LANGUAGE_MIN_JOBS)]
    page = client.get('/market/vacancies', params={'profession': 'python'}).json()
    assert (page['total'], page['items'][0]['title']) == (1, 'Python/Go Developer')
    assert client.get('/market/salaries', params={'profession': 'java-developer'}).json()['groups'][0]['median'] == 1012


def test_several_names_find_a_posting_once(market):
    now, _ = market
    postings = MarketVacancies(lambda profession: market_store.list_recent_vacancies(profession, 'KZ', now - timedelta(days=30)), 'KZ')
    assert postings.get('Backend Developer', None, None, 0, 5)['total'] == LANGUAGE_MIN_JOBS + 2
    assert postings.get(('Backend Developer', 'Java Developer', 'C++ Developer'), None, None, 0, 5)['total'] == LANGUAGE_MIN_JOBS + 3
    assert postings.get('Go Developer', None, None, 0, 5)['total'] == 1  # taken from the whole market kept in memory
    assert languages_overview(postings.open_postings(None))[0]['open'] == LANGUAGE_MIN_JOBS
