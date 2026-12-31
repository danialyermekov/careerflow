"""Read-only market data: a shared cache header and a per-address request limit (core.security)."""
from api.routes import vacancies
from api.routes.site import MARKET_CACHE
from core import security


def use_rows(monkeypatch, rows=()):
    monkeypatch.setattr(vacancies.market_vacancies, 'load', lambda profession: list(rows))
    monkeypatch.setattr(vacancies.market_vacancies, '_cache', {})


def test_market_data_may_be_cached_but_account_data_is_not(client, monkeypatch):
    use_rows(monkeypatch)
    response = client.get('/market/professions')
    assert response.status_code == 200
    assert response.headers['cache-control'] == MARKET_CACHE
    assert client.get('/market/professions', headers={'Authorization': 'Bearer x'}).headers['cache-control'] == 'no-store'
    assert client.get('/market/history', params={'days': 'many'}).headers['cache-control'] == 'no-store'
    assert client.get('/health').headers['cache-control'] == 'no-store'


def test_market_reads_are_limited_per_address(client, monkeypatch):
    use_rows(monkeypatch)
    security.buckets.clear()
    monkeypatch.setattr(security, 'MARKET_READ_LIMIT', 3)
    assert [client.get('/market/professions').status_code for _ in range(3)] == [200, 200, 200]
    blocked = client.get('/market/vacancies')
    assert blocked.status_code == 429 and blocked.headers['retry-after'] == '60'
    assert client.get('/health').status_code == 200
    security.buckets.clear()
    assert client.get('/market/professions').status_code == 200


def test_market_read_limit_leaves_room_for_a_full_cli_compare():
    # `careerflow compare` of every tracked profession sends juniors + history and salaries per profession.
    from ingestion.classify import PROFESSION_RULES
    assert security.MARKET_READ_LIMIT >= 4 * (1 + 2 * len(PROFESSION_RULES))


def test_an_address_cannot_make_new_buckets_with_made_up_paths(client):
    security.buckets.clear()
    for number in range(30):
        client.post(f'/made-up-{number}/x')
    client.patch('/account/searches/x', json={})
    assert {group for _, group in security.buckets} == {'other', 'account'}
    security.buckets.clear()


def test_forwarded_for_does_not_choose_the_visitor_address(client, monkeypatch):
    # Render and Cloudflare append to X-Forwarded-For; only CF-Connecting-IP is written by Cloudflare itself.
    use_rows(monkeypatch)
    security.buckets.clear()
    headers = {'CF-Connecting-IP': '203.0.113.9', 'X-Forwarded-For': '1.2.3.4, 203.0.113.9'}
    assert client.get('/market/professions', headers=headers).status_code == 200
    assert {address for address, _ in security.buckets} == {'203.0.113.9'}
    security.buckets.clear()


def test_rate_limiter_sweeps_periodically_and_preserves_bucket_cap(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(security, 'monotonic', lambda: now[0])
    monkeypatch.setattr(security, 'MAX_BUCKETS', 3)
    monkeypatch.setattr(security, 'SWEEP_INTERVAL', 5.0)
    security.buckets.clear()
    security._last_sweep = 0.0

    # Fill to cap
    assert security._allowed(('ip-1', 'market-read'), 10) is True
    assert security._allowed(('ip-2', 'market-read'), 10) is True
    assert security._allowed(('ip-3', 'market-read'), 10) is True
    # Existing key still works within its own limit and becomes the most recently used one
    assert security._allowed(('ip-1', 'market-read'), 10) is True
    # 4th distinct key at cap replaces the least recently used one: a full table never locks new visitors out
    assert security._allowed(('ip-4', 'market-read'), 10) is True
    assert [ip for ip, _ in security.buckets] == ['ip-3', 'ip-1', 'ip-4']

    # Normal periodic sweep removes stale keys once SWEEP_INTERVAL passes
    now[0] = 225.0
    assert security._allowed(('ip-5', 'market-read'), 10) is True
    assert list(security.buckets.keys()) == [('ip-5', 'market-read')]
    security.buckets.clear()


def test_market_history_has_stricter_per_address_limit(client, monkeypatch):
    from application.market_history import MarketHistory
    from datetime import date

    monkeypatch.setattr(vacancies, 'market_history', MarketHistory(
        lambda p, s: ([], [], {'open': 0, 'country': 0, 'remote': 0, 'sources': {}}),
        lambda: date(2026, 12, 16),
    ))
    security.buckets.clear()
    monkeypatch.setattr(security, 'MARKET_HISTORY_LIMIT', 2)
    monkeypatch.setattr(security, 'MARKET_READ_LIMIT', 100)
    assert client.get('/market/history').status_code == 200
    assert client.get('/market/skills/history').status_code == 200
    blocked = client.get('/market/history')
    assert blocked.status_code == 429 and blocked.headers['retry-after'] == '60'
    use_rows(monkeypatch)
    assert client.get('/market/professions').status_code == 200
    security.buckets.clear()


