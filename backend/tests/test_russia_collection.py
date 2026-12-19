"""Russia's market: hh.ru and freehire searched for Russia, and Russian remote postings that are open to Kazakhstan."""
from collections import Counter
from datetime import datetime, timezone

import httpx
import pytest

from ingestion import run
from ingestion.eligibility import open_to_kazakhstan
from ingestion.sources import freehire, hh
from ingestion.store import merge_duplicates, purge_unseen


def ru_item(vacancy_id, name='Python-разработчик', **extra):
    return {'id': vacancy_id, 'name': name, 'alternate_url': f'https://hh.ru/vacancy/{vacancy_id}', 'archived': False,
            'employer': {'name': 'Яндекс'}, 'experience': {'id': 'between1And3'}, 'area': {'name': 'Москва'},
            'work_format': [{'id': 'ON_SITE'}], 'published_at': '2026-12-16T10:00:00+0300', 'salary_range': None,
            '_country': 'RU', **extra}


def api_for(handler, calls):
    def recorded(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return handler(request)
    return hh.Client(httpx.Client(transport=httpx.MockTransport(recorded)), 'token', 'dev@example.org', sleep=lambda _: None)


def test_russia_is_searched_on_hh_ru_and_a_deep_search_is_split_by_publication_time(monkeypatch):
    monkeypatch.setattr(hh, 'ROLES', ('96',))
    calls = []

    def handler(request):
        params = request.url.params
        # Too deep for one search, and still too deep for one experience level: only a time window is small enough.
        if 'date_to' not in params:
            return httpx.Response(200, json={'found': 9000, 'pages': 20, 'items': []})
        window = f"{params.get('date_from', 'start')}..{params['date_to']}"
        if 'date_from' not in params:  # everything older than the last 30 days
            return httpx.Response(200, json={'found': 3, 'pages': 1, 'items': [ru_item(f'old-{params["experience"]}')]})
        return httpx.Response(200, json={'found': 50, 'pages': 1, 'items': [ru_item(f'new-{params["experience"]}'),
                                                                          ru_item(window)]})

    found = list(hh.search(api_for(handler, calls), 'RU'))
    assert all(request.url.params['area'] == '113' and request.url.params['host'] == 'hh.ru' for request in calls)
    assert {item['_country'] for item in found} == {'RU'}
    ids = [item['id'] for item in found]
    assert 'old-noExperience' in ids and 'new-moreThan6' in ids and len(ids) == len(set(ids))
    windows = [request.url.params for request in calls if 'date_to' in request.url.params]
    assert any('date_from' in params for params in windows) and any('date_from' not in params for params in windows)


def test_a_russian_office_posting_belongs_to_russia_only():
    item = hh.parse({**ru_item('1'), '_skills': (('python',), ())})
    assert item and item.location_country == 'RU' and item.location_city == 'moscow'
    assert item.eligible_countries == ('RU',) and item.url == 'https://hh.ru/vacancy/1' and not item.worldwide


@pytest.mark.parametrize('text,expected', [
    ('Удалённая работа, рассматриваем кандидатов из Казахстана и Беларуси.', True),
    ('Работаем удалённо из любой страны.', True),
    ('Удалёнка, РФ и СНГ.', True),
    ('Полностью удалённо, но оформление только для граждан РФ. СНГ не рассматриваем.', False),
    ('Удалённо из любой точки мира, но вы должны находиться на территории РФ.', False),
    ('Кандидаты из СНГ — да, но нужен статус налогового резидента РФ.', False),
    ('Удалённая работа по всей России.', False),
    ('Remote within the CIS, except Kazakhstan', False),
])
def test_a_russian_remote_posting_is_open_to_kazakhstan_only_when_its_text_says_so(text, expected):
    assert open_to_kazakhstan(text) is expected


def test_russian_remote_posting_open_to_kazakhstan_counts_for_both_and_keeps_it_on_later_runs():
    remote = {**ru_item('2'), 'work_format': [{'id': 'REMOTE'}], 'key_skills': [{'name': 'Python'}],
              'description': '<p>Python, SQL. Удалённо, рассматриваем кандидатов из Казахстана.</p>'}
    item = hh.parse(remote)
    assert item and item.is_remote and item.location_country is None and item.eligible_countries == ('KZ', 'RU')
    closed = hh.parse({**remote, 'description': '<p>Python. Удалённо, только граждане РФ.</p>'})
    assert closed and closed.eligible_countries == ('RU',)
    # A later run has no text, only what the first read decided.
    later = hh.parse({**ru_item('2'), 'work_format': [{'id': 'REMOTE'}], '_skills': (('python',), ()),
                      '_eligible': ('KZ', 'RU')})
    assert later and later.eligible_countries == ('KZ', 'RU')


def test_kazakhstan_postings_are_unchanged():
    item = hh.parse({**ru_item('3', alternate_url='https://hh.kz/vacancy/3', area={'name': 'Алматы'}),
                     '_country': 'KZ', '_skills': (('python',), ())})
    assert item and item.location_country == 'KZ' and item.location_city == 'almaty' and item.eligible_countries == ('KZ',)


def test_postings_beyond_the_per_run_limit_wait_for_the_next_run(monkeypatch):
    monkeypatch.setattr(hh, 'ROLES', ('96',))
    calls = []

    def handler(request):
        if request.url.path == '/vacancies':
            return httpx.Response(200, json={'found': 4, 'pages': 1, 'items': [ru_item(str(n)) for n in range(1, 5)]})
        return httpx.Response(200, json={'description': '<p>Python</p>', 'key_skills': []})

    deferred: Counter = Counter()
    stored = {'1': (('python',), (), ('RU',))}
    items = list(hh.fetch(api_for(handler, calls), stored, countries=('RU',), new_limit=2, deferred=deferred))
    assert [item['id'] for item in items] == ['1', '2', '3'] and deferred == Counter({'RU': 1})
    assert [request.url.path for request in calls if request.url.path != '/vacancies'] == ['/vacancies/2', '/vacancies/3']
    assert all(request.url.params['host'] == 'hh.ru' for request in calls)


MOSCOW_JOB = {'public_slug': 'python-moscow-1', 'title': 'Python Developer', 'company': 'Ozon', 'source': 'potok',
              'countries': ['ru'], 'cities': ['Moscow'], 'location': 'Moscow, Russia', 'work_mode': 'onsite',
              'description': '<p>Python, SQL</p>'}


def test_freehire_judges_a_posting_for_the_searched_country_and_merging_keeps_both_views():
    for_kz = freehire.parse({**MOSCOW_JOB, '_searched_country': 'KZ'})
    for_ru = freehire.parse({**MOSCOW_JOB, '_searched_country': 'RU'})
    assert for_kz and for_kz.location_country is None and for_kz.eligible_countries == ()
    assert for_ru and for_ru.location_country == 'RU' and for_ru.location_city == 'moscow'
    assert for_ru.eligible_countries == ('RU',)
    [merged] = merge_duplicates([for_kz, for_ru])
    assert merged.location_country == 'RU' and merged.location_city == 'moscow' and merged.eligible_countries == ('RU',)


def test_freehire_reads_a_category_too_deep_for_paging_one_source_at_a_time():
    seen = []

    def handler(request):
        params = dict(request.url.params)
        if request.url.path.endswith('/facets'):
            if 'category' in params:
                return httpx.Response(200, json={'data': {'facets': {'source': {'trudvsem': 1500, 'hh': 1000, 'potok': 900}}}})
            return httpx.Response(200, json={'data': {'facets': {'category': {'backend': 3400, 'qa': 50}}}})
        seen.append((params.get('category'), params.get('source'), params['offset']))
        return httpx.Response(200, json={'data': [{'public_slug': f"{params.get('category')}-{params.get('source')}-{params['offset']}"}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    jobs = list(freehire.fetch(client, 'RU', pause=0, skip_sources={'hh'}))
    searches = {(category, source) for category, source, _ in seen}
    assert searches == {('backend', 'trudvsem'), ('backend', 'potok'), ('qa', None)}
    assert len([1 for category, source, _ in seen if source == 'trudvsem']) == 15
    assert {job['_searched_country'] for job in jobs} == {'RU'}


def test_a_run_deletes_closed_hh_postings_only_on_the_sites_it_read():
    from sqlalchemy.dialects import postgresql

    class Recording:
        def execute(self, statement):
            self.sql = str(statement.compile(dialect=postgresql.dialect(), compile_kwargs={'literal_binds': True}))
            return type('Result', (), {'rowcount': 1})()

    connection = Recording()
    purge_unseen(connection, 'hh', datetime(2026, 12, 19, tzinfo=timezone.utc), ['https://hh.kz/'])  # type: ignore[arg-type]
    assert 'https://hh.kz/' in connection.sql and 'hh.ru' not in connection.sql


def test_russia_alone_reads_neither_remote_board(monkeypatch):
    def unexpected(*_args, **_kwargs):
        raise AssertionError('read for Kazakhstan only')
    monkeypatch.setattr(run.himalayas, 'fetch', unexpected)
    monkeypatch.setattr(run.remoteok, 'fetch', unexpected)
    monkeypatch.setattr(freehire, 'fetch', lambda client, country, skip_sources=(): iter([{**MOSCOW_JOB, '_searched_country': country}]))
    jobs, _, failures = run.collect(None, {'himalayas', 'remoteok', 'freehire'}, countries=('RU',))  # type: ignore[arg-type]
    assert not failures and [job.location_country for job in jobs] == ['RU']


def test_unknown_market_is_refused():
    with pytest.raises(SystemExit):
        run.main(['--dry-run', '--countries', 'KZ,US', '--sources', 'remoteok'])


@pytest.mark.parametrize('title,profession', [
    ('Специалист по информационной безопасности', 'Security Engineer'),
    ('Ведущий специалист отдела мониторинга и контроля ИТ-безопасности', 'Security Engineer'),
    ('Специалист по защите информации', 'Security Engineer'),
    ('Инженер по пожарной безопасности', None),
    ('Специалист по промышленной безопасности', None),
    ('Преподаватель-организатор основ безопасности жизнедеятельности', None),
    ('Инспектор транспортной безопасности', None),
    ('IT-архитектор', 'Solutions Architect'),
    ('Архитектор IP сети ЦОД', 'Solutions Architect'),
    ('Системный архитектор', 'Solutions Architect'),
    ('Главный архитектор проекта', None),
    ('Ландшафтный архитектор', None),
    ('Архитектор', None),
])
def test_safety_officers_and_building_architects_from_russias_job_portal_are_not_it(title, profession):
    from ingestion.classify import profession_for_title
    assert profession_for_title(title) == profession


def test_postings_beyond_the_limit_are_counted_with_snippet_skills_and_read_in_full_later(monkeypatch):
    monkeypatch.setattr(hh, 'ROLES', ('96',))
    calls = []
    snippet = {'requirement': 'Опыт работы с <highlighttext>Python</highlighttext> и PostgreSQL', 'responsibility': 'Писать API'}

    def handler(request):
        if request.url.path == '/vacancies':
            return httpx.Response(200, json={'found': 3, 'pages': 1, 'items': [
                ru_item(str(n), snippet=snippet, work_format=[{'id': 'REMOTE'}]) for n in range(1, 4)]})
        return httpx.Response(200, json={'description': '<p>Python, Django. Рассматриваем кандидатов из Казахстана.</p>',
                                         'key_skills': []})

    deferred: Counter = Counter()
    raw = list(hh.fetch(api_for(handler, calls), countries=('RU',), new_limit=1, deferred=deferred, partial=True))
    assert [item['id'] for item in raw] == ['1', '2', '3'] and deferred == Counter({'RU': 2})
    assert len([request for request in calls if request.url.path != '/vacancies']) == 1
    full, *partial = [hh.parse(item) for item in raw]
    assert full and not full.skills_partial and full.eligible_countries == ('KZ', 'RU')
    assert all(item and item.skills_partial and item.skills == ('python', 'postgresql') for item in partial)
    # Read from a snippet only, so not yet known to be open to Kazakhstan.
    assert all(item and item.eligible_countries == ('RU',) for item in partial)


def test_without_the_partial_column_the_store_drops_it():
    from ingestion.store import upsert

    class Recording:
        def execute(self, statement, rows=None):
            self.rows = rows

        def begin_nested(self):
            from contextlib import nullcontext
            return nullcontext()

    item = hh.parse({**ru_item('9'), '_skills': (('python',), ())})
    connection = Recording()
    upsert(connection, [item], datetime(2026, 12, 19, tzinfo=timezone.utc), partial_column=False)  # type: ignore[arg-type,list-item]
    assert 'skills_partial' not in connection.rows[0]
    upsert(connection, [item], datetime(2026, 12, 19, tzinfo=timezone.utc))  # type: ignore[arg-type,list-item]
    assert connection.rows[0]['skills_partial'] is False


def test_postings_hh_refuses_to_open_are_kept_with_snippet_skills_and_the_run_stops_asking(monkeypatch):
    monkeypatch.setattr(hh, 'ROLES', ('96',))
    calls = []
    snippet = {'requirement': 'Python и PostgreSQL'}

    def handler(request):
        if request.url.path == '/vacancies':
            return httpx.Response(200, json={'found': 8, 'pages': 1, 'items': [ru_item(str(n), snippet=snippet) for n in range(8)]})
        if request.url.path == '/vacancies/0':
            return httpx.Response(200, json={'description': '<p>Python, Django</p>', 'key_skills': []})
        return httpx.Response(403)

    deferred: Counter = Counter()
    jobs = [hh.parse(item) for item in hh.fetch(api_for(handler, calls), countries=('RU',), deferred=deferred, partial=True)]
    assert [job.skills_partial for job in jobs if job] == [False] + [True] * 7 and deferred == Counter({'RU': 7})
    opened = [request for request in calls if request.url.path != '/vacancies']
    assert len(opened) == 1 + hh.MAX_REFUSED


def test_a_dropped_connection_to_hh_is_retried():
    attempts = []

    def handler(request):
        attempts.append(request)
        if len(attempts) < 3:
            raise httpx.ReadTimeout('timed out')
        return httpx.Response(200, json={'found': 0})

    assert api_for(handler, []).get('/vacancies').json() == {'found': 0} and len(attempts) == 3
