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
