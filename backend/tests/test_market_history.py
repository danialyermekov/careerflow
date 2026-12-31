"""The market page: history built from vacancy_days and the /market endpoint."""
from datetime import date, datetime, timedelta, timezone

from conftest import store_daily
import pytest
import sqlalchemy as sa

from api.routes import vacancies as vacancy_routes
from application.market_history import MarketHistory, build
from infrastructure import database, market_store, tables

D1, D2, D3 = date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 16)


def total(day, profession, open_, new=0, reconstructed=False):
    return {'day': day, 'profession': profession, 'open_vacancies': open_, 'new_vacancies': new, 'reconstructed': reconstructed}


def skill(day, name, open_):
    return {'day': day, 'skill': name, 'open_vacancies': open_}


def test_build_sums_professions_per_day_and_compares_from_the_first_counted_day():
    totals = [total(D1, 'Data Analyst', 90, reconstructed=True), total(D1, 'Data Engineer', 10, reconstructed=True),
              total(D2, 'Data Analyst', 100, 4), total(D2, 'Data Engineer', 20, 3), total(D3, 'Data Analyst', 105, 6),
              total(D3, 'Data Engineer', 15, 1), total(D1, 'QA Engineer', 5, reconstructed=True)]
    skills = [skill(D1, 'sql', 999), skill(D2, 'sql', 60), skill(D3, 'sql', 48), skill(D2, 'tableau', 20),
              skill(D3, 'tableau', 30), skill(D3, 'rust', 1)]
    result = build(totals, skills, {'open': 120}, 30)
    assert [(p['day'], p['open'], p['new'], p['reconstructed']) for p in result['series']] == [
        (D1, 105, 0, True), (D2, 120, 7, False), (D3, 120, 7, False)]
    # The reconstructed first day is an estimate: changes start from the first counted day.
    assert (result['updated'], result['counted_since'], result['compared_from']) == (D3, D2, D2)
    assert result['professions'] == [
        {'profession': 'Data Analyst', 'open': 105, 'change': 5, 'series': [90, 100, 105]},
        {'profession': 'Data Engineer', 'open': 15, 'change': -5, 'series': [10, 20, 15]}]  # QA closed: left out
    assert result['skills'] == [
        {'skill': 'sql', 'open': 48, 'share': 0.4, 'change': round(0.4 - 60 / 120, 4)},
        {'skill': 'tableau', 'open': 30, 'share': 0.25, 'change': round(0.25 - 20 / 120, 4)}]  # rust under 2%
    assert result['snapshot'] == {'open': 120}


def test_a_source_joining_inside_the_window_moves_the_comparison_to_its_first_day():
    """hh.kz joined on 16 December 2026: its postings are not market growth."""
    totals = [total(D1, 'Project Manager', 40), total(D2, 'Project Manager', 130), total(D3, 'Project Manager', 128)]
    skills = [skill(D1, 'jira', 20), skill(D2, 'jira', 52), skill(D3, 'jira', 64)]
    result = build(totals, skills, {}, 30, {'freehire': D1 - timedelta(days=40), 'hh': D2})
    assert result['compared_from'] == D2
    assert [(row['profession'], row['change']) for row in result['professions']] == [('Project Manager', -2)]
    assert result['skills'][0]['change'] == round(64 / 128 - 52 / 130, 4)
    # Joined on the last day: nothing is comparable yet.
    assert build(totals, skills, {}, 30, {'hh': D3})['professions'][0]['change'] == 0
    assert build(totals, skills, {}, 30, {'hh': D3})['compared_from'] == D3


def test_charts_mark_days_when_a_source_joined_or_the_rules_changed(monkeypatch):
    from application.market_history import chart_notes, comparable_day
    latest = date(2026, 12, 25)
    changes = (date(2026, 12, 19), latest)
    monkeypatch.setattr('application.market_history.RULES_CHANGES', changes)
    days = [latest - timedelta(days=offset) for offset in range(5, -1, -1)]
    notes = chart_notes(days, {'freehire': days[0] - timedelta(days=40), 'hh': days[2]})
    assert notes == [{'day': days[2], 'kind': 'source', 'source': 'hh'},
                     {'day': latest, 'kind': 'rules', 'source': None}]
    # An earlier change of the rules stays marked after a new one, and is not measured across either.
    earlier = changes[0]
    before = [earlier + timedelta(days=offset) for offset in range(-2, 3)]
    assert chart_notes(before, {}) == [{'day': earlier, 'kind': 'rules', 'source': None}]
    assert comparable_day([{'day': day, 'reconstructed': False} for day in before], {}) == earlier
    # A change on the first shown day is not a jump inside the chart.
    assert chart_notes(days[2:], {'hh': days[2]}) == [{'day': latest, 'kind': 'rules', 'source': None}]
    assert chart_notes([], {'hh': days[2]}) == []


def test_build_without_history():
    assert build([], [], {'open': 0}, 7) == {'days': 7, 'updated': None, 'counted_since': None, 'compared_from': None, 'skills_compared_from': None,
                                             'series': [], 'professions': [], 'skills': [], 'snapshot': {'open': 0},
                                             'notes': []}


def test_history_is_cached_per_profession_and_window():
    calls = []
    def load(profession, since):
        calls.append((profession, since))
        return [total(D3, 'Data Analyst', 5)], [], {}
    clock = [0.0]
    history = MarketHistory(load, lambda: D3, lambda: clock[0])
    history.get(None, 30)
    history.get(None, 30)
    history.get('Data Analyst', 7)
    assert calls == [(None, D3 - timedelta(days=29)), ('Data Analyst', D3 - timedelta(days=6))]
    clock[0] = 10_000
    history.get(None, 30)
    assert len(calls) == 3


@pytest.fixture
def fresh_history(monkeypatch):
    history = MarketHistory(lambda profession, since: market_store.list_market('KZ', profession, since),
                            lambda: database.now().date())
    monkeypatch.setattr(vacancy_routes, 'market_history', history)
    # These tests count yesterday and today; the day the counting rules changed must not fall between them.
    monkeypatch.setattr('application.market_history.RULES_CHANGES', (date(2026, 1, 1),))


def add_daily(engine, day, profession, skill_name, open_, new=0, country='KZ'):
    with engine.begin() as connection:
        store_daily(connection, [{
            'day': day, 'country': country, 'profession': profession, 'skill': skill_name,
            'open_vacancies': open_, 'new_vacancies': new, 'reconstructed': False}])


def add_vacancy(engine, source_id, last_seen, **extra):
    row = {'source': 'freehire', 'source_id': source_id, 'title': 'Data Analyst', 'company': f'Acme {source_id}',
           'url': f'https://example.com/{source_id}', 'profession': 'Data Analyst', 'skills': ['sql'],
           'is_remote': True, 'worldwide': True, 'eligible_countries': [], 'first_seen_at': last_seen,
           'last_seen_at': last_seen, **extra}
    with engine.begin() as connection:
        connection.execute(sa.insert(tables.vacancies), row)


def test_market_endpoint(client, isolated_db, fresh_history):
    today = database.now().date()
    yesterday = today - timedelta(days=1)
    for day, open_ in ((yesterday, 10), (today, 12)):
        add_daily(isolated_db, day, 'Data Analyst', '', open_, new=2)
        add_daily(isolated_db, day, 'Data Analyst', 'sql', open_ // 2)
    add_daily(isolated_db, today, 'Data Engineer', '', 4)
    add_daily(isolated_db, today, 'Data Engineer', '', 99, country='US')
    noon = datetime.combine(today, datetime.min.time(), timezone.utc) + timedelta(hours=12)
    add_vacancy(isolated_db, 'kz', noon, location_country='KZ', worldwide=False, eligible_countries=['KZ'])
    add_vacancy(isolated_db, 'remote', noon, source='himalayas')
    add_vacancy(isolated_db, 'closed', noon - timedelta(days=3))
    add_vacancy(isolated_db, 'us-only', noon, worldwide=False, eligible_countries=['US'])

    body = client.get('/market/history').json()
    assert (body['country'], body['days'], body['updated']) == ('KZ', 30, today.isoformat())
    assert [(point['open'], point['new']) for point in body['series']] == [(10, 2), (16, 2)]
    assert [(row['profession'], row['open'], row['change']) for row in body['professions']] == [
        ('Data Analyst', 12, 2), ('Data Engineer', 4, 4)]
    assert body['snapshot'] == {'open': 2, 'country': 1, 'remote': 1, 'sources': {'freehire': 1, 'himalayas': 1}}

    one = client.get("/market/history", params={"profession": "Data Analyst", "days": 7})
    assert one.status_code == 200, one.text
    one = one.json()
    assert [point['open'] for point in one['series']] == [10, 12]
    assert one['skills'] == [{'skill': 'sql', 'open': 6, 'share': 0.5, 'change': 0.0}]


def test_market_endpoint_validates_and_reports_outage(client, monkeypatch):
    assert client.get('/market/history', params={'days': 90}).status_code == 422
    def fail(*args):
        raise sa.exc.OperationalError('select', {}, Exception('down'))
    monkeypatch.setattr(vacancy_routes, 'market_history', MarketHistory(fail, lambda: D3))
    assert client.get('/market/history').status_code == 503


def test_market_filters_by_place_and_junior_level(client, isolated_db, monkeypatch):
    history = MarketHistory(
        lambda profession, since: market_store.list_market('KZ', profession, since),
        lambda: database.now().date(),
        load_postings=lambda since: market_store.list_market_postings(
            'KZ', datetime.combine(since, datetime.min.time(), timezone.utc)),
        country='KZ')
    monkeypatch.setattr(vacancy_routes, 'market_history', history)
    today = database.now().date()
    noon = datetime.combine(today, datetime.min.time(), timezone.utc) + timedelta(hours=12)
    yesterday_noon = noon - timedelta(days=1)
    add_vacancy(isolated_db, 'kz-junior', noon, location_country='KZ', worldwide=False, eligible_countries=['KZ'],
                seniority='Entry-level', skills=['sql', 'python'], first_seen_at=yesterday_noon, published_at=yesterday_noon)
    add_vacancy(isolated_db, 'kz-senior', noon, location_country='KZ', worldwide=False, eligible_countries=['KZ'],
                seniority='Senior', title='Senior Data Analyst', published_at=noon)
    add_vacancy(isolated_db, 'remote-junior-title', noon, source='himalayas', title='Junior Data Analyst',
                published_at=noon)
    add_vacancy(isolated_db, 'remote-unlabelled', noon, published_at=noon)
    add_vacancy(isolated_db, 'remote-stale-junior', noon, title='Data Analyst Intern',
                published_at=noon - timedelta(days=120))

    local = client.get('/market/history', params={'place': 'country'}).json()
    assert (local['place'], local['level']) == ('country', None)
    assert local['snapshot'] == {'open': 2, 'country': 2, 'remote': 0, 'sources': {'freehire': 2}}
    assert [(point['open'], point['new']) for point in local['series']] == [(1, 1), (2, 1)]

    junior = client.get('/market/history', params={'level': 'junior'}).json()
    assert junior['snapshot'] == {'open': 2, 'country': 1, 'remote': 1, 'sources': {'freehire': 1, 'himalayas': 1}}
    assert [(row['profession'], row['open']) for row in junior['professions']] == [('Data Analyst', 2)]
    assert {row['skill']: row['open'] for row in junior['skills']} == {'sql': 2, 'python': 1}

    both = client.get('/market/history', params={'place': 'remote', 'level': 'junior', 'profession': 'Data Analyst'})
    assert both.json()['snapshot']['open'] == 1
    early = client.get('/market/history', params={'level': 'junior-1-3'})
    assert early.status_code == 200
    assert early.json()['level'] == 'junior-1-3'
    assert client.get('/market/history', params={'place': 'moon'}).status_code == 422


def test_counted_tables_match_the_daily_history_rule():
    from application.market_history import counted_tables
    from ingestion import history as daily

    day = date(2026, 12, 16)
    seen = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)
    rows = [{'source': 'freehire', 'profession': 'QA Engineer', 'skills': ['python'], 'company': name, 'title': 'QA',
             'seniority': None, 'location_country': 'KZ', 'published_at': seen,
             'first_seen_at': seen - timedelta(days=offset), 'last_seen_at': seen}
            for offset, name in ((0, 'A'), (1, 'B'))]
    totals, skills, snapshot = counted_tables(rows, 'KZ', day - timedelta(days=1), day)
    expected = daily.daily_counts(rows, day)
    assert [(row['open_vacancies'], row['new_vacancies']) for row in totals if row['day'] == day] == [
        expected[('QA Engineer', daily.TOTAL)]]
    assert [row['open_vacancies'] for row in skills if row['day'] == day] == [expected[('QA Engineer', 'python')][0]]
    assert snapshot['open'] == 2


def test_skills_history_supports_place_level_and_chart_notes(client, monkeypatch):
    from api.routes import vacancies

    d2 = date(2026, 12, 16)
    seen1 = datetime(2026, 12, 15, 12, tzinfo=timezone.utc)
    seen2 = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)
    postings = [
        {'source': 'freehire', 'profession': 'Data Analyst', 'skills': ['sql', 'python'], 'company': 'A', 'title': 'Junior DA',
         'seniority': 'Entry-level', 'location_country': 'KZ', 'published_at': seen1, 'first_seen_at': seen1, 'last_seen_at': seen2},
        {'source': 'hh', 'profession': 'Data Analyst', 'skills': ['sql'], 'company': 'B', 'title': 'Senior DA',
         'seniority': 'Senior', 'location_country': None, 'published_at': seen2, 'first_seen_at': seen2, 'last_seen_at': seen2},
    ]
    monkeypatch.setattr(vacancies.market_history, '_today', lambda: d2)
    monkeypatch.setattr(vacancies.market_history, '_load_postings', lambda since: postings)
    monkeypatch.setattr(vacancies.market_history, '_load_sources', lambda: {'hh': d2})
    monkeypatch.setattr(vacancies.market_history, '_cache', {})

    resp = client.get('/market/skills/history', params={'profession': 'Data Analyst', 'place': 'country', 'level': 'junior', 'days': 7})
    assert resp.status_code == 200
    body = resp.json()
    assert body['place'] == 'country' and body['level'] == 'junior'
    assert body['dates'] == ['2026-12-15', '2026-12-16']
    assert {row['skill'] for row in body['skills']} == {'sql', 'python'}
    assert any(note['kind'] == 'source' and note['source'] == 'hh' for note in body['notes'])
    assert client.get('/market/skills/history', params={'place': 'invalid'}).status_code == 422


def test_history_returns_503_retry_after_when_build_lock_is_busy(client, monkeypatch):
    from application import market_history as mh
    from api.routes import vacancies

    monkeypatch.setattr(mh, 'BUILD_WAIT_SECONDS', 0.05)
    monkeypatch.setattr(vacancies.market_history, '_cache', {})
    mh.BUILDING.acquire()
    try:
        res = client.get('/market/history', params={'profession': 'Data Analyst', 'days': 7})
        assert res.status_code == 503
        assert res.headers.get('retry-after') == mh.BUSY_RETRY_AFTER
        skills_res = client.get('/market/skills/history', params={'profession': 'Data Analyst', 'days': 7})
        assert skills_res.status_code == 503
        assert skills_res.headers.get('retry-after') == mh.BUSY_RETRY_AFTER
    finally:
        mh.BUILDING.release()


def test_filtered_history_reuses_one_postings_snapshot_across_filters_and_days(monkeypatch):
    from application import market_history as mh

    mh._POSTINGS_CACHE = None
    loads = []
    seen = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)
    rows = [
        {'source': 'freehire', 'profession': 'Data Analyst', 'skills': ['sql'], 'company': 'A', 'title': 'Junior DA',
         'seniority': 'Entry-level', 'location_country': 'KZ', 'published_at': seen, 'first_seen_at': seen, 'last_seen_at': seen},
    ]

    def load_postings(since):
        loads.append(since)
        return rows

    history = MarketHistory(
        lambda profession, since: ([], [], {'open': 0}),
        lambda: date(2026, 12, 16),
        clock=lambda: 100.0,
        load_postings=load_postings,
        country='KZ',
        version=lambda: 1,
    )
    history.get('Data Analyst', 12, place='country', level=None)
    history.get('Data Analyst', 15, place=None, level='junior')
    history.get(None, 21, place='remote', level='middle')
    assert len(loads) == 1
    assert loads[0] == date(2026, 12, 16) - timedelta(days=29)
    mh._POSTINGS_CACHE = None


def test_a_visitor_waits_for_a_view_being_built_and_gets_an_answer(client, monkeypatch):
    from threading import Timer
    from application import market_history as mh
    from api.routes import vacancies

    monkeypatch.setattr(vacancies.market_history, '_cache', {})
    mh.BUILDING.acquire()
    Timer(0.3, mh.BUILDING.release).start()
    assert client.get('/market/history', params={'profession': 'Data Analyst', 'days': 7}).status_code == 200


def test_only_a_few_requests_wait_for_a_build(monkeypatch):
    """Each waiting request holds a server thread: the ones beyond the limit are refused at once."""
    import time
    from threading import BoundedSemaphore
    import pytest
    from application import market_history as mh
    from core.errors import ServiceError

    waiters = BoundedSemaphore(1)
    monkeypatch.setattr(mh, 'BUILD_WAITERS', waiters)
    with mh.BUILDING, waiters:
        started = time.monotonic()
        with pytest.raises(ServiceError) as refused:
            mh._acquire_build_lock()
        assert refused.value.status_code == 503 and time.monotonic() - started < 1


def test_the_kept_postings_are_freed_when_they_expire(monkeypatch):
    import time
    from application import market_history as mh

    monkeypatch.setattr(mh, 'POSTINGS_SECONDS', 0.05)
    mh._keep_postings(('KZ', date(2026, 12, 16), 1, lambda since: [], date(2026, 12, 1), 0.0, []))
    assert mh._POSTINGS_CACHE is not None
    deadline = time.monotonic() + 5
    while mh._POSTINGS_CACHE is not None and time.monotonic() < deadline:
        time.sleep(0.02)
    assert mh._POSTINGS_CACHE is None
