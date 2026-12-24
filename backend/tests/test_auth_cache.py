"""Tests for Supabase auth client reuse and bounded hashed token verification cache."""
import base64
import json
from unittest.mock import Mock

import httpx
import pytest
import sqlalchemy as sa
from fastapi import HTTPException

from api import auth
from infrastructure import account_store, database, tables

USER_ID = '11111111-1111-4111-8111-111111111111'


def _make_jwt(exp: int) -> str:
    header = base64.urlsafe_b64encode(json.dumps({'alg': 'HS256'}).encode()).decode().rstrip('=')
    payload = base64.urlsafe_b64encode(json.dumps({'sub': USER_ID, 'exp': exp}).encode()).decode().rstrip('=')
    return f'{header}.{payload}.sig'


def _configure_auth(monkeypatch, transport):
    auth.clear_token_cache()
    factory = Mock(return_value=transport)
    monkeypatch.setattr(auth.httpx, 'Client', factory)
    monkeypatch.setattr(auth, 'SUPABASE_URL', 'https://test.supabase.co')
    monkeypatch.setattr(auth, 'SUPABASE_PUBLISHABLE_KEY', 'public-key')
    return factory


def test_reuses_http_client_and_caches_verified_token_by_hash(monkeypatch):
    mono = [1000.0]
    monkeypatch.setattr(auth.time, 'monotonic', lambda: mono[0])
    transport = Mock()
    transport.get.return_value = httpx.Response(200, json={'id': USER_ID, 'user_metadata': {'name': 'Danial'}})
    factory = _configure_auth(monkeypatch, transport)

    u1 = auth.verify_access_token('secret-raw-token')
    u2 = auth.verify_access_token('secret-raw-token')
    assert u1 == u2 == {'id': USER_ID, 'display_name': 'Danial'}
    assert u1 is not u2  # shallow copy protects cached dict
    assert transport.get.call_count == 1
    assert factory.call_count == 1
    assert all(isinstance(k, bytes) and b'secret-raw-token' not in k for k in auth._token_cache)

    # Distinct token reuses the same httpx.Client
    auth.verify_access_token('another-token')
    assert transport.get.call_count == 2
    assert factory.call_count == 1

    # After 60s TTL, token is re-verified
    mono[0] = 1061.0
    auth.verify_access_token('secret-raw-token')
    assert transport.get.call_count == 3


def test_cache_ttl_never_exceeds_jwt_exp(monkeypatch):
    mono = [500.0]
    wall = [2000.0]
    monkeypatch.setattr(auth.time, 'monotonic', lambda: mono[0])
    monkeypatch.setattr(auth.time, 'time', lambda: wall[0])
    transport = Mock()
    transport.get.return_value = httpx.Response(200, json={'id': USER_ID, 'user_metadata': {'name': 'Short'}})
    _configure_auth(monkeypatch, transport)

    token = _make_jwt(exp=2010)  # only 10 seconds remaining
    assert auth.verify_access_token(token)['id'] == USER_ID
    assert transport.get.call_count == 1

    mono[0] = 505.0
    assert auth.verify_access_token(token)['id'] == USER_ID
    assert transport.get.call_count == 1

    mono[0] = 511.0  # past JWT exp even though < 60s
    assert auth.verify_access_token(token)['id'] == USER_ID
    assert transport.get.call_count == 2


def test_errors_are_never_cached(monkeypatch):
    transport = Mock()
    transport.get.side_effect = [
        httpx.Response(401),
        httpx.Response(503),
        httpx.ConnectError('boom'),
        httpx.Response(200, json={'id': USER_ID, 'user_metadata': {'name': 'Recovered'}}),
    ]
    _configure_auth(monkeypatch, transport)

    for expected_status in (401, 503, 503):
        with pytest.raises(HTTPException) as exc:
            auth.verify_access_token('flaky-token')
        assert exc.value.status_code == expected_status

    assert auth.verify_access_token('flaky-token') == {'id': USER_ID, 'display_name': 'Recovered'}
    assert transport.get.call_count == 4


def test_token_cache_respects_max_size(monkeypatch):
    monkeypatch.setattr(auth, 'TOKEN_CACHE_MAX_SIZE', 3)
    transport = Mock()
    transport.get.return_value = httpx.Response(200, json={'id': USER_ID, 'user_metadata': {'name': 'User'}})
    _configure_auth(monkeypatch, transport)

    for i in range(6):
        auth.verify_access_token(f'tok-{i}')
    assert len(auth._token_cache) == 3


def test_is_deleting_is_checked_on_every_request_even_on_cache_hit(client, monkeypatch):
    transport = Mock()
    transport.get.return_value = httpx.Response(200, json={'id': USER_ID, 'user_metadata': {'name': 'User'}})
    _configure_auth(monkeypatch, transport)

    # First authenticated request populates the cache
    resp1 = client.get('/recommendation/history', headers={'Authorization': 'Bearer cached-tok'})
    assert resp1.status_code == 200
    assert transport.get.call_count == 1

    # Mark account as deleting; next request hits token cache but MUST still be blocked with 403
    account_store.begin_account_deletion(USER_ID)
    resp2 = client.get('/recommendation/history', headers={'Authorization': 'Bearer cached-tok'})
    assert resp2.status_code == 403
    assert transport.get.call_count == 1


def test_a_known_user_is_read_but_not_written_again(client, isolated_db, monkeypatch):
    transport = Mock()
    transport.get.return_value = httpx.Response(200, json={'id': USER_ID, 'user_metadata': {'name': 'User'}})
    _configure_auth(monkeypatch, transport)
    statements = []
    sa.event.listen(isolated_db, 'before_cursor_execute', lambda _c, _cur, statement, *_: statement.startswith('BEGIN') or statements.append(statement))
    headers = {'Authorization': 'Bearer known-tok'}
    assert client.get('/recommendation/history', headers=headers).status_code == 200
    assert sum(statement.startswith('INSERT INTO') and 'users' in statement for statement in statements) == 1
    statements.clear()
    assert client.get('/recommendation/history', headers=headers).status_code == 200
    assert len(statements) == 2, statements
    assert not any(statement.startswith('INSERT') for statement in statements)  # the user, the list
    # A new name is stored.
    account_store.ensure_user({'id': USER_ID, 'display_name': 'Renamed'})
    with database.get_connection() as conn:
        assert conn.scalar(sa.select(tables.users.c.display_name)) == 'Renamed'
