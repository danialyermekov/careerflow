"""Anonymous usage events: allowed names only, hashed visitor ids, rate limits, never breaking a request."""
from concurrent.futures import Future
from datetime import datetime, timedelta, timezone

from api.routes import usage as usage_routes
from application import usage
from infrastructure import database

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
    tracker = usage.Tracker(database.insert_usage_events, database.now, executor=InlineExecutor())  # type: ignore[arg-type]
    monkeypatch.setattr(usage_routes, 'tracker', tracker)
    assert client.post('/events', json={'name': 'page_view', 'page': 'market'}).status_code == 204
    assert client.post('/events', json={'name': 'recommendation', 'detail': 'Fake'}).status_code == 204
    assert client.post('/events', json={'name': 'nope'}).status_code == 204
    assert client.post('/events', json={'name': 'page_view'}, headers={'X-Guest-Token': ''}).status_code == 204
    assert client.post('/events', json={'name': 'x' * 41}).status_code == 422
    rows = database.list_usage_events(database.now() - timedelta(minutes=5))
    assert [(row['name'], row['page']) for row in rows] == [('page_view', 'market')]


def test_recommendation_is_recorded_by_the_server(client, isolated_db, monkeypatch):
    tracker = usage.Tracker(database.insert_usage_events, database.now, executor=InlineExecutor())  # type: ignore[arg-type]
    monkeypatch.setattr(usage_routes, 'tracker', tracker)
    response = client.post('/recommend', json={'skills': ['Python', 'SQL'], 'lang': 'en'})
    assert response.status_code == 200, response.text
    rows = database.list_usage_events(database.now() - timedelta(minutes=5))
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
    database.insert_usage_events([
        {'name': 'page_view', 'visitor': 'v', 'page': None, 'detail': None, 'created_at': NOW - timedelta(days=200)},
        {'name': 'page_view', 'visitor': 'v', 'page': None, 'detail': None, 'created_at': NOW}])
    with isolated_db.begin() as connection:
        assert database.purge_usage_events(NOW - usage.RETENTION, connection) == 1
    assert len(database.list_usage_events(NOW - timedelta(days=365))) == 1


def test_browser_code_counts_one_visitor_across_tabs():
    browser = 'c' * 32
    assert usage.visitor_id(None, 'a' * 64, browser) == usage.visitor_id(None, 'b' * 64, browser)
    assert usage.visitor_id(None, 'a' * 64, 'bad!') == usage.visitor_id(None, 'a' * 64)
    assert usage.visitor_id({'id': 'u1'}, None, browser) == usage.visitor_id({'id': 'u1'}, None)


def test_local_requests_and_the_demo_are_not_counted_as_recommendations(client, isolated_db, monkeypatch):
    tracker = usage.Tracker(database.insert_usage_events, database.now, executor=InlineExecutor())  # type: ignore[arg-type]
    monkeypatch.setattr(usage_routes, 'tracker', tracker)
    body = {'skills': ['Python', 'SQL'], 'lang': 'en'}
    assert client.post('/recommend', json=body, headers={'Origin': 'http://localhost:3000'}).status_code == 200
    assert client.post('/recommend', json=body, headers={'X-Demo-Session': 'true'}).status_code == 200
    rows = database.list_usage_events(database.now() - timedelta(minutes=5))
    assert [row['name'] for row in rows] == ['demo_opened']


def test_funnel_leaves_out_visitors_without_a_page_view():
    rows = [{'name': 'page_view', 'visitor': 'a', 'page': 'landing', 'detail': None},
            {'name': 'recommendation', 'visitor': 'a', 'page': None, 'detail': 'QA Engineer'},
            {'name': 'recommendation', 'visitor': 'script', 'page': None, 'detail': 'Data Analyst'}]
    result = usage.funnel(rows)
    assert dict(result['steps'])['recommendation'] == 1 and result['excluded'] == 1
    assert result['details']['recommendation'] == [('QA Engineer', 1)]
