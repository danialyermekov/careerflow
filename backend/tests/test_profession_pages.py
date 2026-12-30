import re
from datetime import datetime, timezone
from pathlib import Path

from api.routes import site
from application.profession_pages import MIN_SAMPLE, PAGES_BY_SLUG, PROFESSIONS_BY_SLUG, profession_slug, professions_overview, salaries_by_level, salary_summary
from domain.languages import LANGUAGE_PROFESSIONS, LANGUAGES
from domain.postings import VACANCY_LEVELS
from ingestion.classify import PROFESSION_RULES

NOW = datetime(2026, 12, 16, 6, tzinfo=timezone.utc)
FRONTEND_LIST = Path(__file__).resolve().parents[2] / 'frontend/src/data/professionPages.js'


def posting(salary_min=None, salary_max=None, currency='USD', period='month', **extra):
    return {'title': 'Analyst', 'company': 'Co', 'url': 'https://example.org/a', 'source': 'freehire',
            'profession': 'Data Analyst', 'skills': ['sql'], 'location_country': None, 'seniority': None,
            'published_at': NOW, 'first_seen_at': NOW, 'last_seen_at': NOW, 'salary_min': salary_min,
            'salary_max': salary_max, 'salary_currency': currency, 'salary_period': period, **extra}


def test_slugs_are_readable_and_unique():
    assert profession_slug('UI/UX Designer') == 'ui-ux-designer'
    assert profession_slug('1C Developer') == '1c-developer'
    assert profession_slug('Full-stack Developer') == 'full-stack-developer'
    assert len(PROFESSIONS_BY_SLUG) == len(PROFESSION_RULES)
    assert all(f'professions/{slug}' in site.PUBLIC_PAGES for slug in PAGES_BY_SLUG)


def test_frontend_lists_the_same_professions():
    source = FRONTEND_LIST.read_text(encoding='utf8')
    lists = {name: re.findall(r"'([^']+)'", body) for name, body in re.findall(r'export const (\w+) = \[([^]]*)]', source)}
    assert sorted(lists['PROFESSION_NAMES']) == sorted(name for name, _ in PROFESSION_RULES)
    assert lists['LANGUAGE_NAMES'] == list(LANGUAGES)
    assert lists['LANGUAGE_PROFESSIONS'] == list(LANGUAGE_PROFESSIONS)


def test_salary_summary_converts_to_monthly_and_needs_enough_postings():
    rows = [posting(1000, 2000), posting(3000), posting(24000, None, period='annual'), posting(None, 2500),
            posting(1800, 2200),  # five USD postings: 1500, 3000, 2000, 2500, 2000
            posting(50, 60, period='hour'), posting(None, None), posting(900, currency=None),  # not usable
            *[posting(500000, currency='KZT') for _ in range(MIN_SAMPLE - 1)]]  # too few to show
    summary = salary_summary(rows)
    assert summary['open'] == len(rows)
    assert summary['with_salary'] == 5 + MIN_SAMPLE - 1
    assert summary['groups'] == [{'currency': 'USD', 'count': 5, 'median': 2000, 'p25': 2000, 'p75': 2500}]


def test_salary_summary_orders_currencies_by_sample_size():
    rows = [posting(1000) for _ in range(MIN_SAMPLE)] + [posting(400000, currency='kzt') for _ in range(MIN_SAMPLE + 1)]
    assert [group['currency'] for group in salary_summary(rows)['groups']] == ['KZT', 'USD']
    assert salary_summary([]) == {'open': 0, 'with_salary': 0, 'period': 'month', 'groups': []}


def test_salaries_by_level_count_what_the_level_filter_shows():
    rows = [*[posting(1000, title='Junior/Middle Analyst') for _ in range(MIN_SAMPLE)], posting(9000, seniority='senior'), posting(5000)]
    levels = {row['level']: row for row in salaries_by_level(rows)}
    assert list(levels) == list(VACANCY_LEVELS)
    assert {name: row['open'] for name, row in levels.items()} == {'junior': 5, 'junior-1-3': 5, 'middle': 5, 'senior': 1, 'lead': 0}
    assert levels['junior']['groups'][0]['median'] == 1000 and levels['senior']['groups'] == []


def test_salaries_endpoint(client, monkeypatch):
    from api.routes import vacancies
    monkeypatch.setattr(vacancies.market_vacancies, 'load', lambda profession: [posting(2000) for _ in range(MIN_SAMPLE)])
    monkeypatch.setattr(vacancies.market_vacancies, '_cache', {})
    body = client.get('/market/salaries', params={'profession': 'Data Analyst'}).json()
    assert body['profession'] == 'Data Analyst' and body['groups'][0]['median'] == 2000
    assert [row['level'] for row in body['levels']] == list(VACANCY_LEVELS)
    assert client.get('/market/salaries', params={'profession': 'Data Analyst', 'level': 'senior'}).json()['levels'] == []
    assert client.get('/market/salaries').status_code == 422


def test_professions_overview_and_endpoint(client, monkeypatch):
    from api.routes import vacancies
    rows = [
        *[posting(2000, profession='Data Analyst',
                  skills=['sql', 'python', 'powerbi'] if idx < MIN_SAMPLE - 1 else ['sql', 'excel'],
                  seniority='Entry-level' if idx < 2 else 'Senior',
                  first_seen_at=NOW if idx < 3 else NOW.replace(day=1)) for idx in range(MIN_SAMPLE)],
        posting(None, profession='QA Engineer', skills=['selenium', 'python'], seniority='Entry-level'),
    ]
    overview = professions_overview(rows)
    by_name = {item['profession']: item for item in overview}
    da = by_name['Data Analyst']
    assert da['open'] == MIN_SAMPLE
    assert da['new_7d'] == 3
    assert da['junior'] == 2 and da['junior_share'] == round(2 / MIN_SAMPLE, 3)
    assert da['salary'] is None and da['salary_kzt'] is None  # dollars only: not the market's currency, and not converted
    assert len(da['top_skills']) == 3 and 'sql' in da['top_skills']
    assert by_name['QA Engineer']['salary'] is None and by_name['QA Engineer']['junior_share'] == 1.0
    assert by_name['QA Engineer']['new_7d'] == 1

    monkeypatch.setattr(vacancies.market_vacancies, 'load', lambda profession: rows)
    monkeypatch.setattr(vacancies.market_vacancies, '_cache', {})
    body = client.get('/market/professions').json()
    assert body['country'] == 'KZ'
    assert body['items'][0]['profession'] == 'Data Analyst'
    assert len(body['items']) == len(PROFESSION_RULES)
