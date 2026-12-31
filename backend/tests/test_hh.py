import json
from collections import Counter
from datetime import datetime, timezone

import httpx

from application.telegram_bot import digest_text
from application.market_history import build
from domain.postings import shareable
from ingestion import run
from ingestion.sources import freehire, hh
from ingestion.store import purge_unseen

TOKEN = 'app-token'


def item(vacancy_id, name='Python-разработчик', **extra):
    return {'id': vacancy_id, 'name': name, 'alternate_url': f'https://hh.kz/vacancy/{vacancy_id}', 'archived': False,
            'employer': {'name': 'Kaspi.kz'}, 'experience': {'id': 'noExperience'}, 'work_format': [{'id': 'ON_SITE'}],
            'published_at': '2026-12-16T10:00:00+0500', 'salary_range': None, **extra}


def api_for(handler, calls):
    def recorded(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return handler(request)
    return hh.Client(httpx.Client(transport=httpx.MockTransport(recorded)), TOKEN, 'dev@example.org', sleep=lambda _: None)


def test_search_sends_the_token_and_contact_and_splits_a_deep_role_by_experience(monkeypatch):
    monkeypatch.setattr(hh, 'ROLES', ('96', '124'))
    calls = []

    def handler(request):
        params = request.url.params
        if params['professional_role'] == '96' and 'experience' not in params:
            return httpx.Response(200, json={'found': 2500, 'pages': 20, 'items': [item('1')]})
        if params['professional_role'] == '96':
            level = params['experience']
            return httpx.Response(200, json={'found': 1, 'pages': 1, 'items': [item('1'), item(f'96-{level}')]})
        return httpx.Response(200, json={'found': 2, 'pages': 1, 'items': [item('1'), item('2', 'Тестировщик')]})

    found = [vacancy['id'] for vacancy in hh.search(api_for(handler, calls))]
    assert found == ['1', '96-noExperience', '96-between1And3', '96-between3And6', '96-moreThan6', '2']
    first = calls[0]
    assert first.headers['Authorization'] == f'Bearer {TOKEN}'
    assert first.headers['HH-User-Agent'] == 'CareerFlow/1.0 (dev@example.org)'
    assert first.url.params['area'] == '40' and first.url.params['host'] == 'hh.kz'


def test_fetch_reads_only_new_it_postings_in_full(monkeypatch):
    monkeypatch.setattr(hh, 'ROLES', ('96',))
    calls = []

    def handler(request):
        if request.url.path == '/vacancies':
            return httpx.Response(200, json={'found': 4, 'pages': 1, 'items': [
                item('1'), item('2'), item('3', 'Бухгалтер'), item('4', archived=True), item('5')]})
        if request.url.path == '/vacancies/5':
            return httpx.Response(404, json={})
        return httpx.Response(200, json={**item('2'), 'description': '<p>Требования: Python, Django</p>',
                                         'key_skills': [{'name': 'PostgreSQL'}]})

    stored = {'1': (('python', 'sql'), ())}
    unmatched = Counter()
    fetched = list(hh.fetch(api_for(handler, calls), stored, unmatched))
    assert [vacancy['id'] for vacancy in fetched] == ['1', '2']
    assert unmatched == Counter({('?', 'бухгалтер'): 1})
    assert fetched[0]['_skills'] == (('python', 'sql'), ())
    assert [request.url.path for request in calls] == ['/vacancies', '/vacancies/2', '/vacancies/5']
    parsed = hh.parse(fetched[1])
    assert parsed is not None and {'python', 'django', 'postgresql'} <= set(parsed.skills)


def reread(handler, stored, ids, **options):
    deferred = Counter()
    found = {vacancy['id']: hh.parse(vacancy)
             for vacancy in hh.fetch(api_for(handler, []), stored, reread=ids, deferred=deferred, **options)}
    return found, deferred


def test_postings_stored_under_older_rules_are_read_in_full_once_more(monkeypatch):
    monkeypatch.setattr(hh, 'ROLES', ('96',))
    old = {'1': (('python',), (), ('KZ',)), '2': (('python',), (), ('KZ',))}

    def handler(request):
        if request.url.path == '/vacancies':
            return httpx.Response(200, json={'found': 2, 'pages': 1, 'items': [item('1'), item('2')]})
        return httpx.Response(200, json={**item(request.url.path.rsplit('/', 1)[1]), 'description': 'Python, REST, межсетевые экраны'})

    # Beside the limit on new postings, which is spent here.
    found, deferred = reread(handler, old, {'1'}, new_limit=0, partial=True)
    assert set(found['1'].skills) == {'python', 'rest api', 'firewalls'} and not found['1'].skills_partial
    assert found['2'].skills == ('python',) and not found['2'].skills_partial and not deferred


def test_a_posting_that_cannot_be_read_again_keeps_its_skills_and_waits_for_a_later_run(monkeypatch):
    monkeypatch.setattr(hh, 'ROLES', ('96',))
    ids = [str(number) for number in range(1, 9)]
    old = {number: (('python', 'sql'), ('kafka',), ('KZ',)) for number in ids}
    opened = []

    def handler(request):
        if request.url.path == '/vacancies':
            return httpx.Response(200, json={'found': 8, 'pages': 1, 'items': [item(number) for number in ids]})
        opened.append(request.url.path)
        return httpx.Response(403, json={})

    found, deferred = reread(handler, old, set(ids), partial=True)
    assert all((job.skills, job.nice_skills, job.skills_partial) == (('python', 'sql'), ('kafka',), True) for job in found.values())
    assert deferred == {'KZ': 8} and len(opened) == hh.MAX_REFUSED
    # Out of time: nothing is opened, nothing is lost.
    opened.clear()
    ticks = iter(range(0, 10 ** 9, hh.REREAD_SECONDS + 1))
    found, deferred = reread(handler, old, set(ids), partial=True, clock=lambda: next(ticks))
    assert len(found) == 8 and deferred == {'KZ': 8} and opened == []


def test_parse_maps_place_salary_level_and_link():
    remote = hh.parse({**item('7', 'Аналитик данных'), 'work_format': [{'id': 'REMOTE'}], 'experience': {'id': 'moreThan6'},
                       'salary_range': {'from': 600000, 'to': 900000, 'currency': 'KZT', 'gross': False, 'mode': {'id': 'MONTH'}},
                       '_skills': (('sql',), ())})
    assert remote is not None
    assert (remote.source, remote.source_id, remote.url) == ('hh', '7', 'https://hh.kz/vacancy/7')
    assert (remote.profession, remote.company, remote.is_remote, remote.location_country) == ('Data Analyst', 'Kaspi.kz', True, None)
    assert remote.eligible_countries == ('KZ',) and (remote.seniority, remote.experience) == ('Senior', '6+')
    assert (remote.salary_min, remote.salary_max, remote.salary_currency, remote.salary_period) == (600000, 900000, 'KZT', 'month')
    assert remote.published_at == datetime(2026, 12, 16, 5, tzinfo=timezone.utc)
    office = hh.parse({**item('8'), 'area': {'name': 'Астана'}, 'salary': {'from': 1000, 'currency': 'RUR'}, '_skills': ((), ())})
    assert office is not None and office.location_country == 'KZ' and office.seniority == 'Entry-level'
    assert (office.location_city, office.work_format) == ('astana', 'office')
    assert (office.salary_currency, office.salary_period) == ('RUB', 'month')
    hybrid = hh.parse({**item('8b'), 'area': {'name': 'Алматы'}, 'work_format': [{'id': 'HYBRID'}], '_skills': ((), ())})
    assert hybrid is not None and (hybrid.location_country, hybrid.location_city, hybrid.work_format, hybrid.is_remote) == (
        'KZ', 'almaty', 'hybrid', False)
    hourly = hh.parse({**item('9'), 'salary_range': {'from': 5000, 'currency': 'KZT', 'mode': {'id': 'HOUR'}}, '_skills': ((), ())})
    assert hourly is not None and hourly.salary_period == 'hour'
    middle = hh.parse({**item('12'), 'experience': {'id': 'between1And3'}, '_skills': ((), ())})
    assert middle is not None and (middle.seniority, middle.experience) == (None, '1-3')
    assert hh.parse({**item('10', 'Бухгалтер'), '_skills': ((), ())}) is None
    assert hh.parse({**item('11'), 'archived': True, '_skills': ((), ())}) is None


FREEHIRE_HH = {'public_slug': 'python-kaspi-1', 'source': 'hh', 'title': 'Python Developer', 'description': '<p>Python, SQL</p>',
               'countries': ['kz'], '_searched_country': 'KZ'}


def test_freehire_copies_of_hh_are_skipped_only_when_hh_is_read(monkeypatch):
    monkeypatch.setattr(freehire, 'fetch', lambda client, country, skip_sources=(): iter([FREEHIRE_HH]))
    monkeypatch.setattr(hh, 'fetch', lambda api, stored, unmatched, *rest: iter([]))
    without_hh, _, _ = run.collect(None, {'freehire', 'hh'}, None)  # no token: hh is not read
    assert [job.source for job in without_hh] == ['freehire']
    api = hh.Client(httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200))), TOKEN, 'x')
    with_hh, _, _ = run.collect(None, {'freehire', 'hh'}, api)
    assert with_hh == []


def test_a_failed_hh_read_keeps_the_stored_postings(monkeypatch):
    def broken(api, stored, unmatched, *rest):
        raise httpx.ConnectError('down')
        yield
    monkeypatch.setattr(hh, 'fetch', broken)
    monkeypatch.setattr(hh, 'ROLES', ())
    api = hh.Client(httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200))), TOKEN, 'x')
    _, _, failures = run.collect(None, {'hh'}, api)
    assert failures and failures[0].startswith('hh:')


def test_unseen_postings_of_one_source_are_deleted():
    from sqlalchemy.dialects import postgresql

    class Recording:
        def execute(self, statement):
            self.sql = str(statement.compile(dialect=postgresql.dialect(), compile_kwargs={'literal_binds': True}))
            return type('Result', (), {'rowcount': 3})()

    connection = Recording()
    assert purge_unseen(connection, 'hh', datetime(2026, 12, 17, 3, tzinfo=timezone.utc)) == 3  # type: ignore[arg-type]
    assert "source = 'hh'" in connection.sql and 'last_seen_at <' in connection.sql


def test_hh_postings_are_counted_but_never_sent_to_telegram_or_the_assistant():
    assert not shareable({'source': 'hh'}) and shareable({'source': 'freehire'})
    market = build([], [], {'open': 2, 'country': 2, 'remote': 0, 'sources': {}}, 7)
    postings = [{'source': 'hh', 'title': 'HH only', 'url': 'https://hh.kz/vacancy/1'},
                {'source': 'freehire', 'title': 'Shared', 'url': 'https://freehire.me/jobs/a'}]
    text = digest_text('Data Analyst', 'en', {**market, 'junior_postings': postings}, postings, 'https://careerflow.live')
    assert 'HH only' not in text and 'hh.kz' not in text and 'Shared' in text
    assert 'New this week and still open: 2' in text

    from application import assistant_tools
    rows = [{'source': 'hh', 'title': 'HH match', 'url': 'https://hh.kz/vacancy/2', 'skills': ['python', 'sql'], 'profession': 'Data Analyst'},
            {'source': 'freehire', 'title': 'Free match', 'url': 'https://freehire.me/jobs/b', 'skills': ['python', 'sql'], 'profession': 'Data Analyst'}]
    result = {'final_scores': {'Data Analyst': 1.0}, '_formData': {'skills': ['Python', 'SQL']}}
    tools = assistant_tools.AssistantTools(result, None, None, 'en', list_vacancies=lambda profession: rows)
    found = json.dumps(tools.find_vacancies('Data Analyst'), ensure_ascii=False)
    assert 'Free match' in found and 'HH match' not in found and '"open_vacancies": 2' in found


def test_no_experience_counts_as_junior_and_one_to_three_years_does_not():
    from domain.postings import is_junior
    assert is_junior({'title': 'Аналитик данных', 'seniority': None, 'experience': 'none'})
    assert not is_junior({'title': 'Аналитик данных', 'seniority': None, 'experience': '1-3'})
    assert is_junior({'title': 'Junior аналитик', 'seniority': None, 'experience': '1-3'})  # the title still says so


def test_parse_preserves_salary_gross_flag():
    gross = hh.parse({**item('g1', 'Аналитик данных'),
                      'salary_range': {'from': 1000000, 'to': 1000000, 'currency': 'KZT', 'gross': True, 'mode': {'id': 'MONTH'}},
                      '_skills': (('sql',), ())})
    net = hh.parse({**item('g2', 'Аналитик данных'),
                    'salary_range': {'from': 1000000, 'to': 1000000, 'currency': 'KZT', 'gross': False, 'mode': {'id': 'MONTH'}},
                    '_skills': (('sql',), ())})
    unknown = hh.parse({**item('g3', 'Аналитик данных'),
                        'salary_range': {'from': 1000000, 'to': 1000000, 'currency': 'KZT', 'mode': {'id': 'MONTH'}},
                        '_skills': (('sql',), ())})
    assert gross is not None and gross.salary_gross is True
    assert net is not None and net.salary_gross is False
    assert unknown is not None and unknown.salary_gross is None


def test_partial_hh_read_in_main_deletes_no_existing_postings(isolated_db, monkeypatch):
    import sqlalchemy as sa
    from infrastructure import database, tables
    from ingestion.record import Vacancy

    now = database.now()
    existing = {
        'source': 'hh', 'source_id': '100', 'title': 'Data Analyst', 'company': 'Kaspi',
        'url': 'https://hh.kz/vacancy/100', 'profession': 'Data Analyst', 'skills': ['sql'], 'nice_skills': [],
        'is_remote': False, 'worldwide': False, 'location_country': 'KZ', 'eligible_countries': ['KZ'],
        'first_seen_at': now, 'last_seen_at': now,
    }
    with isolated_db.begin() as conn:
        conn.execute(sa.insert(tables.vacancies), [existing])

    fresh_job = Vacancy(
        source='hh', source_id='101', title='Data Analyst', company='Halyk',
        url='https://hh.kz/vacancy/101', profession='Data Analyst', skills=('sql',),
        is_remote=False, worldwide=False, location_country='KZ', eligible_countries=('KZ',),
    )
    monkeypatch.setattr(run, 'hh_client', lambda client: object())
    monkeypatch.setattr(run, 'partial_column', lambda _conn: True)
    monkeypatch.setattr(run, 'gross_column', lambda _conn: True)
    monkeypatch.setattr(run, 'stored_skills', lambda _conn, _src: {})
    monkeypatch.setattr(run, 'stored_before', lambda _conn, _src, _day: set())
    monkeypatch.setattr(run, 'upsert', lambda _conn, jobs, seen_at, **_kw: len(jobs))
    monkeypatch.setattr(run, 'read_in_full', lambda _conn, _src, _now, _sites: True)
    monkeypatch.setattr(run, 'carry_over', lambda _conn, _src, _now, _reread=None: 0)
    monkeypatch.setattr(run, 'collect', lambda *args, **kwargs: ([fresh_job], {'hh': Counter(fetched=1)}, ['hh: ReadTimeout: mid-read']))
    monkeypatch.setattr('ingestion.history.record', lambda *args, **kwargs: 0)
    monkeypatch.setattr('ingestion.history.record_places', lambda *args, **kwargs: 0)
    monkeypatch.setattr('ingestion.analytics.record_analytics', lambda *args, **kwargs: {'salary': 0, 'breakdown': 0, 'metrics': 0, 'companies': 0})
    monkeypatch.setattr('ingestion.courses.refresh', lambda *args, **kwargs: 0)

    rc = run.main(['--sources', 'hh', '--countries', 'KZ'])
    assert rc == 1
    with isolated_db.connect() as conn:
        ids = {row.source_id for row in conn.execute(sa.select(tables.vacancies.c.source_id).where(tables.vacancies.c.source == 'hh'))}
    assert '100' in ids


