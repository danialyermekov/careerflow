"""Anonymous usage events: allowed names only, hashed visitor ids, rate limits, never breaking a request."""
from concurrent.futures import Future
from datetime import datetime, timedelta, timezone

from api.routes import usage as usage_routes
from application import usage
from infrastructure import community_store, database

NOW = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)


class InlineExecutor:
    def submit(self, fn, *args):
        future = Future()
        future.set_result(fn(*args))
        return future


def make_tracker(written, clock=None):
    return usage.Tracker(written.extend, lambda: NOW, clock or (lambda: 0.0), executor=InlineExecutor())  # type: ignore[arg-type]


def test_visitor_id_is_a_short_hash_and_needs_an_identity():
    guest = usage.visitor_id(None, 'a' * 64)
    assert guest is not None and len(guest) == 16 and 'a' * 8 not in guest
    assert usage.visitor_id({'id': 'u1'}, 'a' * 64) != guest
    assert usage.visitor_id(None, None) is None
    assert usage.visitor_id(None, 'short') is None
    assert usage.visitor_id(None, 'b' * 63 + '!') is None


def test_only_allowed_events_and_safe_fields_are_kept():
    written: list[dict] = []
    tracker = make_tracker(written)
    assert tracker.track('v1', 'page_view', 'results', 'Data Analyst')
    assert tracker.track('v1', 'page_view', 'javascript:alert(1)', '<script>')
    assert not tracker.track('v1', 'password_typed')
    assert not tracker.track(None, 'page_view')
    assert [(row['name'], row['page'], row['detail']) for row in written] == [
        ('page_view', 'results', 'Data Analyst'), ('page_view', 'other', None)]
    assert written[0]['visitor'] == 'v1' and written[0]['created_at'] == NOW


def test_rate_limits_per_visitor_and_recovers_after_the_window():
    written: list[dict] = []
    now = [0.0]
    tracker = make_tracker(written, clock=lambda: now[0])
    accepted = sum(tracker.track('v1', 'page_view') for _ in range(usage.RATE_LIMIT + 5))
    assert accepted == usage.RATE_LIMIT
    assert tracker.track('v2', 'page_view')
    now[0] = usage.RATE_WINDOW + 1
    assert tracker.track('v1', 'page_view')


def test_a_failing_database_does_not_raise():
    def broken(rows):
        raise RuntimeError('table missing')
    tracker = usage.Tracker(broken, lambda: NOW, executor=InlineExecutor())  # type: ignore[arg-type]
    assert tracker.track('v1', 'page_view')


def test_endpoint_stores_client_events_but_not_server_ones(client, isolated_db, monkeypatch):
    tracker = usage.Tracker(community_store.insert_usage_events, database.now, executor=InlineExecutor())  # type: ignore[arg-type]
    monkeypatch.setattr(usage_routes, 'tracker', tracker)
    assert client.post('/events', json={'name': 'page_view', 'page': 'market'}).status_code == 204
    assert client.post('/events', json={'name': 'recommendation', 'detail': 'Fake'}).status_code == 204
    assert client.post('/events', json={'name': 'nope'}).status_code == 204
    assert client.post('/events', json={'name': 'page_view'}, headers={'X-Guest-Token': ''}).status_code == 204
    assert client.post('/events', json={'name': 'x' * 41}).status_code == 422
    rows = community_store.list_usage_events(database.now() - timedelta(minutes=5))
    assert [(row['name'], row['page']) for row in rows] == [('page_view', 'market')]


def test_recommendation_is_recorded_by_the_server(client, isolated_db, monkeypatch):
    tracker = usage.Tracker(community_store.insert_usage_events, database.now, executor=InlineExecutor())  # type: ignore[arg-type]
    monkeypatch.setattr(usage_routes, 'tracker', tracker)
    response = client.post('/recommend', json={'skills': ['Python', 'SQL'], 'lang': 'en'})
    assert response.status_code == 200, response.text
    rows = community_store.list_usage_events(database.now() - timedelta(minutes=5))
    assert [(row['name'], row['detail']) for row in rows] == [('recommendation', response.json()['top_profession'])]


def test_funnel_counts_unique_visitors_per_step():
    rows = [{'name': 'page_view', 'visitor': visitor, 'page': 'landing', 'detail': None} for visitor in 'abc']
    rows += [{'name': 'page_view', 'visitor': 'a', 'page': 'results', 'detail': None},
             {'name': 'recommendation', 'visitor': 'a', 'page': None, 'detail': 'QA Engineer'},
             {'name': 'recommendation', 'visitor': 'a', 'page': None, 'detail': 'QA Engineer'}]
    result = usage.funnel(rows)
    steps = dict(result['steps'])
    assert (steps['page_view'], steps['recommendation'], steps['form_started']) == (3, 1, 0)
    assert result['pages'] == [('landing', 3), ('results', 1)]
    assert result['details']['recommendation'] == [('QA Engineer', 2)]


def test_purge_removes_old_events(isolated_db):
    community_store.insert_usage_events([
        {'name': 'page_view', 'visitor': 'v', 'page': None, 'detail': None, 'created_at': NOW - timedelta(days=200)},
        {'name': 'page_view', 'visitor': 'v', 'page': None, 'detail': None, 'created_at': NOW}])
    with isolated_db.begin() as connection:
        assert community_store.purge_usage_events(NOW - usage.RETENTION, connection) == 1
    assert len(community_store.list_usage_events(NOW - timedelta(days=365))) == 1


def test_browser_code_counts_one_visitor_across_tabs():
    browser = 'c' * 32
    assert usage.visitor_id(None, 'a' * 64, browser) == usage.visitor_id(None, 'b' * 64, browser)
    assert usage.visitor_id(None, 'a' * 64, 'bad!') == usage.visitor_id(None, 'a' * 64)
    assert usage.visitor_id({'id': 'u1'}, None, browser) == usage.visitor_id({'id': 'u1'}, None)


def test_local_requests_and_the_demo_are_not_counted_as_recommendations(client, isolated_db, monkeypatch):
    tracker = usage.Tracker(community_store.insert_usage_events, database.now, executor=InlineExecutor())  # type: ignore[arg-type]
    monkeypatch.setattr(usage_routes, 'tracker', tracker)
    body = {'skills': ['Python', 'SQL'], 'lang': 'en'}
    assert client.post('/recommend', json=body, headers={'Origin': 'http://localhost:3000'}).status_code == 200
    assert client.post('/recommend', json=body, headers={'X-Demo-Session': 'true'}).status_code == 200
    rows = community_store.list_usage_events(database.now() - timedelta(minutes=5))
    assert [row['name'] for row in rows] == ['demo_opened']


def test_funnel_leaves_out_visitors_without_a_page_view():
    rows = [{'name': 'page_view', 'visitor': 'a', 'page': 'landing', 'detail': None},
            {'name': 'recommendation', 'visitor': 'a', 'page': None, 'detail': 'QA Engineer'},
            {'name': 'recommendation', 'visitor': 'script', 'page': None, 'detail': 'Data Analyst'}]
    result = usage.funnel(rows)
    assert dict(result['steps'])['recommendation'] == 1 and result['excluded'] == 1
    assert result['details']['recommendation'] == [('QA Engineer', 1)]


def test_usage_report_has_only_aggregates_and_no_visitor_ids(isolated_db, monkeypatch):
    import usage_report

    monkeypatch.setattr(database, 'now', lambda: NOW)
    community_store.insert_usage_events([
        {'name': 'page_view', 'visitor': 'secret_visitor_01', 'page': 'juniors', 'detail': None, 'created_at': NOW},
        {'name': 'recommendation', 'visitor': 'secret_visitor_01', 'page': None, 'detail': 'Data Analyst', 'created_at': NOW},
    ])
    text = usage_report.report(7)
    assert 'Last 7 days' in text and 'juniors 1' in text and 'Data Analyst 1' in text
    assert 'secret_visitor_01' not in text


def test_usage_report_telegram_exits_zero_without_secrets(monkeypatch, capsys):
    from types import SimpleNamespace
    from pydantic import SecretStr
    import usage_report

    monkeypatch.setattr(usage_report, 'get_settings', lambda: SimpleNamespace(
        telegram_bot_token=SecretStr('123:token'), telegram_admin_chat_id=SecretStr('')))
    assert usage_report.main(['--telegram']) == 0
    assert 'nothing to do' in capsys.readouterr().out

    monkeypatch.setattr(usage_report, 'get_settings', lambda: SimpleNamespace(
        telegram_bot_token=SecretStr(''), telegram_admin_chat_id=SecretStr('999')))
    assert usage_report.main(['--telegram']) == 0


def test_usage_report_telegram_sends_aggregates_and_handles_errors(isolated_db, monkeypatch, capsys):
    import json
    import httpx
    import usage_report

    monkeypatch.setattr(database, 'now', lambda: NOW)
    community_store.insert_usage_events([
        {'name': 'page_view', 'visitor': 'hash_abc123456789', 'page': 'market', 'detail': None, 'created_at': NOW},
    ])
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={'ok': True})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert usage_report.send_telegram(7, '123:tok', '5551234', client=client) == 0
    assert len(sent) == 1 and sent[0]['chat_id'] == 5551234
    assert 'market 1' in sent[0]['text'] and 'hash_abc123456789' not in sent[0]['text']

    failing = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(500, json={'ok': False})))
    assert usage_report.send_telegram(7, '123:tok', '5551234', client=failing) == 1
    out = capsys.readouterr().out
    assert '123:tok' not in out and '5551234' not in out


def test_reported_broken_course_links_are_kept_and_listed_first(isolated_db, monkeypatch):
    import usage_report

    written: list = []
    assert make_tracker(written).track('v1', 'course_broken', 'results', 'stepik.org/course/123/promo')
    assert written[0]['detail'] == 'stepik.org/course/123/promo'
    monkeypatch.setattr(database, 'now', lambda: NOW)
    community_store.insert_usage_events([
        {'name': 'page_view', 'visitor': 'visitor_a', 'page': 'results', 'detail': None, 'created_at': NOW},
        {'name': 'recommendation', 'visitor': 'visitor_a', 'page': None, 'detail': 'Data Analyst', 'created_at': NOW},
        {'name': 'course_broken', 'visitor': 'visitor_a', 'page': 'results', 'detail': 'stepik.org/course/123/promo', 'created_at': NOW},
    ])
    text = usage_report.report(7)
    assert text.index('course_broken: stepik.org/course/123/promo 1') < text.index('recommendation: Data Analyst')


def test_tracker_sweeps_expired_visitors():
    from datetime import datetime

    t = [0.0]
    tr = usage.Tracker(lambda rows: None, datetime.now, clock=lambda: t[0])
    for i in range(15_000):
        t[0] += 1.0
        tr.track(str(i), 'page_view', 'landing')
    assert len(tr._recent) <= int(usage.RATE_WINDOW) + 10

