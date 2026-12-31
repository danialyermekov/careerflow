from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4
import os

import pytest
import sqlalchemy as sa
from fastapi import HTTPException, Response
from core.errors import ServiceError
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from api import auth
from infrastructure import account_store, database as db, market_store, tables
import main
from conftest import TEST_PROFILE
from application import ai_trial
from infrastructure.llm import GeminiProvider


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    monkeypatch.setenv('GEMINI_DEMO_ENABLED', 'true')
    monkeypatch.setenv('GEMINI_DEMO_API_KEY', 'server-only-test-secret')
    monkeypatch.delenv('API_KEY', raising=False)
    monkeypatch.setenv('GEMINI_DEMO_MODEL', 'gemini-3.5-flash-lite')
    monkeypatch.setenv('GEMINI_DEMO_FREE_MESSAGES', '3')
    monkeypatch.setenv('GEMINI_DEMO_GLOBAL_DAILY_LIMIT', '100')


@pytest.fixture
def provider(monkeypatch):
    provider = Mock(return_value=('Learn SQL first.', []))
    monkeypatch.setattr(GeminiProvider, 'chat_preview', provider)
    return provider


def payload(session):
    return {'session_id': session, 'message': 'Which skill should I learn first?', 'history': [], 'consent': True}


@pytest.mark.parametrize('headers', [{}, {'X-Demo-Session': 'true'}, {'Authorization': 'Basic fake'}])
def test_guest_preview_requires_sign_in_without_spending_budget(client, recommendation_response, provider, headers):
    client.cookies.set('careerflow_ai_trial', 'a' * 64)
    for _ in range(2):
        status = client.get('/ai/preview', headers=headers)
        response = client.post('/ai/preview', json=payload(recommendation_response['session_id']), headers=headers)
        assert status.status_code == response.status_code == 401
        assert 'set-cookie' not in status.headers
        client.cookies.clear()
    assert not provider.called
    with db.get_connection() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(tables.ai_trial_usage)) == 0
        assert conn.scalar(sa.select(sa.func.count()).select_from(tables.ai_trial_budget)) == 0


def test_invalid_token_never_calls_preview_provider(client, recommendation_response, provider, monkeypatch):
    def reject(token):
        raise HTTPException(401, 'Invalid or expired access token.')
    monkeypatch.setattr(auth, 'verify_access_token', reject)
    headers = {'Authorization': 'Bearer expired'}
    assert client.get('/ai/preview', headers=headers).status_code == 401
    assert client.post('/ai/preview', json=payload(recommendation_response['session_id']), headers=headers).status_code == 401
    assert not provider.called


@pytest.fixture
def signed_in(client, monkeypatch):
    user = str(uuid4())
    monkeypatch.setattr(auth, 'verify_access_token', lambda token: {'id': user, 'display_name': 'Owner'})
    client.headers.update({'Authorization': 'Bearer verified', 'X-Demo-Session': 'true'})
    return user


def test_account_quota_survives_refresh_and_client_key_is_ignored(client, recommendation_response, provider, signed_in):
    session = recommendation_response['session_id']
    status = client.get('/ai/preview')
    assert status.json()['remaining'] == 3
    assert 'set-cookie' not in status.headers
    response = client.post('/ai/preview', json=payload(session), headers={'X-LLM-API-Key': 'client-key', 'X-LLM-Provider': 'anthropic'})
    assert response.status_code == 200 and response.json()['provider'] == 'gemini'
    assert provider.call_args.args[0] == 'server-only-test-secret'
    assert 'server-only-test-secret' not in response.text + status.text
    with TestClient(main.app, headers=dict(client.headers)) as refreshed:
        assert refreshed.get('/ai/preview').json()['remaining'] == 2
        assert refreshed.post('/ai/preview', json=payload(session)).json()['remaining'] == 1
        assert refreshed.post('/ai/preview', json=payload(session)).json()['remaining'] == 0
        assert refreshed.post('/ai/preview', json=payload(session)).status_code == 429
    assert provider.call_count == 3


def test_verified_account_quota_and_context_isolation(client, monkeypatch, provider):
    a, b = str(uuid4()), str(uuid4())
    monkeypatch.setattr(auth, 'verify_access_token', lambda token: {'id': token, 'display_name': 'Private user'})
    ha, hb = {'Authorization': f'Bearer {a}'}, {'Authorization': f'Bearer {b}'}
    session = client.post('/recommend', json=TEST_PROFILE, headers=ha).json()['session_id']
    assert client.post('/ai/preview', json=payload(session), headers=hb).status_code == 404
    assert not provider.called
    assert client.post('/ai/preview', json={**payload(session), 'user_id': a}, headers=hb).status_code == 422
    assert client.post('/ai/preview', json=payload(session), headers=ha).json()['remaining'] == 2
    client.cookies.clear()
    assert client.get('/ai/preview', headers=ha).json()['remaining'] == 2
    assert client.get('/ai/preview', headers=hb).json()['remaining'] == 3
    context = provider.call_args.args[4]
    assert 'Private user' not in context and 'gpa' not in context and 'field_of_study' not in context
    assert 'existing_skills' in context and 'roadmap_with_courses' in context


def test_signed_in_demo_is_guest_owned_and_does_not_save_into_account(client, monkeypatch, provider):
    user = str(uuid4())
    monkeypatch.setattr(auth, 'verify_access_token', lambda token: {'id': user, 'display_name': 'Owner'})
    session = client.post('/recommend', json=TEST_PROFILE).json()['session_id']
    headers = {'Authorization': 'Bearer verified', 'X-Demo-Session': 'true'}
    assert client.post('/ai/preview', json=payload(session), headers=headers).json()['remaining'] == 2
    assert client.get('/recommendation/history', headers=headers).json()['items'] == []
    assert client.post('/ai/preview', json=payload(session), headers={**headers, 'X-Guest-Token': 'b'*64}).status_code == 404
    owned_headers = {'Authorization': 'Bearer verified'}
    owned_session = client.post('/recommend', json=TEST_PROFILE, headers=owned_headers).json()['session_id']
    assert client.post('/ai/preview', json=payload(owned_session), headers=owned_headers).json()['remaining'] == 1


@pytest.mark.parametrize('change', [{'message': 'x'*1001}, {'history': [{'role': 'user', 'content': 'x'}]*5}, {'consent': False}, {'deep': True}, {'message': ''}, {'message': '   '}])
def test_cost_boundary_rejects_invalid_requests(client, recommendation_response, provider, change, signed_in):
    assert client.post('/ai/preview', json={**payload(recommendation_response['session_id']), **change}).status_code == 422
    assert not provider.called


def test_provider_failure_refunds_user_but_counts_global_attempt(client, recommendation_response, provider, monkeypatch, signed_in):
    provider.side_effect = RuntimeError('server-only-test-secret')
    monkeypatch.setenv('GEMINI_DEMO_GLOBAL_DAILY_LIMIT', '1')
    response = client.post('/ai/preview', json=payload(recommendation_response['session_id']))
    assert response.status_code == 503 and 'server-only-test-secret' not in response.text
    status = client.get('/ai/preview').json()
    assert status['remaining'] == 3 and status['available'] is False
    assert client.post('/ai/preview', json=payload(recommendation_response['session_id'])).status_code == 503
    assert provider.call_count == 1


@pytest.mark.parametrize('name,value', [('GEMINI_DEMO_API_KEY', ''), ('GEMINI_DEMO_ENABLED', 'false'), ('GEMINI_DEMO_MODEL', 'gemini-2.5-pro')])
def test_disabled_preview_preserves_byok(client, recommendation_response, provider, monkeypatch, name, value, signed_in):
    monkeypatch.setenv(name, value)
    assert client.get('/ai/preview').json()['available'] is False
    assert client.post('/ai/preview', json=payload(recommendation_response['session_id'])).status_code == 503
    assert not provider.called
    client.headers.pop('Authorization')
    assert client.post('/chat', json={'session_id': recommendation_response['session_id'], 'message': 'Career advice', 'history': []},
                       headers={'X-LLM-API-Key': 'byok-test', 'X-LLM-Provider': 'anthropic'}).status_code == 200


def test_fallback_to_api_key_when_gemini_demo_key_unset(client, recommendation_response, provider, monkeypatch, signed_in):
    monkeypatch.delenv('GEMINI_DEMO_API_KEY', raising=False)
    monkeypatch.setenv('API_KEY', 'server-only-fallback-key')
    status = client.get('/ai/preview')
    assert status.json()['available'] is True
    res = client.post('/ai/preview', json=payload(recommendation_response['session_id']))
    assert res.status_code == 200
    assert provider.call_args.args[0] == 'server-only-fallback-key'


def test_explicit_gemini_demo_key_takes_precedence_over_api_key(client, recommendation_response, provider, monkeypatch, signed_in):
    monkeypatch.setenv('GEMINI_DEMO_API_KEY', 'explicit-demo-key')
    monkeypatch.setenv('API_KEY', 'fallback-key')
    res = client.post('/ai/preview', json=payload(recommendation_response['session_id']))
    assert res.status_code == 200
    assert provider.call_args.args[0] == 'explicit-demo-key'


def test_both_keys_unset_disables_preview(client, recommendation_response, provider, monkeypatch, signed_in):
    monkeypatch.delenv('GEMINI_DEMO_API_KEY', raising=False)
    monkeypatch.delenv('API_KEY', raising=False)
    assert client.get('/ai/preview').json()['available'] is False
    assert client.post('/ai/preview', json=payload(recommendation_response['session_id'])).status_code == 503
    assert not provider.called


def test_ip_rate_limit_and_global_concurrency(client, recommendation_response, provider, signed_in):
    for _ in range(10):
        assert client.get('/ai/preview').status_code == 200
    assert client.get('/ai/preview').status_code == 429
    with db.get_connection() as conn:
        conn.execute(tables.ai_trial_ip.delete())
        for index in range(2):
            conn.execute(tables.ai_trial_usage.insert().values(identity=str(index), used=1, lease_until=db.now() + timedelta(seconds=60)))
    assert client.post('/ai/preview', json=payload(recommendation_response['session_id'])).status_code == 429
    assert not provider.called


def test_storage_unavailable_never_calls_provider(client, recommendation_response, provider, monkeypatch, signed_in):
    @contextmanager
    def unavailable():
        raise OperationalError('unavailable', None, Exception('internal'))
        yield
    monkeypatch.setattr(db, 'get_connection', unavailable)
    response = client.post('/ai/preview', json=payload(recommendation_response['session_id']))
    assert response.status_code == 503 and not provider.called


def _gemini_stream(monkeypatch, responses):
    """Fake google-genai client whose stream returns the given parts lists, one per round."""
    from google import genai
    from google.genai import types
    rounds = iter(responses)

    def stream(**kwargs):
        return [types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role='model', parts=next(rounds)))])]
    generate = Mock(side_effect=stream)
    client = Mock()
    client.__enter__ = Mock(return_value=SimpleNamespace(models=SimpleNamespace(generate_content_stream=generate)))
    client.__exit__ = Mock(return_value=False)
    factory = Mock(return_value=client)
    monkeypatch.setattr(genai, 'Client', factory)
    return factory, generate


def test_provider_options_cap_cost_without_tools_or_retries(monkeypatch):
    from google.genai import types
    factory, generate = _gemini_stream(monkeypatch, [[types.Part(text='Advice')]])
    assert GeminiProvider().chat_preview('server-secret', 'gemini-3.5-flash-lite', 'system', [], 'question') == ('Advice', [])
    options = factory.call_args.kwargs['http_options']
    assert options.timeout == 20000 and options.retry_options.attempts == 1
    config = generate.call_args.kwargs['config']
    assert config.max_output_tokens == 600 and not config.tools
    assert config.thinking_config.thinking_level.value == 'MINIMAL'


def test_preview_stops_calling_tools_after_two_rounds(monkeypatch):
    from google.genai import types
    call = types.Part(function_call=types.FunctionCall(id='1', name='skill_demand', args={'skill': 'sql'}))
    factory, generate = _gemini_stream(monkeypatch, [[call], [call], [types.Part(text='SQL is asked everywhere.')]])
    tools = Mock()
    tools.declarations.return_value = [{'name': 'skill_demand', 'description': 'd', 'parameters': {'type': 'object', 'properties': {}}}]
    tools.run.return_value = '{"skill": "sql"}'
    tools.take_actions.side_effect = [[], [{'action': 'compare_professions'}]]
    text, actions = GeminiProvider().chat_preview('k', 'gemini-3.5-flash-lite', 'system', [], 'question', tools)
    assert text == 'SQL is asked everywhere.' and actions == [{'action': 'compare_professions'}]
    modes = [item.kwargs['config'].tool_config.function_calling_config.mode.value for item in generate.call_args_list]
    assert modes == ['AUTO', 'AUTO', 'NONE'] and tools.run.call_count == 2


@pytest.mark.skipif(os.getenv('CAREERFLOW_TEST_POSTGRES') != '1', reason='Explicit opt-in for isolated PostgreSQL concurrency test')
def test_postgres_concurrent_lifetime_quota(monkeypatch):
    engine = db.get_engine()
    schema = 'careerflow_trial_test_' + uuid4().hex
    test_engine = engine.execution_options(schema_translate_map={'careerflow': schema})
    with engine.begin() as conn:
        conn.execute(sa.schema.CreateSchema(schema))
    try:
        tables.metadata.create_all(test_engine)
        monkeypatch.setattr(db, 'get_engine', lambda: test_engine)
        user = {'id': str(uuid4()), 'display_name': 'Quota test'}
        account_store.ensure_user(user)
        request = SimpleNamespace(client=SimpleNamespace(host='test'), cookies={}, url=SimpleNamespace(hostname='testserver'))
        def attempt(_):
            try:
                key, reservation, remaining, model = ai_trial.reserve(request, Response(), user)
                ai_trial.finish(key, reservation)
                return True
            except ServiceError as error:
                assert error.status_code == 429
                return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(attempt, range(8)))
        # Busy rejections are allowed; sequential retries must still stop at exactly three.
        for _ in range(3):
            attempt(None)
        with test_engine.connect() as conn:
            assert conn.scalar(sa.select(tables.ai_trial_usage.c.used)) == 3
            assert conn.scalar(sa.select(tables.ai_trial_budget.c.attempts)) == 3
        assert sum(results) <= 3
        with test_engine.begin() as conn:
            conn.execute(tables.ai_trial_usage.delete())
            conn.execute(tables.ai_trial_budget.delete())
            conn.execute(tables.ai_trial_ip.delete())
        monkeypatch.setenv('GEMINI_DEMO_GLOBAL_DAILY_LIMIT', '2')
        def account_attempt(index):
            request = SimpleNamespace(client=SimpleNamespace(host=str(index)), cookies={}, url=SimpleNamespace(hostname='testserver'))
            try:
                account = {'id': str(uuid4()), 'display_name': 'Budget test'}
                account_store.ensure_user(account)
                ai_trial.reserve(request, Response(), account)
                return True
            except ServiceError as error:
                assert error.status_code in {429, 503}
                return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            assert sum(pool.map(account_attempt, range(8))) == 2
        with test_engine.connect() as conn:
            assert conn.scalar(sa.select(tables.ai_trial_budget.c.attempts)) == 2
            assert conn.scalar(sa.select(sa.func.sum(tables.ai_trial_usage.c.used))) == 2
    finally:
        assert schema.startswith('careerflow_trial_test_') and len(schema) == len('careerflow_trial_test_') + 32
        with engine.begin() as conn:
            conn.execute(sa.schema.DropSchema(schema, cascade=True))


def test_out_of_credit_key_closes_preview_for_the_day(client, recommendation_response, provider, signed_in):
    exhausted = RuntimeError('RESOURCE_EXHAUSTED')
    exhausted.code = 429
    provider.side_effect = exhausted
    response = client.post('/ai/preview', json=payload(recommendation_response['session_id']))
    assert response.status_code == 503 and response.json()['detail']['code'] == 'trial_unavailable'
    status = client.get('/ai/preview').json()
    assert status['available'] is False and status['remaining'] == 3
    assert client.post('/ai/preview', json=payload(recommendation_response['session_id'])).status_code == 503
    assert provider.call_count == 1


def test_preview_question_carries_live_market_context(client, recommendation_response, provider, signed_in, monkeypatch):
    rows = [{'title': 'Data Role', 'company': 'Acme', 'skills': ['python', 'sql'], 'nice_skills': [], 'worldwide': True}]
    monkeypatch.setattr(market_store, 'list_recent_vacancies', lambda *args: rows)
    assert client.post('/ai/preview', json=payload(recommendation_response['session_id'])).status_code == 200
    assert '## Live job market for' in provider.call_args.args[4]


def test_minute_rate_limit_keeps_preview_available_and_daily_closes_it(client, recommendation_response, provider, signed_in):
    minute_err = RuntimeError('429 RESOURCE_EXHAUSTED GenerateRequestsPerMinutePerProjectPerModel-FreeTier')
    minute_err.code = 429
    minute_err.details = {'error': {'code': 429, 'details': [
        {'@type': 'type.googleapis.com/google.rpc.RetryInfo', 'retryDelay': '17s'},
        {'violations': [{'quotaId': 'GenerateRequestsPerMinutePerProjectPerModel-FreeTier'}]},
    ]}}
    provider.side_effect = minute_err
    res = client.post('/ai/preview', json=payload(recommendation_response['session_id']))
    assert res.status_code == 429 and res.json()['detail']['code'] == 'trial_rate_limited'
    status = client.get('/ai/preview').json()
    assert status['available'] is True and status['remaining'] == 3

    daily_err = RuntimeError('429 RESOURCE_EXHAUSTED GenerateRequestsPerDayPerProjectPerModel-FreeTier')
    daily_err.code = 429
    daily_err.details = {'error': {'code': 429, 'details': [
        {'violations': [{'quotaId': 'GenerateRequestsPerDayPerProjectPerModel-FreeTier'}]},
    ]}}
    provider.side_effect = daily_err
    res_day = client.post('/ai/preview', json=payload(recommendation_response['session_id']))
    assert res_day.status_code == 503 and res_day.json()['detail']['code'] == 'trial_unavailable'
    assert client.get('/ai/preview').json()['available'] is False

