"""What the nightly run does when a source fails, answers in part, or the run is repeated on the same day."""
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
import sqlalchemy as sa

from application.market_history import SEGMENTS, MarketHistory, counted_tables, in_segment
from infrastructure import market_store, tables
from ingestion import run
from ingestion.analytics import compute_company_weekly, compute_profession_metrics_daily, record_analytics, week_monday
from ingestion.sources import hh
from ingestion.store import carry_over, read_in_full
from tests.test_market_analytics import _dt, _insert_vacancies, _posting

TODAY = date(2027, 1, 14)  # a Thursday
NOW = _dt(TODAY)


def _api(answer: dict) -> hh.Client:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=answer))
    return hh.Client(httpx.Client(transport=transport), 'token', 'contact', pause=0, sleep=lambda seconds: None)


@pytest.mark.parametrize('answer', [{'errors': [{'type': 'captcha_required'}]}, {'found': 0, 'items': [], 'pages': 0}, {'found': 5}])
def test_an_answer_of_hh_without_postings_is_its_failure(answer):
    with httpx.Client() as client:
        jobs, _, failures = run.collect(client, {'hh'}, _api(answer))
    assert jobs == [] and len(failures) == 1 and failures[0].startswith('hh:')


def test_a_source_without_a_single_posting_is_reported(monkeypatch):
    monkeypatch.setattr(run.remoteok, 'fetch', lambda client: iter(()))
    with httpx.Client() as client:
        assert run.collect(client, {'remoteok'})[2] == ['remoteok: no postings at all']


def _seen(engine) -> dict[str, tuple[datetime, bool]]:
    with engine.connect() as connection:
        return {row.source_id: (row.last_seen_at.replace(tzinfo=timezone.utc), row.skills_partial)
                for row in connection.execute(sa.select(tables.vacancies))}


def test_a_failed_source_keeps_its_postings_open_for_three_days(isolated_db):
    _insert_vacancies(isolated_db, [
        _posting('open', TODAY - timedelta(days=5), TODAY - timedelta(days=1)),
        _posting('closed', TODAY - timedelta(days=5), TODAY - timedelta(days=2)),
        _posting('other', TODAY - timedelta(days=5), TODAY - timedelta(days=1), source='hh')])
    for day in range(5):
        with isolated_db.begin() as connection:
            carried = carry_over(connection, 'freehire', NOW + timedelta(days=day))
        assert carried == (1 if day < 3 else 0)
    seen = _seen(isolated_db)
    assert seen['open'][0] == NOW + timedelta(days=2, microseconds=3)
    assert (seen['closed'][0], seen['other'][0]) == (_dt(TODAY - timedelta(days=2)), _dt(TODAY - timedelta(days=1)))


def test_postings_carried_over_a_change_of_rules_are_still_read_again(isolated_db):
    _insert_vacancies(isolated_db, [_posting('old', TODAY - timedelta(days=5), TODAY - timedelta(days=1), source='hh')])
    with isolated_db.begin() as connection:
        assert carry_over(connection, 'hh', NOW, reread_before=TODAY) == 1
    assert _seen(isolated_db)['old'][1] is True


def test_a_second_run_of_the_day_carries_nothing(isolated_db):
    _insert_vacancies(isolated_db, [_posting('morning', TODAY)])
    with isolated_db.begin() as connection:
        assert carry_over(connection, 'freehire', NOW + timedelta(hours=1)) == 0


def test_a_site_read_in_part_deletes_nothing(isolated_db):
    yesterday = TODAY - timedelta(days=1)
    _insert_vacancies(isolated_db, [
        *(_posting(f'kz{i}', yesterday, TODAY, source='hh', url=f'https://hh.kz/vacancy/{i}') for i in range(4)),
        *(_posting(f'ru{i}', yesterday, TODAY if i == 0 else yesterday, source='hh', url=f'https://hh.ru/vacancy/{i}') for i in range(4))])
    with isolated_db.connect() as connection:
        assert read_in_full(connection, 'hh', NOW, ['https://hh.kz/'])
        assert not read_in_full(connection, 'hh', NOW, ['https://hh.kz/', 'https://hh.ru/'])


def _metrics(rows: list[dict], *, hh_complete: bool) -> int:
    out = compute_profession_metrics_daily(rows, [], TODAY, 'KZ', False, is_today=True, hh_complete=hh_complete)
    return next((row['closed_vacancies'] for row in out if row['profession'] == ''), 0)


def test_hh_postings_count_as_closed_once_when_they_are_deleted():
    unseen = [_posting('a', TODAY - timedelta(days=9), TODAY - timedelta(days=3), source='hh')]
    assert (_metrics(unseen, hh_complete=False), _metrics(unseen, hh_complete=True)) == (0, 1)
    # The rules stopped taking such a title: the posting goes, but it has not closed.
    assert _metrics([{**unseen[0], 'title': 'Программист ЧПУ'}], hh_complete=True) == 0


def test_a_second_run_of_the_day_keeps_the_closures_and_the_week(isolated_db):
    monday = week_monday(TODAY)
    _insert_vacancies(isolated_db, [
        *(_posting(f'gone{i}', monday, TODAY - timedelta(days=1), source='hh', company='Acme') for i in range(3)),
        _posting('open', monday, TODAY, source='hh', company='Acme')])

    def closed_and_week() -> tuple[int, int]:
        with isolated_db.begin() as connection:
            record_analytics(connection, ('KZ',), NOW, hh_complete=True)
            connection.execute(sa.delete(tables.vacancies).where(tables.vacancies.c.source_id.startswith('gone')))
        return (market_store.list_profession_metrics_daily('KZ', '', TODAY)[0]['closed_vacancies'],
                market_store.list_company_weekly('KZ', monday)[0]['open_vacancies'])

    assert closed_and_week() == (3, 4)
    assert closed_and_week() == (3, 4)


def test_employers_whose_names_differ_after_200_characters_are_one_row():
    rows = [_posting(str(i), TODAY, company='Государственное учреждение ' + 'я' * 200 + str(i)) for i in range(2)]
    week = compute_company_weekly(rows, week_monday(TODAY), 'KZ', False)
    assert [(len(row['company']), row['open_vacancies']) for row in week] == [(200, 2)]


def test_the_first_day_of_a_source_does_not_move_when_its_oldest_postings_close(isolated_db):
    _insert_vacancies(isolated_db, [_posting('hh-old', TODAY - timedelta(days=20), TODAY, source='hh'),
                                    _posting('hh-new', TODAY - timedelta(days=2), TODAY, source='hh')])
    with isolated_db.begin() as connection:
        record_analytics(connection, ('KZ',), NOW, hh_complete=True)
        connection.execute(sa.delete(tables.vacancies).where(tables.vacancies.c.source_id == 'hh-old'))
    assert market_store.list_source_first_seen('KZ')['hh'].date() >= TODAY - timedelta(days=21)
    assert market_store.list_source_first_seen('KZ')['hh'].date() <= TODAY - timedelta(days=20)


def test_a_filtered_chart_counts_the_copy_the_list_shows():
    """The newest copy of a posting is remote, so the posting is not among those in the country, on the chart either."""
    copies = [_posting('office', TODAY, company='Acme', title='Data Scientist'),
              _posting('remote', TODAY, company='Acme', title='Data Scientist', location_country=None,
                       published_at=NOW + timedelta(hours=1), last_seen_at=NOW)]
    totals, _, snapshot = counted_tables(copies, 'KZ', TODAY, TODAY,
                                         lambda row: in_segment(row, 'KZ', 'country', None))
    assert totals == [] and snapshot['open'] == 0


def test_a_filtered_chart_takes_the_earlier_days_from_the_collector(isolated_db):
    """Closed hh postings are deleted, so days counted from the stored ones would show growth that never was."""
    days = [TODAY - timedelta(days=offset) for offset in (2, 1, 0)]
    open_then = {days[0]: 5, days[1]: 4, days[2]: 3}
    for day in days:  # each night one more posting has closed
        with isolated_db.begin() as connection:
            connection.execute(sa.delete(tables.vacancies))
            connection.execute(sa.insert(tables.vacancies), [
                _posting(str(i), days[0] - timedelta(days=1), day, source='hh', skills=['sql', 'python']) for i in range(open_then[day])])
            record_analytics(connection, ('KZ',), _dt(day), hh_complete=True)

    def history(load_segment=None) -> dict:
        return MarketHistory(
            lambda profession, since: ([], [], {}), lambda: TODAY, country='KZ', load_segment=load_segment,
            load_postings=lambda since: market_store.list_market_postings('KZ', _dt(since))).get('Data Scientist', 7, 'country', None)

    kept = history(lambda profession, name, since: market_store.list_segment_days('KZ', profession, name, since))
    assert [(point['day'], point['open'], point['reconstructed']) for point in kept['series'][-3:]] == [
        (days[0], 5, False), (days[1], 4, False), (days[2], 3, False)]
    assert kept['compared_from'] == days[0] and kept['professions'][0]['change'] == -2
    # Skills are not kept for filtered views: their change is not measured rather than made up.
    assert kept['skills_compared_from'] == TODAY and {row['change'] for row in kept['skills']} == {0.0}
    alone = history()  # nothing kept yet: the earlier days are flagged and nothing is compared with them
    assert [point['reconstructed'] for point in alone['series'][-3:]] == [True, True, False]
    assert alone['compared_from'] == TODAY and alone['professions'][0]['change'] == 0


def test_the_filters_are_warmed_up_from_one_reading_of_the_postings(isolated_db):
    _insert_vacancies(isolated_db, [_posting('first', TODAY - timedelta(days=5), TODAY, title='Junior Data Scientist')])
    reads = []

    def load(since):
        reads.append(since)
        return market_store.list_market_postings('KZ', _dt(since))

    def history():
        return MarketHistory(lambda profession, since: ([], [], {}), lambda: TODAY, country='KZ', load_postings=load)

    warm = history()
    warm.warm_up_filters()
    views = [(warm.get(None, 30, place, level), warm.skills_history(None, 30, limit=15, place=place, level=level))
             for place, level in SEGMENTS]
    assert len(reads) == 1
    cold = history()
    assert views == [(cold.get(None, 30, place, level), cold.skills_history(None, 30, limit=15, place=place, level=level))
                     for place, level in SEGMENTS]
    assert any(view['snapshot']['open'] for view, _ in views)


def test_a_language_is_named_in_its_filtered_view(isolated_db):
    _insert_vacancies(isolated_db, [_posting('java', TODAY, title='Java разработчик', profession='Backend Developer', skills=['java'])])
    view = MarketHistory(
        lambda profession, since: ([], [], {}), lambda: TODAY, country='KZ',
        load_postings=lambda since: market_store.list_market_postings('KZ', _dt(since))).get('Java Developer', 7, 'country', None)
    assert [(row['profession'], row['open']) for row in view['professions']] == [('Java Developer', 1)]


@pytest.mark.parametrize(('place', 'level'), SEGMENTS)
def test_a_filtered_view_reads_a_job_published_twice(isolated_db, place, level):
    """The merged row keeps when its first copy was listed, also in the compact rows the filtered views are counted from."""
    titles = {'junior': 'Junior', 'junior-1-3': 'Junior', 'middle': 'Middle', 'senior': 'Senior', 'lead': 'Lead'}
    job = {'company': 'Acme', 'seniority': None, 'title': f'{titles.get(level, "")} Data Scientist'.strip()}
    if place == 'remote':
        job |= {'location_country': None, 'worldwide': True}
    _insert_vacancies(isolated_db, [
        _posting('first', TODAY - timedelta(days=5), TODAY, published_at=_dt(TODAY - timedelta(days=5)), **job),
        _posting('again', TODAY - timedelta(days=1), TODAY, published_at=_dt(TODAY - timedelta(days=1)), **job)])
    history = MarketHistory(
        lambda profession, since: ([], [], {}), lambda: TODAY, country='KZ',
        load_postings=lambda since: market_store.list_market_postings('KZ', _dt(since)))
    view = history.get(None, 7, place, level)
    assert (view['snapshot']['open'], view['series'][-1]['open']) == (1, 1)
    assert history.skills_history(None, 7, place=place, level=level)['totals'][-1] == 1
