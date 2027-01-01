"""Tests for hosted Streamable HTTP remote MCP (`POST/GET/DELETE/OPTIONS /mcp`), rate limits, and usage metrics."""
from concurrent.futures import Future
from datetime import date, datetime, timedelta, timezone
import json

from conftest import store_daily
import pytest
import sqlalchemy as sa

from api.routes import usage as usage_routes
from api.routes import vacancies as vacancy_routes
from application import usage
from application.market_analytics import MarketAnalytics
from application.market_history import MarketHistory
from application.market_vacancies import MarketVacancies
from application.mcp_catalog import SERVER_INSTRUCTIONS, TOOL_NAMES
from application.mcp_tools import TOOLS
from application.profession_names import LANGUAGE_ALIASES, PROFESSION_ALIASES, PROFESSIONS, resolve_profession
from domain.languages import LANGUAGES
from core import security
from infrastructure import community_store, database, market_store, tables
from ingestion.classify import RULES_SINCE


class _InlineExecutor:
    def submit(self, fn, *args):
        fut = Future()
        fut.set_result(fn(*args))
        return fut


def _rpc(client, method: str, params: dict | None = None, req_id: int | None = 1, headers: dict | None = None):
    body: dict = {'jsonrpc': '2.0', 'method': method}
    if req_id is not None:
        body['id'] = req_id
    if params is not None:
        body['params'] = params
    return client.post('/mcp', json=body, headers=headers)


@pytest.fixture
def mcp_market_data(isolated_db, monkeypatch):
    today = date(2026, 12, 26)
    now = datetime(today.year, today.month, today.day, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(database, 'now', lambda: now)
    monkeypatch.setattr('application.market_history.RULES_CHANGES', (date(2026, 1, 1),))
    monkeypatch.setattr('application.mcp_arguments.RUSSIA_SINCE', date(2026, 1, 1))

    # 7 non-reconstructed days in vacancy_days so days=7 is sufficient, while days=30 is insufficient.
    daily_rows = []
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        step = 6 - offset
        open_da = 20 + step
        daily_rows.extend([
            {'day': day, 'country': 'KZ', 'profession': 'Data Analyst', 'skill': '',
             'open_vacancies': open_da, 'new_vacancies': 3, 'reconstructed': False},
            {'day': day, 'country': 'KZ', 'profession': 'Data Analyst', 'skill': 'sql',
             'open_vacancies': 14 + (1 if step >= 3 else 0), 'new_vacancies': 2, 'reconstructed': False},
            {'day': day, 'country': 'KZ', 'profession': 'Data Analyst', 'skill': 'python',
             'open_vacancies': 10 + step, 'new_vacancies': 2, 'reconstructed': False},
            {'day': day, 'country': 'KZ', 'profession': 'Data Scientist', 'skill': '',
             'open_vacancies': 15, 'new_vacancies': 2, 'reconstructed': False},
        ])
    vac_rows = [
        {
            'source': 'hh',
            'source_id': f'hh-{i}',
            'title': f'Data Analyst {i}',
            'company': f'Kaspi {i}',
            'url': f'https://hh.kz/vacancy/{100 + i}',
            'profession': 'Data Analyst',
            'skills': ['sql', 'python', 'airflow', 'docker', 'git', 'postgresql', 'tableau', 'dbt'] if i >= 4 else ['sql', 'python'],
            'nice_skills': ['kubernetes'] if i >= 4 else [],
            'location_country': 'KZ',
            'location_city': 'almaty' if i % 2 == 0 else 'astana',
            'work_format': 'office' if i % 2 == 0 else 'remote',
            'is_remote': i % 2 == 1,
            'worldwide': False,
            'eligible_countries': ['KZ'],
            'seniority': 'entry-level' if i == 0 else 'mid-level',
            'experience': 'none' if i == 0 else '1-3',
            'salary_min': 600_000 + i * 50_000,
            'salary_max': 800_000 + i * 50_000,
            'salary_currency': 'KZT',
            'salary_period': 'month',
            'description': 'SECRET HH DESCRIPTION MUST NEVER LEAK TO MCP',
            'published_at': now - timedelta(days=1),
            'first_seen_at': now - timedelta(days=1),
            'last_seen_at': now,
        }
        for i in range(6)
    ]
    vac_rows.append({
        'source': 'freehire',
        'source_id': 'fh-ds-1',
        'title': 'Senior Data Scientist',
        'company': 'GlobalAI',
        'url': 'https://freehire.me/jobs/ds-1',
        'profession': 'Data Scientist',
        'skills': ['python', 'sql', 'pytorch'],
        'nice_skills': [],
        'location_country': None,
        'location_city': None,
        'work_format': 'remote',
        'is_remote': True,
        'worldwide': True,
        'eligible_countries': [],
        'seniority': 'senior',
        'experience': '3-6',
        'salary_min': 4000,
        'salary_max': 5000,
        'salary_currency': 'USD',
        'salary_period': 'month',
        'description': 'REMOTE DESCRIPTION MUST NOT LEAK',
        'published_at': now - timedelta(hours=12),
        'first_seen_at': now - timedelta(hours=12),
        'last_seen_at': now,
    })

    with isolated_db.begin() as conn:
        store_daily(conn, daily_rows)
        conn.execute(sa.insert(tables.vacancies), vac_rows)

    history = MarketHistory(
        lambda profession, since: market_store.list_market('KZ', profession, since),
        lambda: today,
        load_postings=lambda since: market_store.list_market_postings('KZ', since),
        country='KZ',
    )
    postings = MarketVacancies(
        lambda profession: market_store.list_recent_vacancies(profession, 'KZ', now - timedelta(days=30)),
        'KZ',
        now=lambda: now,
    )
    analytics = MarketAnalytics(
        'KZ',
        today=lambda: today,
        load_salary_daily=lambda prof, lvl, since, cur: market_store.list_salary_daily('KZ', prof, lvl, since, cur),
        load_breakdown_daily=lambda dim, prof, since: market_store.list_market_breakdown_daily('KZ', dim, prof, since),
        load_metrics_daily=lambda prof, since: market_store.list_profession_metrics_daily('KZ', prof, since),
        load_company_weekly=lambda since_week: market_store.list_company_weekly('KZ', since_week),
        load_postings=lambda: market_store.list_analytics_postings('KZ'),
    )
    monkeypatch.setattr(vacancy_routes, 'market_history', history)
    monkeypatch.setattr(vacancy_routes, 'market_vacancies', postings)
    monkeypatch.setattr(vacancy_routes, 'market_analytics', analytics)
    monkeypatch.setattr('application.market_analytics.RUSSIA_SINCE', date(2026, 1, 1))
    security.buckets.clear()
    return now


def test_mcp_streamable_http_protocol_handshake_cors_and_verbs(client):
    security.buckets.clear()
    # OPTIONS CORS preflight
    opt = client.options('/mcp')
    assert opt.status_code == 204
    assert opt.headers['access-control-allow-origin'] == '*'
    assert 'MCP-Protocol-Version' in opt.headers['access-control-allow-headers']

    # GET returns 405 (stateless server) and DELETE returns 204
    get_res = client.get('/mcp')
    assert get_res.status_code == 405
    assert 'POST' in get_res.headers['allow']
    assert client.delete('/mcp').status_code == 204

    # initialize + protocol version negotiation
    init = _rpc(client, 'initialize', {'protocolVersion': '2025-06-18', 'clientInfo': {'name': 'chatgpt'}})
    assert init.status_code == 200
    body = init.json()
    assert body['result']['protocolVersion'] == '2025-06-18'
    assert body['result']['serverInfo']['name'] == 'careerflow'
    assert 'tools' in body['result']['capabilities']

    # notifications/initialized -> 202 Accepted with empty body
    notif = _rpc(client, 'notifications/initialized', req_id=None)
    assert notif.status_code == 202
    assert notif.content == b''

    # ping
    assert _rpc(client, 'ping', req_id=2).json()['result'] == {}

    # tools/list exposes all 22 read-only tools with readOnlyHint=True and profession enums
    tools_res = _rpc(client, 'tools/list', req_id=3).json()['result']['tools']
    assert {t['name'] for t in tools_res} == TOOL_NAMES
    assert len(tools_res) == 22
    by_name = {t['name']: t for t in tools_res}
    for t in tools_res:
        assert t['annotations']['readOnlyHint'] is True
        assert t['annotations']['destructiveHint'] is False
        assert t['inputSchema']['type'] == 'object'
    assert by_name['salary_stats']['inputSchema']['properties']['profession']['enum'] == [*PROFESSIONS, *LANGUAGES]
    assert 'KZT for KZ' in by_name['search_vacancies']['inputSchema']['properties']['min_salary']['description']
    assert RULES_SINCE.isoformat() in by_name['profession_trend']['description']

    # Error handling: invalid JSON, unknown method, unknown tool, JSON-RPC batch
    bad_json = client.post('/mcp', content=b'{not-json', headers={'Content-Type': 'application/json'})
    assert bad_json.status_code == 400
    assert bad_json.json()['error']['code'] == -32700

    assert _rpc(client, 'unknown/method', req_id=4).json()['error']['code'] == -32601
    assert _rpc(client, 'tools/call', {'name': 'nope', 'arguments': {}}, req_id=5).json()['error']['code'] == -32602

    batch = client.post('/mcp', json=[
        {'jsonrpc': '2.0', 'id': 10, 'method': 'ping'},
        {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
    ])
    assert batch.status_code == 200
    assert len(batch.json()) == 1 and batch.json()[0]['id'] == 10


def test_mcp_all_twelve_readonly_tools_and_privacy_rules(client, mcp_market_data, monkeypatch):
    def call(name: str, arguments: dict):
        res = _rpc(client, 'tools/call', {'name': name, 'arguments': arguments})
        assert res.status_code == 200
        result = res.json()['result']
        assert result['isError'] is False, result
        parsed = json.loads(result['content'][0]['text'])
        assert parsed == result['structuredContent']
        return parsed

    ov = call('market_overview', {'country': 'KZ'})
    assert ov['open'] == 7 and ov['in_country'] == 6 and ov['remote'] == 1

    vac = call('search_vacancies', {'profession': 'da', 'country': 'KZ', 'limit': 10})
    assert vac['total'] == 6 and vac['shown'] == 6
    assert 'SECRET HH DESCRIPTION' not in json.dumps(vac)
    assert all('description' not in it for it in vac['items'])

    sk = call('top_skills', {'profession': 'da'})
    assert sk['skills'][0]['skill'] in {'sql', 'python'}

    sal = call('salary_stats', {'profession': 'da'})
    assert sal['min_sample_per_currency'] == 5
    assert sal['groups'][0]['currency'] == 'KZT' and sal['groups'][0]['count'] == 6

    assert [(row['level'], row['open']) for row in sal['levels']][0][0] == 'junior' and len(sal['levels']) == 5
    assert call('salary_stats', {'profession': 'da', 'level': 'middle'})['levels'] == []

    skill = call('skill_brief', {'skill': 'Python'})
    assert skill['skill'] == 'python' and 0 < skill['open'] <= 7
    assert skill['professions'][0]['profession'] == 'Data Analyst' and 0 < skill['professions'][0]['share_pct'] <= 100
    assert 'python' not in {row['skill'] for row in skill['asked_with']} and len(skill['levels']) == 5
    assert skill['free_courses'] == []
    monkeypatch.setattr('application.course_lookup.content_store.get_skill_courses', lambda skills, lang: {'python': [
        {'title': f'Python {lang}', 'platform': 'Stepik', 'hours': 12, 'price_type': 'free', 'course_url': 'https://stepik.org/1'}]})
    course = call('skill_brief', {'skill': 'Python', 'lang': 'kk'})['free_courses'][0]
    assert (course['title'], course['hours'], course['url']) == ('Python kk', 12, 'https://stepik.org/1')
    wrong = _rpc(client, 'tools/call', {'name': 'skill_brief', 'arguments': {'skill': 'python', 'lang': 'russian'}}).json()['result']
    assert wrong['isError'] is True and 'en, ru or kk' in wrong['content'][0]['text']
    unknown = _rpc(client, 'tools/call', {'name': 'skill_brief', 'arguments': {'skill': 'zzz'}}).json()['result']
    assert unknown['isError'] is True and 'Unknown skill' in unknown['content'][0]['text']

    cmp = call('compare_professions', {'professions': ['da', 'ds']})
    assert [p['profession'] for p in cmp['professions']] == ['Data Analyst', 'Data Scientist']

    match = call('match_skills_to_vacancies', {'skills': ['python', 'sql'], 'profession': 'da', 'missing_max': 1})
    assert match['counts']['missing_0'] == 4
    assert match['ready_count'] == 4
    assert 'SECRET HH DESCRIPTION' not in json.dumps(match)

    # list_roles returns all 20 tracked roles with aliases and counts
    roles = call('list_roles', {'country': 'KZ'})
    assert len(roles['roles']) == 21
    da_role = next(r for r in roles['roles'] if r['profession'] == 'Data Analyst')
    assert 'da' in da_role['aliases'] and da_role['open'] == 6

    # extract_skills normalizes CV free-text to canonical skills (e.g. "Power BI" -> "powerbi")
    ext = call('extract_skills', {'text': '3 years with Python, PyTorch, PostgreSQL, Docker, Kubernetes (k8s), Power BI'})
    assert {'python', 'pytorch', 'postgresql', 'docker', 'kubernetes', 'powerbi'} <= set(ext['skills'])
    assert ext['count'] >= 6

    # get_vacancy returns ALL uncapped required + nice skills & experience without leaking raw description
    vac_id = vac['items'][0]['id']
    assert vac_id.startswith('hh:')
    detail = call('get_vacancy', {'id': 'hh:hh-5', 'country': 'KZ'})
    assert len(detail['required_skills']) == 8  # uncapped (search_vacancies shows top 6)
    assert detail['nice_skills'] == ['kubernetes']
    assert detail['experience'] == '1-3'
    assert 'SECRET HH DESCRIPTION' not in json.dumps(detail)
    assert 'description' not in detail
    detail_by_url = call('get_vacancy', {'id': 'https://hh.kz/vacancy/105', 'country': 'KZ'})
    assert detail_by_url['id'] == 'hh:hh-5'

    # top_companies & company filter in search_vacancies + match_skills_to_vacancies
    comps = call('top_companies', {'profession': 'da', 'country': 'KZ', 'limit': 10})
    assert len(comps['companies']) >= 1
    kaspi_only = call('search_vacancies', {'company': 'Kaspi 2', 'country': 'KZ'})
    assert kaspi_only['total'] == 1 and kaspi_only['items'][0]['company'] == 'Kaspi 2'
    kaspi_match = call('match_skills_to_vacancies', {'skills': ['python', 'sql'], 'company': 'Kaspi 1', 'country': 'KZ'})
    assert kaspi_match['total_open'] == 1

    # 4 snapshot analytics tools on /mcp
    st_sal = call('salary_trend', {'profession': 'da', 'days': 30})
    assert st_sal['min_sample'] == 5 and st_sal['insufficient_history'] is True
    brk = call('market_breakdown_trend', {'dimension': 'work_format', 'days': 30})
    assert brk['dimension'] == 'work_format'
    vel = call('hiring_velocity', {'profession': 'da', 'days': 30})
    assert vel['summary']['latest_open'] == 6
    cw = call('top_companies_weekly', {'weeks': 4, 'limit': 5})
    assert cw['min_sample'] == 5

    brief = call('role_brief', {'profession': 'da'})
    assert brief['open'] == 6 and brief['junior_open'] >= 1

    cities = call('get_cities_breakdown', {'profession': 'da'})
    assert {loc['slug'] for loc in cities['locations']} == {'almaty', 'astana'}

    cmp_cities = call('compare_cities', {'cities': ['Алматы', 'Астана'], 'profession': 'da'})
    assert [c['city'] for c in cmp_cities['cities']] == ['almaty', 'astana']
    assert [c['country'] for c in cmp_cities['cities']] == ['KZ', 'KZ']
    assert cmp_cities['country'] == 'KZ'
    assert cmp_cities['cities'][0]['open'] == 3 and cmp_cities['cities'][1]['open'] == 3
    assert cmp_cities['min_sample_per_currency'] == 5

    # Trends enforce comparable_days >= requested days and normalize skills in skill_trend!
    tr7 = call('profession_trend', {'profession': 'da', 'days': 7})
    assert tr7['insufficient_history'] is False and tr7['change_abs'] == 6
    tr30 = call('profession_trend', {'profession': 'da', 'days': 30})
    assert tr30['insufficient_history'] is True and tr30['change_pct'] is None

    st7 = call('skill_trend', {'skills': ['Python', 'SQL'], 'profession': 'da', 'days': 7})
    assert st7['insufficient_history'] is False
    assert {s['skill'] for s in st7['skills']} == {'python', 'sql'}
    assert st7['not_found'] == []
    st30 = call('skill_trend', {'skills': ['python'], 'profession': 'da', 'days': 30})
    assert st30['insufficient_history'] is True and st30['skills'][0]['change_pp'] is None

    rs7 = call('rising_skills', {'profession': 'da', 'days': 7})
    assert rs7['insufficient_history'] is False
    rs30 = call('rising_skills', {'profession': 'da', 'days': 30})
    assert rs30['insufficient_history'] is True and rs30['rising'] == []

    wi = call('what_if_skills', {'skills': ['python'], 'add_skills': ['sql'], 'profession': 'da', 'missing_max': 0})
    assert wi['before']['exact'] == 0 and wi['after']['exact'] == 4 and wi['delta']['exact'] == 4

    # Unknown profession returns isError=True cleanly (never 500)
    err = _rpc(client, 'tools/call', {'name': 'salary_stats', 'arguments': {'profession': 'astronaut'}}).json()['result']
    assert err['isError'] is True
    assert 'Valid professions' in err['structuredContent']['error']


def test_mcp_rate_limit_and_anonymized_metrics(client, isolated_db, mcp_market_data, monkeypatch):
    tracker = usage.Tracker(community_store.insert_usage_events, database.now, executor=_InlineExecutor())  # type: ignore[arg-type]
    monkeypatch.setattr(usage_routes, 'tracker', tracker)

    # Non-local request records mcp_tool event with daily hashed IP (never raw IP)
    res = _rpc(
        client,
        'tools/call',
        {'name': 'market_overview', 'arguments': {'country': 'KZ'}},
        headers={'X-Forwarded-For': '203.0.113.42'},
    )
    assert res.status_code == 200

    # CLI User-Agent on /market/* records cli_market version metric
    cli_res = client.get(
        '/market/professions',
        headers={'User-Agent': 'careerflow-cli/0.5.2 (Windows)', 'X-Forwarded-For': '198.51.100.7'},
    )
    assert cli_res.status_code == 200

    rows = community_store.list_usage_events(database.now() - timedelta(minutes=5))
    events = {(r['name'], r['page'], r['detail']) for r in rows}
    assert ('mcp_tool', 'mcp', 'market_overview') in events
    assert ('cli_market', 'market', 'careerflow-cli/0.5.2') in events
    for r in rows:
        assert '203.0.113.42' not in str(r)
        assert '198.51.100.7' not in str(r)

    # Rate limit on POST /mcp
    security.buckets.clear()
    monkeypatch.setattr(security, 'MCP_LIMIT', 2)
    assert _rpc(client, 'ping', req_id=1).status_code == 200
    assert _rpc(client, 'ping', req_id=2).status_code == 200
    blocked = _rpc(client, 'ping', req_id=3)
    assert blocked.status_code == 429 and blocked.headers['retry-after'] == '60'
    security.buckets.clear()


def test_mcp_compare_cities_cross_country(client, isolated_db, mcp_market_data, monkeypatch):
    """compare_cities supports comparing KZ and RU cities in one call (auto-detect and :kz/:ru suffixes)."""
    now = mcp_market_data
    ru_rows = [
        {
            'source': 'hh',
            'source_id': f'hh-ru-{i}',
            'title': f'Data Analyst RU {i}',
            'company': f'Yandex {i}',
            'url': f'https://hh.ru/vacancy/{500 + i}',
            'profession': 'Data Analyst',
            'skills': ['sql', 'python', 'clickhouse'],
            'nice_skills': [],
            'location_country': 'RU',
            'location_city': 'moscow',
            'work_format': 'hybrid',
            'is_remote': False,
            'worldwide': False,
            'eligible_countries': ['RU'],
            'seniority': 'mid-level',
            'experience': '1-3',
            'salary_min': 200_000,
            'salary_max': 250_000,
            'salary_currency': 'RUB',
            'salary_period': 'month',
            'description': 'RU SECRET',
            'published_at': now - timedelta(days=1),
            'first_seen_at': now - timedelta(days=1),
            'last_seen_at': now,
        }
        for i in range(2)
    ]
    with isolated_db.begin() as conn:
        conn.execute(sa.insert(tables.vacancies), ru_rows)

    orig_postings = vacancy_routes._postings
    ru_postings = MarketVacancies(
        lambda profession: market_store.list_recent_vacancies(profession, 'RU', now - timedelta(days=30)),
        'RU',
        now=lambda: now,
    )
    monkeypatch.setattr(vacancy_routes, '_postings', lambda c='KZ': ru_postings if c == 'RU' else orig_postings(c))

    res = _rpc(client, 'tools/call', {'name': 'compare_cities', 'arguments': {'cities': ['Алматы', 'Москва'], 'profession': 'da'}})
    assert res.status_code == 200
    payload = res.json()['result']['structuredContent']
    assert payload['country'] == 'KZ+RU'
    assert payload['total_open'] == 8  # 6 KZ + 2 RU
    alm, msk = payload['cities']
    assert alm['city'] == 'almaty' and alm['country'] == 'KZ' and alm['open'] == 3 and alm['share_pct'] == 50.0
    assert msk['city'] == 'moscow' and msk['country'] == 'RU' and msk['open'] == 2 and msk['share_pct'] == 100.0
    assert 'hh.ru' in msk['sources']

    # Explicit :ru suffix overrides country="KZ"
    res2 = _rpc(client, 'tools/call', {'name': 'compare_cities', 'arguments': {'cities': ['almaty', 'moscow:ru'], 'country': 'KZ', 'profession': 'da'}})
    payload2 = res2.json()['result']['structuredContent']
    assert payload2['country'] == 'KZ+RU'
    assert payload2['cities'][1]['country'] == 'RU' and payload2['cities'][1]['open'] == 2


def test_every_tool_of_the_catalog_has_its_function():
    assert set(TOOLS) == TOOL_NAMES


def test_every_alias_and_every_profession_named_in_the_instructions_exists():
    assert set(PROFESSION_ALIASES.values()) <= set(PROFESSIONS)
    assert set(LANGUAGE_ALIASES.values()) == set(LANGUAGES)
    assert not set(LANGUAGE_ALIASES) & set(PROFESSION_ALIASES)
    named = SERVER_INSTRUCTIONS.split('live counts): ', 1)[1].split('. The last six', 1)[0]
    assert named.count('), ') == len(PROFESSIONS + LANGUAGES) - 1
    for part in named.split('), '):
        name, _, aliases = part.rstrip(')').partition(' (')
        assert name in PROFESSIONS + LANGUAGES, name
        assert {resolve_profession(alias) for alias in aliases.split('/')} == {name}


def test_a_huge_since_means_everything_and_the_level_is_named(client, mcp_market_data):
    security.buckets.clear()
    def call(name, **arguments):
        return _rpc(client, 'tools/call', {'name': name, 'arguments': arguments}).json()['result']['structuredContent']
    everything = call('search_vacancies', profession='da')
    assert call('search_vacancies', profession='da', since='99999999999d')['total'] == everything['total'] == 6
    # The fixture's first posting asks for no experience, the others for 1-3 years.
    assert {item['level'] for item in everything['items']} == {'junior', 'middle'}
    assert call('search_vacancies', profession='da', level='junior')['items'][0]['level'] == 'junior'


def test_unlocked_vacancies_did_not_fit_before(client, mcp_market_data, monkeypatch):
    def call(name, **arguments):
        return _rpc(client, 'tools/call', {'name': name, 'arguments': arguments}).json()['result']['structuredContent']
    security.buckets.clear()
    result = _rpc(client, 'tools/call', {'name': 'what_if_skills', 'arguments': {
        'skills': ['sql', 'python', 'airflow', 'docker', 'git', 'postgresql'], 'profession': 'da', 'add_skills': ['tableau'], 'missing_max': 1,
    }}).json()['result']['structuredContent']
    assert result['delta']['matched'] == len(result['unlocked_vacancies']) == 2
    for item in result['unlocked_vacancies']:
        assert item['fit']['missing'] == ['dbt']
    nothing = _rpc(client, 'tools/call', {'name': 'what_if_skills', 'arguments': {
        'skills': ['sql', 'python'], 'add_skills': ['figma', 'asdkjhasd'], 'missing_max': 3}}).json()['result']['structuredContent']
    assert nothing['before'] == nothing['after'] and nothing['unlocked_vacancies'] == []
    assert nothing['unrecognized_skills'] == ['asdkjhasd']
    assert call('match_skills_to_vacancies', skills=['sql', 'asdkjhasd'])['unrecognized_skills'] == ['asdkjhasd']
    assert 'unrecognized_skills' not in call('match_skills_to_vacancies', skills=['sql'])


def test_mcp_batches_are_small_counted_by_call_and_off_the_event_loop(client, mcp_market_data, monkeypatch):
    import threading

    from api.routes import mcp
    from core import security
    ping = {'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}
    refused = client.post('/mcp', json=[ping] * 21)
    assert refused.status_code == 400 and 'at most 20' in refused.json()['error']['message']

    threads = set()
    real = mcp.handle_jsonrpc_message

    def handle(*args, **kwargs):
        threads.add(threading.current_thread().name)
        return real(*args, **kwargs)
    monkeypatch.setattr(mcp, 'handle_jsonrpc_message', handle)
    security.buckets.clear()
    for _ in range(6):
        assert len(client.post('/mcp', json=[ping] * 20).json()) == 20
    assert client.post('/mcp', json=ping).status_code == 429  # 120 calls were made in 6 requests
    assert threads and all('AnyIO worker' in name for name in threads)


def test_wrong_argument_types_are_explained_and_never_break_the_server(client, mcp_market_data):
    def call(tool, arguments):
        response = _rpc(client, 'tools/call', {'name': tool, 'arguments': arguments})
        assert response.status_code == 200, (tool, arguments, response.text)
        return response.json()['result']
    for tool, arguments in (('profession_trend', {'profession': 'da', 'days': [7]}), ('top_companies', {'limit': 'abc'}),
                            ('match_skills_to_vacancies', {'skills': 5}), ('top_skills', {'profession': 5})):
        result = call(tool, arguments)
        assert result['isError'] and 'invalid literal' not in result['content'][0]['text']
    many = call('match_skills_to_vacancies', {'skills': [f'skill {number}' for number in range(201)]})
    assert many['isError'] and '200' in many['structuredContent']['error']
    for body in (b'[' * 100_000, b'{"id": ' + b'9' * 5000 + b'}', b'\xff'):
        assert client.post('/mcp', content=body, headers={'content-type': 'application/json'}).status_code == 400


def test_nothing_open_in_a_city_is_told_from_a_wrong_question(client, mcp_market_data):
    def ask(name, **arguments):
        result = _rpc(client, 'tools/call', {'name': name, 'arguments': arguments}).json()['result']
        return result['content'][0]['text'] if result.get('isError') else result['structuredContent'].get('note')

    other, unknown = 'City "moscow" belongs to country="RU", not "KZ".', 'Unknown city "almatu". Did you mean: almaty?'
    for name, more in (('search_vacancies', {}), ('top_companies', {}), ('match_skills_to_vacancies', {'skills': ['sql']}),
                       ('what_if_skills', {'skills': ['sql'], 'add_skills': ['python']})):
        assert ask(name, city='moscow', **more) == other
        assert ask(name, city='almatu', **more) == unknown
        assert ask(name, city='almaty', **more) is None and ask(name, city='semey', **more) is None
    assert ask('compare_cities', cities=['almaty', 'almatu', 'moscow'], country='KZ') == f'{unknown} {other}'
    assert ask('compare_cities', cities=['almaty', 'semey']) is None
    assert 'Pass country=\\"RU\\"' in ask('search_vacancies', place='ru') and ask('search_vacancies', place='kz') is None


def test_new_vacancies_of_the_week_are_the_same_in_every_tool(client, mcp_market_data):
    def call(tool, arguments):
        return _rpc(client, 'tools/call', {'name': tool, 'arguments': arguments}).json()['result']['structuredContent']
    overview = call('market_overview', {'profession': 'da'})['new_7d']
    compared = {row['profession']: row['new_7d'] for row in call('compare_professions', {'professions': ['da', 'ds']})['professions']}
    assert overview == compared['Data Analyst'] == call('role_brief', {'profession': 'da'})['new_7d'] > 0
    assert call('profession_trend', {'profession': 'da', 'days': 7})['new_7d'] == overview
    assert 'still open' in call('hiring_velocity', {})['new_note']


def test_trends_across_a_change_of_the_rules_reach_the_assistant(client, mcp_market_data, monkeypatch):
    """The days a chart marks are dates: a tool that passes one on as it is fails on every call (24 December 2026)."""
    today = mcp_market_data.date()
    monkeypatch.setattr('application.market_history.RULES_CHANGES', (today - timedelta(days=1),))
    monkeypatch.setattr(vacancy_routes.market_analytics, '_load_breakdown_daily', lambda dimension, profession, since: [
        {'day': today - timedelta(days=ago), 'value': 'remote', 'open_vacancies': 6, 'new_vacancies': 1, 'reconstructed': False} for ago in range(4)])
    for name, arguments in (
        ('market_breakdown_trend', {'dimension': 'work_format'}), ('profession_trend', {'profession': 'da'}), ('skill_trend', {'skills': ['sql']}),
        ('rising_skills', {}), ('salary_trend', {'profession': 'da'}), ('hiring_velocity', {'profession': 'da'}), ('market_overview', {}),
    ):
        call_args = arguments if name == 'market_overview' else {**arguments, 'days': 7}
        result = _rpc(client, 'tools/call', {'name': name, 'arguments': call_args}).json()['result']
        assert result['isError'] is False, (name, result)
        if name == 'market_breakdown_trend':
            assert result['structuredContent']['notes'] == [{'day': str(today - timedelta(days=1)), 'kind': 'rules', 'source': None}]


def _answer(client, name: str, arguments: dict | None = None) -> dict:
    result = _rpc(client, 'tools/call', {'name': name, 'arguments': arguments or {}}).json()['result']
    assert result['isError'] is False, result
    return result['structuredContent']


def test_every_number_of_an_answer_is_of_the_same_day(client, mcp_market_data, monkeypatch):
    """The history and the list of postings are kept apart. Here the history is still of yesterday, with other counts."""
    old = {'updated': date(2026, 12, 25), 'snapshot': {'open': 50, 'country': 40, 'remote': 10, 'sources': {'hh': 50}},
           'professions': [{'profession': 'Data Analyst', 'open': 50, 'change': 9}], 'skills': [], 'series': []}
    monkeypatch.setattr(vacancy_routes.market_history, 'get', lambda *args, **kwargs: old)
    seen = [_answer(client, 'market_overview', {'profession': 'da'}), _answer(client, 'role_brief', {'profession': 'da'}),
            _answer(client, 'compare_professions', {'professions': ['da', 'ds']})['professions'][0]]
    for answer in seen:
        assert (answer['open'], answer['in_country'], answer['remote'], answer['sources']) == (6, 6, 0, {'hh.kz': 6})
    assert seen[1]['junior_share_pct'] == seen[2]['junior_share_pct'] == 16.7  # 1 of the 6 in the same answer
    assert seen[0]['updated'] == seen[1]['updated'] == '2026-12-26'
    assert seen[0]['top_professions'] == [{'profession': 'Data Analyst', 'open': 6, 'change': None}]
    assert _answer(client, 'top_skills', {'profession': 'da', 'limit': 1})['skills'] == [{'skill': 'python', 'open': 6, 'share_pct': 100.0}]
    assert next(role['open'] for role in _answer(client, 'list_roles')['roles'] if role['profession'] == 'Data Analyst') == 6


@pytest.mark.parametrize(('raw', 'country', 'expected'), [
    ('500,000', 'KZ', 500_000),
    ('1,200,000', 'KZ', 1_200_000),
    ('500 000', 'KZ', 500_000),
    ('500\u00a0000', 'KZ', 500_000),
    ('500.000', 'KZ', 500_000),
    ('3,000 USD', 'KZ', 1_500_000),
    ('$3,000', 'KZ', 1_500_000),
    ('500k', 'KZ', 500_000),
    ('200к', 'RU', 200_000),
    ('1,5m', 'KZ', 1_500_000),
    ('1.5м', 'RU', 1_500_000),
    ('200k₽', 'RU', 200_000),
    ('2500eur', 'KZ', 1_350_000),
    ('1,500k', 'KZ', 1_500_000),
    (500_000, 'KZ', 500_000),
])
def test_parse_min_salary_thousands_and_units(raw, country, expected):
    from application.mcp_arguments import parse_min_salary
    assert parse_min_salary(raw, country) == expected


@pytest.mark.parametrize('raw', ['от 500к', 'abc', '1,23', '500.5', '1,200.000', '$500 RUB', '0', '0k', '-100k', True])
def test_parse_min_salary_rejects_invalid_values(raw):
    from application.mcp_arguments import parse_min_salary
    with pytest.raises(ValueError):
        parse_min_salary(raw, 'KZ')


def test_mcp_rejects_unknown_arguments_and_parses_boolean_strings(client, mcp_market_data, monkeypatch):
    from api.routes import vacancies as vacancy_routes
    from application.market_vacancies import MarketVacancies

    tools = _rpc(client, 'tools/list').json()['result']['tools']
    assert all(t['inputSchema'].get('additionalProperties') is False for t in tools)

    typo = _rpc(client, 'tools/call', {'name': 'search_vacancies', 'arguments': {'professions': 'da'}}).json()['result']
    assert typo['isError'] is True
    assert 'Unknown argument "professions"' in typo['structuredContent']['error']
    assert 'Did you mean "profession"' in typo['structuredContent']['error']

    extra = _rpc(client, 'tools/call', {'name': 'search_vacancies', 'arguments': {'unknown_arg': 1}}).json()['result']
    assert extra['isError'] is True and 'Unknown argument "unknown_arg"' in extra['structuredContent']['error']

    # salary_only="false" must behave as False, not True
    now = mcp_market_data
    no_sal_row = {
        'source': 'freehire', 'source_id': 'no-sal', 'title': 'Data Analyst', 'company': 'NoPay',
        'url': 'https://freehire.me/jobs/no-sal', 'profession': 'Data Analyst', 'skills': ['sql'],
        'location_country': 'KZ', 'is_remote': False, 'worldwide': False, 'eligible_countries': ['KZ'],
        'published_at': now, 'first_seen_at': now, 'last_seen_at': now,
    }
    monkeypatch.setattr(vacancy_routes, 'market_vacancies', MarketVacancies(lambda p: [no_sal_row], 'KZ', now=lambda: now))
    no_sal_vac = _rpc(client, 'tools/call', {'name': 'search_vacancies', 'arguments': {'salary_only': 'false'}}).json()['result']
    assert no_sal_vac['isError'] is False and no_sal_vac['structuredContent']['total'] == 1
    sal_only = _rpc(client, 'tools/call', {'name': 'search_vacancies', 'arguments': {'salary_only': 'true'}}).json()['result']
    assert sal_only['isError'] is False and sal_only['structuredContent']['total'] == 0
    bad_bool = _rpc(client, 'tools/call', {'name': 'search_vacancies', 'arguments': {'salary_only': 'maybe'}}).json()['result']
    assert bad_bool['isError'] is True


def test_mcp_get_vacancy_searches_both_markets_when_country_omitted(client, mcp_market_data, monkeypatch):
    from application.mcp_tools import execute_tool
    from application.market_vacancies import MarketVacancies
    from application.market_history import MarketHistory

    now = mcp_market_data
    ru_row = {
        'source': 'hh', 'source_id': 'ru-999', 'title': 'Backend Developer', 'company': 'RuCorp',
        'url': 'https://hh.ru/vacancy/999', 'profession': 'Backend Developer', 'skills': ['python'],
        'location_country': 'RU', 'is_remote': False, 'worldwide': False, 'eligible_countries': ['RU'],
        'published_at': now, 'first_seen_at': now, 'last_seen_at': now,
    }
    kz_mv = MarketVacancies(lambda p: [], 'KZ', now=lambda: now)
    ru_mv = MarketVacancies(lambda p: [ru_row] if p in (None, 'Backend Developer') else [], 'RU', now=lambda: now)
    found = execute_tool(
        'get_vacancy',
        {'id': 'hh:ru-999'},
        get_history=lambda c: MarketHistory(lambda p, s: ([], [], {'open': 0}), lambda: now.date(), country=c),
        get_postings=lambda c: ru_mv if c == 'RU' else kz_mv,
        now_fn=lambda: now,
    )
    assert found['id'] == 'hh:ru-999' and found['country'] == 'RU' and found['source'] == 'hh.ru'

    with pytest.raises(ValueError, match='not found in KZ market'):
        execute_tool(
            'get_vacancy',
            {'id': 'hh:ru-999', 'country': 'KZ'},
            get_history=lambda c: MarketHistory(lambda p, s: ([], [], {'open': 0}), lambda: now.date(), country=c),
            get_postings=lambda c: ru_mv if c == 'RU' else kz_mv,
            now_fn=lambda: now,
        )

