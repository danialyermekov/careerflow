"""Answers of the MCP tools that were empty, changed or contradictory without a word about it (audit of 30 December 2026)."""
from datetime import date, timedelta

import pytest
import sqlalchemy as sa
from conftest import store_daily

from api.routes import vacancies
from application.market_analytics import MarketAnalytics, build_metrics_history
from application.market_vacancies import MarketVacancies
from infrastructure import market_store, tables
from ingestion.analytics import compute_profession_metrics_daily, record_analytics
from tests.test_market_analytics import _dt, _insert_vacancies, _posting
from tests.test_mcp_remote import _answer, mcp_market_data  # noqa: F401 (a fixture)

DAY = date(2026, 12, 26)


@pytest.fixture
def ask(client, mcp_market_data):  # noqa: F811
    return lambda name, **arguments: _answer(client, name, arguments)


@pytest.fixture
def market(monkeypatch):
    def use(*rows):
        found = MarketVacancies(lambda name: [row for row in rows if name in (None, row['profession'])], 'KZ', now=lambda: _dt(DAY))
        monkeypatch.setattr(vacancies, 'market_vacancies', found)
    return use


def test_every_language_is_listed_with_its_count(ask):
    found = ask('list_roles')
    assert {row['profession'] for row in found['languages']} >= {'Go Developer', 'C# Developer', 'PHP Developer', 'C++ Developer'}
    assert '25 open vacancies' in found['languages_note']


def test_a_job_for_two_levels_names_both(ask, market):
    market(_posting('1', DAY, title='Junior / Middle Data Analyst', seniority=None), _posting('2', DAY, title='Junior Data Analyst', seniority='entry-level'))
    both, one = sorted(ask('search_vacancies', level='junior')['items'], key=lambda item: item['id'])
    assert both['levels'] == ['junior', 'middle'] and 'levels' not in one


def test_the_two_sites_of_hh_are_told_apart_in_every_total(ask, market):
    market(_posting('1', DAY, source='hh', url='https://hh.ru/vacancy/1'), _posting('2', DAY, source='hh', url='https://almaty.hh.kz/vacancy/2'))
    both = {'hh.ru': 1, 'hh.kz': 1}
    for found in (ask('search_vacancies'), ask('match_skills_to_vacancies', skills=['python'])):
        assert found['aggregates']['sources'] == found['page_aggregates']['sources'] == both
    assert ask('market_overview')['sources'] == ask('role_brief', profession='ds')['sources'] == both


def test_a_currency_nobody_pays_in_is_named(ask):
    assert ask('salary_trend', currency='XYZ')['note'] == 'No open vacancy here states a salary in XYZ. Stated: KZT, USD.'
    assert 'note' not in ask('salary_trend', currency='kzt')


def test_an_unknown_employer_or_word_is_explained(ask, market):
    market(_posting('1', DAY, company='Halyk Bank', title='Data Scientist'))
    assert ask('search_vacancies', company='Halik')['note'].endswith('Did you mean: Halyk Bank?')
    assert 'No employer named "Halik"' in ask('match_skills_to_vacancies', skills=['sql'], company='Halik')['note']
    assert 'has "тағылымдама" in its title' in ask('search_vacancies', query='тағылымдама')['note']
    assert 'note' not in ask('search_vacancies', company='Halyk', level='lead')  # the employer is there, the level is not
    assert 'note' not in ask('search_vacancies', company='Halyk')


@pytest.mark.parametrize(('link', 'found'), [
    ('https://hh.kz/vacancy/140211431', 'hh:140211431'), ('https://almaty.hh.kz/vacancy/140211431?query=sql', 'hh:140211431'),
    ('https://www.freehire.me/jobs/7/', 'freehire:7'), ('https://jobs.example/apply?id=2', 'freehire:b')])
def test_a_vacancy_is_found_by_the_link_from_a_browser(ask, market, link, found):
    market(_posting('140211431', DAY, source='hh', url='https://hh.kz/vacancy/140211431?tech_source=api'),
           _posting('7', DAY, url='https://freehire.me/jobs/7?ref=x'),
           _posting('a', DAY, url='https://jobs.example/apply?id=1'), _posting('b', DAY, url='https://jobs.example/apply?id=2'))
    assert ask('get_vacancy', id=link)['id'] == found


def test_a_link_that_fits_two_vacancies_finds_neither(client, mcp_market_data, market):  # noqa: F811
    market(_posting('a', DAY, url='https://jobs.example/apply?id=1'), _posting('b', DAY, url='https://jobs.example/apply?id=2'))
    with pytest.raises(AssertionError, match='not found'):
        _answer(client, 'get_vacancy', {'id': 'https://jobs.example/apply'})


@pytest.mark.parametrize(('tool', 'arguments', 'adjusted'), [
    ('top_skills', {'limit': 0}, {'limit': {'asked': 0, 'used': 1}}), ('top_skills', {'limit': 100}, {'limit': {'asked': 100, 'used': 30}}),
    ('match_skills_to_vacancies', {'skills': ['sql'], 'limit': 100, 'missing_max': 10}, {'limit': {'asked': 100, 'used': 25}, 'missing_max': {'asked': 10, 'used': 3}}),
    ('profession_trend', {'profession': 'da', 'days': 1}, {'days': {'asked': 1, 'used': 7}}),
    ('hiring_velocity', {'days': 1000}, {'days': {'asked': 1000, 'used': 365}}), ('skill_trend', {'skills': ['sql'], 'days': 200}, {'days': {'asked': 200, 'used': 90}}),
    ('top_companies_weekly', {'weeks': 0, 'limit': 100}, {'weeks': {'asked': 0, 'used': 1}, 'limit': {'asked': 100, 'used': 50}}),
    ('get_cities_breakdown', {'top': 100}, {'top': {'asked': 100, 'used': 30}}), ('top_companies', {'limit': 20}, None)])
def test_a_number_out_of_range_is_said_to_be_replaced(ask, tool, arguments, adjusted):
    assert ask(tool, **arguments).get('adjusted') == adjusted


def test_ready_keeps_to_the_missing_skills_asked_for(ask, market):
    market(_posting('1', DAY, skills=['sql', 'python']), _posting('2', DAY, skills=['sql', 'excel', 'python']))
    strict = ask('what_if_skills', skills=['sql'], add_skills=['python'], missing_max=0)
    assert [(strict[side]['ready'], strict[side]['matched']) for side in ('before', 'after')] == [(0, 0), (1, 1)]
    assert ask('what_if_skills', skills=['sql'], add_skills=['python'])['after']['ready'] == 2
    assert ask('match_skills_to_vacancies', skills=['sql'], missing_max=0)['ready_count'] == 0


def test_skills_left_out_are_named_in_a_list_and_not_in_prose(ask):
    found = ask('extract_skills', text='Python, SHAP, pyhton, dokcer')
    assert found['skills'] == ['python'] and found['unrecognized_skills'] == ['SHAP', 'pyhton', 'dokcer']
    assert found['did_you_mean'] == {'pyhton': 'python', 'dokcer': 'docker'}
    assert ask('extract_skills', text='sqll')['unrecognized_skills'] == ['sqll']
    prose = ask('extract_skills', text='I have worked with Python for three years, mostly in Almaty, and like it.')
    assert prose['skills'] == ['python'] and 'unrecognized_skills' not in prose


def test_a_closed_vacancy_is_as_old_as_its_publication():
    collected, closed = DAY - timedelta(days=5), DAY - timedelta(days=3)
    rows = [_posting(str(i), collected, closed, published_at=_dt(DAY - timedelta(days=32))) for i in range(5)]
    market_row = compute_profession_metrics_daily(rows, [], DAY, 'KZ', False)[0]
    assert market_row['median_days_open'] == 30


def test_medians_counted_from_the_first_collection_are_not_shown():
    rows = [{'day': date(2026, 12, day), 'open_vacancies': 9, 'new_vacancies': 1, 'closed_vacancies': 6, 'median_days_open': float(day),
             'unique_companies': 3, 'reconstructed': False} for day in (30, 31)]
    assert [point['median_days_open'] for point in build_metrics_history(rows, country='KZ', profession=None, days=7)['series']] == [None, 31.0]


def test_a_restored_day_shows_what_was_counted_when_it_came(isolated_db):
    """The page counted 3 open that day; two have been deleted since, so the analytics restored it later with 1."""
    before = DAY - timedelta(days=1)
    _insert_vacancies(isolated_db, [_posting('1', before, DAY)])
    with isolated_db.begin() as connection:
        record_analytics(connection, ('KZ',), _dt(DAY))
        store_daily(connection, [{'day': before, 'country': 'KZ', 'profession': 'Data Scientist', 'skill': '', 'open_vacancies': 3, 'new_vacancies': 2,
                                  'reconstructed': False}])
        assert connection.scalar(sa.select(tables.profession_metrics_daily.c.open_vacancies).where(tables.profession_metrics_daily.c.day == before).limit(1)) == 1
    analytics = MarketAnalytics(
        'KZ', today=lambda: DAY, load_salary_daily=lambda *a: [], load_breakdown_daily=lambda *a: [], load_company_weekly=lambda *a: [],
        load_metrics_daily=lambda name, since: market_store.list_profession_metrics_daily('KZ', name, since),
        load_open_days=lambda name, since: market_store.list_open_days('KZ', name, since))
    for name in (None, 'Data Scientist'):
        series = analytics.metrics_history(profession=name, days=7)['series']
        assert [(point['open'], point['new'], point['reconstructed']) for point in series] == [(3, 2, True), (1, 0, False)]
