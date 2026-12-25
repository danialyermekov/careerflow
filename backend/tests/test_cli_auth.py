from datetime import timedelta

import pytest
import sqlalchemy as sa
from fastapi import HTTPException

from api import auth
from application import cli_auth
from conftest import TEST_PROFILE
from infrastructure import account_store, database
from test_public_beta import A, B


@pytest.fixture
def web_identities(monkeypatch):
    def verify(token):
        if token not in {A, B}:
            raise HTTPException(401, 'Invalid or expired access token.')
        return {'id': token, 'display_name': 'Danial' if token == A else 'Other user'}

    monkeypatch.setattr(auth, 'verify_access_token', verify)
    return {'Authorization': f'Bearer {A}'}, {'Authorization': f'Bearer {B}'}


def _issue_cli_token(client, web_headers, device_name='Workstation (Windows)'):
    started = client.post('/cli/auth/start', json={'device_name': device_name})
    assert started.status_code == 200
    body = started.json()
    assert body['user_code'] and '-' in body['user_code']
    assert body['verification_uri_complete'].endswith(f"/cli?code={body['user_code']}")
    assert body['interval'] >= 5

    # Pending before approval
    assert client.post('/cli/auth/poll', json={'device_code': body['device_code']}).json() == {'status': 'pending'}

    # Web user inspects and approves
    info = client.get(f"/cli/auth/code/{body['user_code']}", headers=web_headers)
    assert info.status_code == 200
    assert info.json()['device_name'] == device_name
    assert info.json()['status'] == 'pending'

    approved = client.post('/cli/auth/approve', json={'user_code': body['user_code']}, headers=web_headers)
    assert approved.status_code == 200 and approved.json() == {'approved': True}

    # Poll mints the token once, then refuses replay
    polled = client.post('/cli/auth/poll', json={'device_code': body['device_code']})
    assert polled.status_code == 200
    result = polled.json()
    assert result['status'] == 'approved'
    assert result['token'].startswith(cli_auth.TOKEN_PREFIX)
    assert client.post('/cli/auth/poll', json={'device_code': body['device_code']}).json() == {'status': 'expired'}

    # Only hashes are stored in the database
    with database.get_connection() as conn:
        device_row = conn.execute(
            sa.select(cli_auth.cli_device_codes).where(cli_auth.cli_device_codes.c.user_code == body['user_code'])
        ).mappings().first()
        token_row = conn.execute(
            sa.select(cli_auth.cli_tokens).where(cli_auth.cli_tokens.c.id == result['token_id'])
        ).mappings().first()
    assert device_row is not None and device_row['device_code_hash'] != body['device_code']
    assert device_row['device_code_hash'] == cli_auth.hash_secret(body['device_code'])
    assert token_row is not None and token_row['token_hash'] != result['token']
    assert token_row['token_hash'] == cli_auth.hash_secret(result['token'])

    return result['token'], result['token_id']


def test_device_flow_and_cli_token_access_across_private_endpoints(client, web_identities):
    a_web, b_web = web_identities
    raw_token, token_id = _issue_cli_token(client, a_web)
    cli_headers = {'Authorization': f'Bearer {raw_token}'}

    # Account endpoint resolves the exact same user
    acct = client.get('/account', headers=cli_headers)
    assert acct.status_code == 200
    assert acct.json() == {'id': A, 'display_name': 'Danial', 'deletion_pending': False}

    # Applications tracker works identically
    created = client.post('/applications', json={'title': 'Data Scientist', 'company': 'Kaspi'}, headers=cli_headers)
    assert created.status_code == 201
    app_id = created.json()['id']
    listed = client.get('/applications', headers=a_web).json()['items']
    assert len(listed) == 1 and listed[0]['id'] == app_id
    updated = client.patch(f'/applications/{app_id}', json={'status': 'interview', 'note': 'HR call'}, headers=cli_headers)
    assert updated.status_code == 200 and updated.json()['status'] == 'interview'

    # Recommendations, history, and roadmap progress persist for the same user
    rec = client.post('/recommend', json=TEST_PROFILE, headers=cli_headers)
    assert rec.status_code == 200 and rec.json()['persistent'] is True
    session_id = rec.json()['session_id']
    hist = client.get('/recommendation/history', headers=cli_headers).json()['items']
    assert len(hist) == 1 and hist[0]['id'] == session_id
    prog = client.put(
        f'/recommendation/{session_id}/progress',
        json={'doneSkills': ['libraries::pytorch'], 'categoryOrder': ['libraries'], 'skillOrders': {}},
        headers=cli_headers,
    )
    assert prog.status_code == 200 and prog.json()['saved'] is True

    # Telegram link status works with CLI token
    tg = client.get('/telegram/link', headers=cli_headers)
    assert tg.status_code == 200 and tg.json()['linked'] is False

    # AI chat endpoint works with CLI token + own LLM key headers
    chat = client.post(
        '/chat',
        json={'session_id': session_id, 'history': [], 'message': 'What skill next?'},
        headers={**cli_headers, 'X-LLM-Provider': 'gemini', 'X-LLM-API-Key': 'test-key-1234'},
    )
    assert chat.status_code == 200 and 'Mock advisor response' in chat.json()['response']

    # CLI token cannot approve or deny another device code
    second = client.post('/cli/auth/start', json={'device_name': 'Other'}).json()
    assert client.post('/cli/auth/approve', json={'user_code': second['user_code']}, headers=cli_headers).status_code == 403
    assert client.post('/cli/auth/deny', json={'user_code': second['user_code']}, headers=cli_headers).status_code == 403

    # Device list & cross-user revocation protection
    devices = client.get('/cli/auth/tokens', headers=a_web).json()['items']
    assert len(devices) == 1 and devices[0]['id'] == token_id
    assert 'token_hash' not in devices[0] and 'token' not in devices[0]
    assert client.delete(f'/cli/auth/tokens/{token_id}', headers=b_web).status_code == 404

    # Logout revokes the token immediately
    out = client.post('/cli/auth/logout', headers=cli_headers)
    assert out.status_code == 200 and out.json() == {'revoked': True}
    assert client.get('/account', headers=cli_headers).status_code == 401
    assert client.get('/cli/auth/tokens', headers=a_web).json()['items'] == []


def test_deny_and_expiry_and_account_revocation(client, web_identities):
    a_web, _ = web_identities

    # Deny flow
    started = client.post('/cli/auth/start', json={'device_name': 'Laptop'}).json()
    denied = client.post('/cli/auth/deny', json={'user_code': started['user_code']}, headers=a_web)
    assert denied.status_code == 200 and denied.json() == {'denied': True}
    assert client.post('/cli/auth/poll', json={'device_code': started['device_code']}).json() == {'status': 'denied'}
    assert client.post('/cli/auth/approve', json={'user_code': started['user_code']}, headers=a_web).status_code == 409

    # Expired device code cannot be approved
    exp = client.post('/cli/auth/start', json={'device_name': 'Old'}).json()
    with database.get_connection() as conn:
        conn.execute(
            cli_auth.cli_device_codes.update()
            .where(cli_auth.cli_device_codes.c.user_code == exp['user_code'])
            .values(expires_at=database.now() - timedelta(minutes=1))
        )
    assert client.post('/cli/auth/approve', json={'user_code': exp['user_code']}, headers=a_web).status_code == 410
    assert client.post('/cli/auth/poll', json={'device_code': exp['device_code']}).json() == {'status': 'expired'}

    # Revoking from Account page invalidates the CLI token
    raw_token, token_id = _issue_cli_token(client, a_web, device_name='MacBook')
    cli_headers = {'Authorization': f'Bearer {raw_token}'}
    assert client.delete(f'/cli/auth/tokens/{token_id}', headers=a_web).json() == {'revoked': True}
    assert client.get('/account', headers=cli_headers).status_code == 401

    # Expired CLI token is rejected
    raw2, token_id2 = _issue_cli_token(client, a_web, device_name='Desktop')
    with database.get_connection() as conn:
        conn.execute(
            cli_auth.cli_tokens.update()
            .where(cli_auth.cli_tokens.c.id == token_id2)
            .values(expires_at=database.now() - timedelta(seconds=10))
        )
    assert client.get('/account', headers={'Authorization': f'Bearer {raw2}'}).status_code == 401
    assert client.get('/cli/auth/tokens', headers=a_web).json()['items'] == []


def test_deleting_account_cascades_cli_tokens(client, web_identities):
    a_web, _ = web_identities
    _issue_cli_token(client, a_web)
    account_store.delete_application_user(A)
    with database.get_connection() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(cli_auth.cli_tokens)) == 0


def test_cli_token_cannot_delete_the_account_or_disconnect_devices(client, web_identities):
    a_web, _ = web_identities
    raw_token, token_id = _issue_cli_token(client, a_web)
    cli_headers = {'Authorization': f'Bearer {raw_token}'}
    assert client.delete('/account', headers=cli_headers).status_code == 403
    assert client.delete(f'/cli/auth/tokens/{token_id}', headers=cli_headers).status_code == 403
    # The account and the device are intact, and the CLI can still sign itself out.
    assert client.get('/account', headers=cli_headers).status_code == 200
    assert client.post('/cli/auth/logout', headers=cli_headers).status_code == 200
    assert client.get('/account', headers=cli_headers).status_code == 401
