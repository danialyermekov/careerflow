import random
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from api.routes import site, vacancies
from application.city_pages import CITY_PAGES, MARKET_OF_CITY, cities_overview, city_days, city_overview, resolve_page_city
from application.market_analytics import MarketAnalytics
from application.market_vacancies import MarketVacancies
from application.seo_summary import THIN, summary, thin_pages
from domain.postings import CITY_TABLES, distinct_postings
from ingestion.analytics import compute_breakdown_daily

NOW = datetime(2026, 12, 24, 6, tzinfo=timezone.utc)
FRONTEND = Path(__file__).resolve().parents[2] / 'frontend/src'


def posting(number, city, country='KZ', **extra):
    return {'title': f'Job {number}', 'company': f'Company {number}', 'url': f'https://example.org/{number}', 'source': 'freehire', 'source_id': str(number),
            'profession': 'Data Analyst', 'skills': ['sql'], 'nice_skills': [], 'location_country': country, 'location_city': city, 'seniority': None,
            'experience': None, 'work_format': 'office', 'is_remote': False, 'worldwide': False, 'eligible_countries': [country],
            'published_at': NOW, 'first_seen_at': NOW, 'last_seen_at': NOW,
            'salary_min': None, 'salary_max': None, 'salary_currency': None, 'salary_period': None, **extra}


PAY = {'salary_min': 500_000, 'salary_max': 500_000, 'salary_currency': 'KZT', 'salary_period': 'month'}
ROWS = [posting(1, 'almaty', seniority='Entry-level', work_format='hybrid'), posting(2, 'almaty', skills=['python', 'sql'], first_seen_at=NOW - timedelta(days=20)),
        posting(3, 'astana', profession='QA Engineer'), posting(4, None),
        posting(5, None, 'US', is_remote=True, work_format='remote', worldwide=True), *(posting(10 + i, 'astana', **PAY) for i in range(5))]


@pytest.fixture
def postings(monkeypatch):
    for service, rows in ((vacancies.market_vacancies, ROWS), (vacancies.MARKETS['RU'][1], [posting(50, 'moscow', 'RU')])):
        monkeypatch.setattr(service, 'load', lambda profession, rows=rows: [row for row in rows if profession in (None, row['profession'])])
        monkeypatch.setattr(service, '_cache', {})


def test_the_site_and_the_server_have_pages_for_the_same_cities():
    source = (FRONTEND / 'data/cityPages.js').read_text(encoding='utf8')
    listed = {country: re.findall(r"^ +'?([a-z-]+)'?: \[", block, re.M)
              for country, block in re.findall(r'^  (KZ|RU): \{\n(.*?)^  \},', source, re.M | re.S)}
    assert listed == {country: list(cities) for country, cities in CITY_PAGES.items()}
    assert all(set(cities) <= set(CITY_TABLES[country].values()) for country, cities in CITY_PAGES.items())
    assert {f'{lang}cities/{slug}' for slug in MARKET_OF_CITY for lang in ('', 'ru/', 'kk/')} <= site.PUBLIC_PAGES


def test_the_site_writes_the_name_of_every_city_as_the_server_does():
    source = (FRONTEND / 'data/cities.js').read_text(encoding='utf8')
    names = {slug: (en, ru, kk) for slug, en, ru, kk in re.findall(r"'?([\w-]+)'?: \['([^']+)', '([^']+)', '([^']+)'\]", source)}
    for cities in CITY_PAGES.values():
        assert {slug: names[slug] for slug in cities} == cities


def test_a_city_is_found_by_its_name_in_any_language_and_by_its_address():
    assert {resolve_page_city(raw) for raw in ('Алматы', 'almaty', ' Almaty ', 'алма-ата')} == {'almaty'}
    assert resolve_page_city('saint-petersburg') == resolve_page_city('СПб') == 'saint-petersburg'
    assert resolve_page_city('Paris') is None and resolve_page_city('Ridder') is None  # Ridder is known but has no page


def test_overview_counts_what_is_located_in_the_city():
    found = city_overview([*ROWS, {**ROWS[0], 'source_id': '99'}], 'almaty')  # the last is a repost of the first
    assert (found['open'], found['total'], found['share']) == (2, 9, 0.2222)
    assert found['new_7d'] == 1 and found['junior'] == 1
    assert [(row['format'], row['open']) for row in found['formats']] == [('office', 1), ('hybrid', 1), ('remote', 0)]
    assert found['skills'] == [{'skill': 'sql', 'open': 2, 'share': 1.0}, {'skill': 'python', 'open': 1, 'share': 0.5}]
    assert found['groups'] == [] and found['country_salary']['median'] == 500_000
    empty = city_overview([], 'almaty')
    assert empty['open'] == 0 and empty['share'] is None and empty['country_salary'] is None


def test_city_endpoints(client, postings, monkeypatch):
    listed = client.get('/market/cities').json()
    assert [(row['city'], row['open']) for row in listed['items'][:2]] == [('astana', 6), ('almaty', 2)] and len(listed['items']) == 20
    assert [(row['junior'], row['profession'], (row['salary'] or {}).get('median')) for row in listed['items'][:3]] == [
        (0, 'Data Analyst', 500_000), (1, 'Data Analyst', None), (0, None, None)]
    day = NOW.date()
    monkeypatch.setattr(vacancies.market_analytics, '_load_breakdown_daily', lambda dimension, profession, since: [
        {'day': day - timedelta(days=ago), 'value': 'astana', 'open_vacancies': 6 - ago, 'new_vacancies': 0, 'reconstructed': bool(ago)} for ago in (1, 0)])
    monkeypatch.setattr(vacancies.market_analytics, '_load_sources', None)
    monkeypatch.setattr(vacancies.market_analytics, '_cache', {})
    body = client.get('/market/city', params={'city': 'Астана'}).json()
    assert (body['country'], body['city'], body['open'], len(body['levels'])) == ('KZ', 'astana', 6, 5)
    assert body['history']['series'][0] == {'day': str(day - timedelta(days=1)), 'open': 5, 'reconstructed': True}
    assert body['history']['counted_since'] == str(day) and isinstance(body['history']['notes'], list)
    assert client.get('/market/city', params={'city': 'almaty'}).json()['history'] is None
    assert client.get('/market/city', params={'city': 'Paris'}).status_code == 404
    assert client.get('/market/city').status_code == 422


def test_a_day_that_named_only_the_largest_cities_says_nothing_about_the_others():
    dates = ['2026-12-21', '2026-12-22', '2026-12-23', '2026-12-24']
    history = {'dates': dates, 'reconstructed': [False] * 4, 'counted_since': dates[0],
               'notes': [{'day': dates[1], 'kind': 'rules', 'source': None}, {'day': dates[3], 'kind': 'source', 'source': 'hh'}],
               'segments': [{'value': 'astana', 'series': [9, 9, 0, 9]}, {'value': 'taraz', 'series': [0, 12, 0, 12]},
                            {'value': 'oral', 'series': [12, 12, 12, 0]}, {'value': 'other', 'series': [12, 0, 0, 12]}]}
    taraz = city_days(history, 'taraz')
    assert [(point['day'], point['open']) for point in taraz['series']] == [(dates[1], 12), (dates[2], 0), (dates[3], 12)]
    assert [note['day'] for note in taraz['notes']] == [dates[3]]
    assert [point['open'] for point in city_days(history, 'astana')['series']] == [9, 9, 0, 9]
    assert city_days(history, 'oral') is None and city_days(history, 'semey') is None


@pytest.mark.parametrize('lang', ['', 'ru/', 'kk/'])
def test_a_few_vacancies_of_thousands_are_not_zero_percent(lang):
    rows = [posting(1000 + i, 'almaty') for i in range(400)] + [posting(1, 'taraz')]
    for page in ('cities/taraz', 'cities'):
        block, _ = summary(lang + page, rows)
        assert '&lt;1%' in block and not re.search(r'\b0%', block)


@pytest.mark.parametrize('lang', ['', 'ru/', 'kk/'])
def test_pages_hold_the_numbers_for_search_engines(lang):
    block, dataset = summary(f'{lang}cities/almaty', ROWS)
    assert f'href="{f"/{lang}".rstrip("/")}/professions/data-analyst"' in block and 'Job 1' in block and 'Job 3' not in block
    assert '{' not in block and dataset['spatialCoverage'] == 'Kazakhstan' and '{' not in dataset['name']
    index, _ = summary(f'{lang}cities', ROWS)
    assert '/cities/almaty">' in index and '/cities/semey' not in index and '{' not in index
    moscow = summary(f'{lang}cities/moscow', [posting(50, 'moscow', 'RU')], 'RU')
    assert moscow and moscow[1]['spatialCoverage'] == 'Russia'
    assert summary(f'{lang}cities/moscow', ROWS) is None


def test_pages_with_almost_nothing_stay_out_of_the_search_results(client, postings, tmp_path, monkeypatch):
    many = [posting(100 + i, 'almaty') for i in range(THIN)]
    thin = thin_pages(many, 'KZ')
    assert {'cities/almaty', 'skills/sql'}.isdisjoint(thin) and {'cities/astana', 'skills/figma', 'professions/java-developer'} <= thin
    java = [posting(200 + i, 'almaty', title=f'Java Developer {i}', profession='Backend Developer', skills=['java']) for i in range(THIN)]
    assert 'professions/java-developer' not in thin_pages(java, 'KZ')  # listed among the languages from 25, but not empty
    assert thin_pages([], 'KZ') == frozenset() and not any(page.startswith('skills/') for page in thin_pages(many, 'RU'))

    monkeypatch.setattr(site, 'FRONTEND_BUILD_DIR', tmp_path)
    monkeypatch.setattr(site, '_figures', {})
    monkeypatch.setattr(vacancies.market_vacancies, 'load', lambda profession: many)
    monkeypatch.setattr(vacancies.market_vacancies, '_cache', {})
    for page in ('cities/almaty', 'ru/cities/astana'):
        (tmp_path / page).mkdir(parents=True)
        (tmp_path / page / 'index.html').write_text('<html><head></head><body><header></header></body></html>', encoding='utf8')
    (tmp_path / 'sitemap.xml').write_text('<urlset>' + ''.join(
        f'\n  <url><loc>https://careerflow.live{page}</loc><link/></url>' for page in ('/', '/cities', '/cities/almaty', '/ru/cities/astana', '/skills/sql')) + '\n</urlset>')
    assert 'x-robots-tag' not in client.get('/cities/almaty').headers
    assert client.get('/ru/cities/astana').headers['x-robots-tag'] == 'noindex, follow'
    sitemap = client.get('/sitemap.xml')
    assert sitemap.headers['content-type'].startswith('application/xml')
    assert re.findall(r'<loc>https://careerflow.live([^<]*)<', sitemap.text) == ['/', '/cities', '/cities/almaty', '/skills/sql']


def test_a_job_open_in_two_cities_is_counted_in_both(client, monkeypatch):
    earlier = NOW - timedelta(hours=1)
    rows = distinct_postings([posting(1, 'astana', title='DevOps', company='Kaspi', **PAY),
                              posting(2, 'almaty', title='DevOps', company='Kaspi', published_at=earlier), *(posting(10 + i, 'almaty') for i in range(3))])
    listed = {row['city']: row['open'] for row in cities_overview(rows, 'KZ')['items']}
    assert (listed['almaty'], listed['astana'], cities_overview(rows, 'KZ')['total']) == (4, 1, 4)
    assert city_overview(rows, 'almaty')['open'] == 4 and city_overview(rows, 'almaty')['with_salary'] == 0
    remote = [posting(1, None, None, title='DevOps', company='Kaspi', is_remote=True, eligible_countries=['KZ']), {**rows[0]['elsewhere'][0]}]
    assert city_overview(remote, 'almaty')['open'] == 1  # the newest posting of the job names no city
    counted = {row['value']: row['open_vacancies'] for row in compute_breakdown_daily(rows, NOW.date(), 'KZ', reconstructed=False)
               if row['dimension'] == 'city' and row['profession'] == ''}
    assert counted == {'almaty': 4, 'astana': 1}

    monkeypatch.setattr(vacancies.market_vacancies, 'load', lambda profession: rows)
    monkeypatch.setattr(vacancies.market_vacancies, '_cache', {})
    body = client.get('/market/vacancies').json()
    assert body['total'] == 4 and {row['city']: row['count'] for row in body['cities']} == {'almaty': 4, 'astana': 1}
    assert [row.get('other_cities') for row in body['items']].count(['almaty']) == 1
    assert body['no_city'] == 0  # though the cities add up to more than the total
    almaty = client.get('/market/vacancies', params={'city': 'almaty'}).json()
    assert almaty['total'] == 4 and almaty['items'][-1]['source_id'] == '2'  # the posting of this city, the oldest here
    assert client.get('/market/vacancies', params={'city': 'almaty', 'has_salary': True}).json()['total'] == 0


def test_a_job_is_new_in_the_city_it_came_to_and_known_in_the_other():
    long_ago = NOW - timedelta(days=20)
    job = {'title': 'DevOps', 'company': 'Kaspi'}
    moved = [posting(1, 'astana', **job), posting(2, 'almaty', **job, published_at=long_ago, first_seen_at=long_ago)]
    unnamed = [posting(3, None, title='Tester', company='Beeline'), posting(4, 'almaty', title='Tester', company='Beeline', published_at=long_ago)]
    counted = {row['value']: (row['open_vacancies'], row['new_vacancies'])
               for row in compute_breakdown_daily(distinct_postings(moved + unnamed), NOW.date(), 'KZ', reconstructed=False)
               if row['dimension'] == 'city' and row['profession'] == ''}
    assert counted == {'astana': (1, 1), 'almaty': (2, 1)}  # and nobody is `unspecified`


def test_the_history_by_city_gives_shares_of_jobs():
    rows = [row for number in range(4) for city in ('almaty', 'astana', 'shymkent')
            for row in [posting(f'{number}{city}', city, title=f'Job {number}', company='Kaspi')]]
    daily = [row for row in compute_breakdown_daily(distinct_postings(rows), NOW.date(), 'KZ', reconstructed=False) if row['profession'] == '']
    analytics = MarketAnalytics('KZ', today=lambda: NOW.date(), load_salary_daily=None, load_metrics_daily=None, load_company_weekly=None,
                                load_breakdown_daily=lambda dimension, profession, since: [row for row in daily if row['dimension'] == dimension])
    history = analytics.breakdown_history(dimension='city', days=7)
    assert history['totals'] == [4] and [(row['value'], row['latest_share']) for row in history['segments']] == [
        ('almaty', 1.0), ('astana', 1.0), ('shymkent', 1.0)]


def test_a_city_can_have_no_vacancies_once_every_city_is_counted():
    segments = [{'value': 'taldykorgan', 'series': [0, 2, 0]}, {'value': 'other', 'series': [5, 5, 5]}]
    history = {'segments': segments, 'dates': ['2026-12-24', '2026-12-25', '2026-12-26'], 'reconstructed': [False] * 3, 'notes': [], 'counted_since': None}
    found = city_days(history, 'taldykorgan')
    assert found is not None and [(row['day'], row['open']) for row in found['series']] == [('2026-12-25', 2), ('2026-12-26', 0)]


def test_a_job_whose_newest_copy_is_abroad_counts_for_the_country():
    job = {'title': 'DevOps', 'company': 'Kaspi'}
    rows = [posting(1, 'moscow', 'RU', **job, eligible_countries=['KZ']), posting(2, 'almaty', **job, published_at=NOW - timedelta(days=3))]
    page = city_overview(rows, 'almaty')
    assert (page['open'], page['total'], page['share']) == (1, 1, 1.0) and cities_overview(rows, 'KZ')['total'] == 1


def test_the_city_picker_counts_what_the_list_shows():
    chance = random.Random(7)
    rows = []
    for number in range(400):
        city, country = chance.choice([('almaty', 'KZ'), ('astana', 'KZ'), ('shymkent', 'KZ'), ('moscow', 'RU'), (None, 'KZ'), (None, None)])
        rows.append(posting(number, city, country, title=f'Job {number % 90}', company='Kaspi', eligible_countries=['KZ'],
                            source=chance.choice(['hh', 'freehire']), work_format=chance.choice(['office', 'hybrid', 'remote']),
                            seniority=chance.choice(['Entry-level', 'Senior', None]), skills=chance.choice([['sql'], ['python', 'git']]),
                            published_at=NOW - timedelta(hours=chance.randrange(300)), **chance.choice([PAY, {}])))
    market = MarketVacancies(lambda profession: distinct_postings(rows), 'KZ', now=lambda: NOW)
    for filters in ({}, {'place': 'country'}, {'place': 'remote'}, {'level': 'junior'}, {'source': 'hh'}, {'has_salary': True}, {'work_format': 'remote'},
                    {'skill': 'python'}, {'fresh_days': 3}, {'source': 'freehire', 'level': 'senior', 'has_salary': True}):
        asked = {'profession': None, 'place': None, 'level': None, 'offset': 0, 'limit': 5, **filters}
        shown = {city: market.get(**asked, city=city)['total'] for city in ('almaty', 'astana', 'shymkent', 'moscow')}
        for answer in (market.get(**asked), market.get(**asked, city='almaty'), market.match(['python'], **asked)):
            assert {row['city']: row['count'] for row in answer['cities']} == {city: count for city, count in shown.items() if count}, filters
