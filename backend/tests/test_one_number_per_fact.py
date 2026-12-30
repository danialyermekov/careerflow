"""Pages that state the same fact read it the same way: a city's vacancies, a profession's median, a country's total."""
from datetime import datetime, timezone

from application.city_pages import cities_overview, city_overview
from application.market_vacancies import MarketVacancies
from application.profession_pages import languages_overview, professions_overview
from application.salary_page import salaries_overview
from infrastructure import market_store, tables
from ingestion.analytics import compute_breakdown_daily
from ingestion.history import record_places
from tests.test_city_pages import NOW, PAY, posting


def test_a_city_has_one_number_on_its_page_its_chart_and_its_list():
    """hh names the city of a remote job's employer and no country: the job is in the list and on the chart, so in the header too."""
    remote = {'location_country': None, 'work_format': 'remote', 'is_remote': True}
    rows = [posting(1, 'almaty'), posting(2, 'almaty', **remote), posting(3, None, **remote), posting(4, 'moscow', **remote), posting(5, 'astana')]
    listed = MarketVacancies(lambda profession: rows, 'KZ').get(None, None, None, 0, 20, city='almaty')['total']
    chart = next(row['open_vacancies'] for row in compute_breakdown_daily(rows, NOW.date(), 'KZ', False)
                 if (row['profession'], row['dimension'], row['value']) == ('', 'city', 'almaty'))
    page, index = city_overview(rows, 'almaty'), cities_overview(rows, 'KZ')
    assert page['open'] == index['items'][0]['open'] == listed == chart == 2
    assert page['total'] == index['total'] == 3 and page['share'] == 0.6667  # neither the job of no city nor Moscow's


def test_the_median_of_a_city_is_the_same_on_both_pages():
    rows = [posting(i, 'almaty', location_country=None if i % 2 else 'KZ', **PAY) for i in range(5)]
    assert salaries_overview(rows, 'KZ')['cities'][0]['count'] == city_overview(rows, 'almaty')['groups'][0]['count'] == 5


def _paid(first, amount, currency, count, **extra):
    return [posting(first + i, None, salary_min=amount, salary_max=amount, salary_currency=currency, salary_period='month', **extra) for i in range(count)]


def test_a_profession_has_one_median_and_no_converted_one():
    rows = [*_paid(1, 6000, 'USD', 7, profession='Product Manager'), *_paid(20, 900_000, 'KZT', 5, profession='Product Manager'),
            *_paid(40, 2750, 'USD', 5, profession='Full-stack Developer')]
    found = {item['profession']: item for item in professions_overview(rows)}
    manager = found['Product Manager']
    assert (manager['salary']['currency'], manager['salary']['median'], manager['salary_kzt']) == ('KZT', 900_000, 900_000)
    assert [(row['profession'], row['salary']['median']) for row in salaries_overview(rows, 'KZ')['professions']] == [('Product Manager', 900_000)]
    # Stated only in dollars: no median on the salaries page, so none here, rather than dollars times a round rate.
    assert found['Full-stack Developer']['salary'] is None and found['Full-stack Developer']['salary_kzt'] is None


def test_russian_medians_are_in_roubles():
    rows = _paid(1, 200_000, 'RUB', 25, profession='Backend Developer', title='Java разработчик')
    rows = [{**row, 'title': f'Java разработчик {i}'} for i, row in enumerate(rows)]
    found = next(item for item in professions_overview(rows, country='RU') if item['profession'] == 'Backend Developer')
    # The page of Russia divides salary_kzt by the same rate.
    assert (found['salary']['currency'], found['salary']['median'], found['salary_kzt']) == ('RUB', 200_000, 1_000_000)
    assert languages_overview(rows, 'RU')[0]['salary']['currency'] == 'RUB'


def test_the_home_page_counts_a_country_as_its_market_does(isolated_db):
    """A job listed in both countries is one in each: counted once for the two, Kazakhstan's total was two less than on /market."""
    rows = [posting(1, 'almaty', company='Acme', title='Analyst', published_at=datetime(2026, 12, 20, tzinfo=timezone.utc)),
            posting(2, 'moscow', 'RU', company='Acme', title='Analyst'), posting(3, None, None, worldwide=True, is_remote=True)]
    with isolated_db.begin() as connection:
        connection.execute(tables.vacancies.insert(), rows)
        record_places(connection, NOW)
    point = market_store.list_open_by_place(NOW.date())[0]
    assert (point['kazakhstan'], point['russia'], point['remote']) == (1, 1, 1)
    for country, place in (('KZ', 'kazakhstan'), ('RU', 'russia')):
        assert market_store.list_market(country, None, NOW.date())[2]['country'] == point[place]
