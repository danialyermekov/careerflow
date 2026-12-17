import json

import httpx
import pytest

from careerflow_cli.api import ApiError, CareerFlowClient, source_name


@pytest.mark.asyncio
async def test_client_caches_get_requests_and_sends_guest_token():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path, dict(request.url.params), request.headers.get('X-Guest-Token')))
        if request.url.path == '/market/history':
            return httpx.Response(200, json={'updated': '2026-12-17', 'snapshot': {'open': 100}, 'series': [], 'professions': [], 'skills': []})
        if request.url.path == '/recommend':
            body = json.loads(request.content)
            return httpx.Response(200, json={'top_profession': 'Data Analyst', 'final_scores': {'Data Analyst': 0.9}, 'skills': body['skills']})
        return httpx.Response(404)

    async with CareerFlowClient('https://careerflow.live', retry_delay=0.0, transport=httpx.MockTransport(handler)) as client:
        first = await client.market_history(profession='Data Analyst', days=30)
        second = await client.market_history(profession='Data Analyst', days=30)
        assert first == second and len(calls) == 1
        assert calls[0][3] is not None and len(calls[0][3]) == 64

        await client.market_history(profession='Data Analyst', days=30, fresh=True)
        assert len(calls) == 2

        rec = await client.recommend(['python', 'sql'])
        assert rec['top_profession'] == 'Data Analyst' and calls[2][0] == 'POST'


@pytest.mark.asyncio
async def test_client_retries_transient_503_and_429_and_surfaces_final_errors():
    attempts = {'history': 0, 'juniors': 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/history':
            attempts['history'] += 1
            if attempts['history'] == 1:
                return httpx.Response(503)
            return httpx.Response(200, json={'snapshot': {'open': 42}})
        if request.url.path == '/market/juniors':
            attempts['juniors'] += 1
            return httpx.Response(429, headers={'Retry-After': '0'})
        raise httpx.ConnectError('offline', request=request)

    async with CareerFlowClient('https://careerflow.live', retries=1, retry_delay=0.0, transport=httpx.MockTransport(handler)) as client:
        ok = await client.market_history()
        assert ok['snapshot']['open'] == 42 and attempts['history'] == 2

        with pytest.raises(ApiError, match='Rate limit'):
            await client.market_juniors()
        assert attempts['juniors'] == 2

        with pytest.raises(ApiError, match='Cannot reach'):
            await client.recommend(['python'])


def test_source_names():
    assert source_name('hh') == 'hh.kz'
    assert source_name('freehire') == 'freehire.me'
    assert source_name('himalayas') == 'Himalayas'
    assert source_name('remoteok') == 'Remote OK'
    assert source_name('custom') == 'custom'
