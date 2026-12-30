"""One employer is one row, however the sources write its name, and its weekly count is not called today's."""
from datetime import date, timedelta

import pytest

from application.employers import employer_key
from application.market_analytics import build_companies_weekly
from application.market_vacancies import aggregate_companies
from ingestion.analytics import compute_company_weekly, week_monday
from tests.test_market_analytics import _posting
from tests.test_mcp_remote import _answer, mcp_market_data  # noqa: F401 (a fixture)

TODAY = date(2026, 12, 30)


@pytest.mark.parametrize('names', [
    ('EPAM Systems', 'EPAM'), ('Andersen', 'Andersen Lab'), ('СБЕР', 'Сбер', 'ПАО Сбербанк', 'Сбер. IT'),
    ('Halyk Bank', 'Halyk', 'Народный банк Казахстана'), ('Freedom Bank', 'АО «Freedom Bank Kazakhstan»')])
def test_the_names_of_one_employer_are_one_row(names):
    rows = [_posting(str(number), TODAY, company=name) for number, name in enumerate(names)]
    assert [item['open'] for item in aggregate_companies(rows)] == [len(names)]
    assert [row['open_vacancies'] for row in compute_company_weekly(rows, week_monday(TODAY), 'KZ', False)] == [len(names)]


def test_companies_of_one_group_stay_apart():
    names = ('Halyk Bank', 'HALYK FINANCE, дочерняя организация АО Народный банк', 'Freedom Bank', 'Freedom Pay', 'СберТех', 'Сбербанк-Сервис', 'Сбер')
    assert len({employer_key(name) for name in names}) == len(names)
    assert employer_key(None) == employer_key('') == ''


def test_weeks_stored_under_each_name_are_added_up():
    this = week_monday(TODAY)
    rows = [{'week_start': week, 'company': name, 'open_vacancies': count, 'with_salary_count': 1, 'top_professions_json': [name], 'reconstructed': False}
            for week, name, count in ((this - timedelta(days=7), 'EPAM', 50), (this - timedelta(days=7), 'EPAM Systems', 20), (this, 'EPAM Systems', 60))]
    found = build_companies_weekly(rows, country='KZ', weeks=2, limit=5, today=TODAY)['companies']
    assert [(row['company'], row['series'], row['previous_open']) for row in found] == [('EPAM Systems', [70, 60], 70)]


def test_the_weekly_table_also_says_what_is_open_today(client, mcp_market_data, monkeypatch):  # noqa: F811
    from api.routes import vacancies
    monkeypatch.setattr(vacancies.market_analytics, '_load_company_weekly', lambda since: [
        {'week_start': date(2026, 12, 21), 'company': name, 'open_vacancies': count, 'with_salary_count': 0, 'top_professions_json': [], 'reconstructed': False}
        for name, count in (('Kaspi 1', 9), ('Closed', 4))])
    found = _answer(client, 'top_companies_weekly')['companies']
    assert [(row['company'], row['latest_open'], row['open_now']) for row in found] == [('Kaspi 1', 9, 1), ('Closed', 4, 0)]
    today = {row['company']: row['open'] for row in _answer(client, 'top_companies')['companies']}
    assert today['Kaspi 1'] == 1


def test_a_company_of_the_russian_site_is_not_labelled_with_the_kazakh_one(client, monkeypatch):
    from api.routes import vacancies
    rows = [_posting('1', TODAY, company='Remote Co', source='hh', url='https://hh.ru/vacancy/1'),
            _posting('2', TODAY, company='Both Co', source='hh', url='https://hh.kz/vacancy/2'),
            _posting('3', TODAY, company='Both Co', title='Other', source='hh', url='https://almaty.hh.ru/vacancy/3'),
            _posting('4', TODAY, company='Free Co', source='freehire', url='https://example.org/4')]
    monkeypatch.setattr(vacancies.market_vacancies, 'companies', lambda **_: aggregate_companies(rows))
    found = {row['company']: row['sources'] for row in _answer(client, 'top_companies')['companies']}
    assert found == {'Remote Co': ['hh.ru'], 'Both Co': ['hh.kz', 'hh.ru'], 'Free Co': ['freehire.me']}
