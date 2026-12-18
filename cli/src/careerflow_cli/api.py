"""HTTP client for CareerFlow's public and personal JSON API (careerflow.live by default).

Handles Render cold starts with a generous timeout and automatic retries on transient
network / 5xx / 429 responses, while caching read-only GETs in memory for 5 minutes.
When authenticated with a `cf_cli_...` token, sends `Authorization: Bearer ...` without
ever logging or echoing credentials in error messages.
"""
import asyncio
import json
import os
import secrets
import time
from typing import Any, Self

import httpx

from careerflow_cli import __version__

DEFAULT_API_URL = 'https://careerflow.live'
DEFAULT_CACHE_TTL = 300.0
DEFAULT_TIMEOUT = 35.0
RETRY_STATUSES = frozenset({429, 502, 503, 504})
SOURCE_NAMES = {
    'hh': 'hh.kz',
    'freehire': 'freehire.me',
    'himalayas': 'Himalayas',
    'remoteok': 'Remote OK',
}


def source_name(source: str | None) -> str:
    if not source:
        return ''
    return SOURCE_NAMES.get(source.lower(), source)


class ApiError(RuntimeError):
    """Raised when CareerFlow's API returns an error or cannot be reached."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def _extract_error_detail(response: httpx.Response) -> str | None:
    try:
        payload = response.json()
    except ValueError:
        return None
    if not isinstance(payload, dict):
        return None
    detail = payload.get('detail')
    if isinstance(detail, str) and detail.strip():
        return detail.strip()
    if isinstance(detail, dict) and isinstance(detail.get('message'), str):
        return detail['message'].strip()
    return None


class CareerFlowClient:
    """Thin async client for CareerFlow's public and authenticated endpoints."""

    def __init__(
        self,
        base_url: str | None = None,
        *,
        token: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        cache_ttl: float = DEFAULT_CACHE_TTL,
        retries: int = 2,
        retry_delay: float = 1.5,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        resolved = (base_url or os.environ.get('CAREERFLOW_API_URL') or DEFAULT_API_URL).rstrip('/')
        self.base_url = resolved
        self.cache_ttl = cache_ttl
        self.retries = max(0, retries)
        self.retry_delay = max(0.0, retry_delay)
        self._guest_token = secrets.token_hex(32)
        self._token: str | None = token.strip() if token and token.strip() else None
        self._cache: dict[tuple[str, tuple[tuple[str, str], ...]], tuple[float, Any]] = {}
        headers = {
            'User-Agent': f'careerflow-cli/{__version__}',
            'Accept': 'application/json',
            'X-Guest-Token': self._guest_token,
        }
        if self._token:
            headers['Authorization'] = f'Bearer {self._token}'
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=timeout,
            transport=transport,
            headers=headers,
        )

    @property
    def is_authenticated(self) -> bool:
        return bool(self._token)

    def set_token(self, token: str | None) -> None:
        clean = token.strip() if token and token.strip() else None
        self._token = clean
        if clean:
            self._client.headers['Authorization'] = f'Bearer {clean}'
        else:
            self._client.headers.pop('Authorization', None)
        self.clear_cache()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    def clear_cache(self) -> None:
        self._cache.clear()

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                response = await self._client.request(method, path, **kwargs)
            except httpx.HTTPError as error:
                last_error = error
                if attempt < self.retries:
                    await asyncio.sleep(self.retry_delay * (attempt + 1))
                    continue
                raise ApiError(f'Cannot reach {self.base_url}: {type(error).__name__}') from error

            if response.status_code in RETRY_STATUSES and attempt < self.retries:
                retry_after = response.headers.get('Retry-After')
                try:
                    wait = min(float(retry_after), 10.0) if retry_after else self.retry_delay * (attempt + 1)
                except ValueError:
                    wait = self.retry_delay * (attempt + 1)
                await asyncio.sleep(wait)
                continue

            if response.status_code == 429:
                raise ApiError(f'Rate limit reached on {path}. Try again in a minute.', status_code=429)
            if response.status_code == 401:
                raise ApiError('Authentication required or token expired. Run `careerflow login`.', status_code=401)
            if response.status_code >= 400:
                detail = _extract_error_detail(response)
                msg = detail or f'API {path} returned HTTP {response.status_code}'
                raise ApiError(msg, status_code=response.status_code)
            return response

        raise ApiError(f'Cannot reach {self.base_url}: {type(last_error).__name__ if last_error else "unknown"}')

    async def _get(self, path: str, params: dict[str, Any] | None = None, *, fresh: bool = False) -> Any:
        clean = {k: str(v) for k, v in (params or {}).items() if v is not None and v != ''}
        key = (path, tuple(sorted(clean.items())))
        now = time.monotonic()
        if not fresh and key in self._cache:
            expires_at, cached = self._cache[key]
            if expires_at > now:
                return cached
        response = await self._request('GET', path, params=clean)
        data = response.json()
        self._cache[key] = (now + self.cache_ttl, data)
        return data

    # --- Public market endpoints ---

    async def market_history(
        self,
        *,
        profession: str | None = None,
        days: int = 30,
        place: str | None = None,
        level: str | None = None,
        fresh: bool = False,
    ) -> dict[str, Any]:
        return await self._get(
            '/market/history',
            {'profession': profession, 'days': days, 'place': place, 'level': level},
            fresh=fresh,
        )

    async def market_juniors(self, *, experience: str | None = None, fresh: bool = False) -> dict[str, Any]:
        return await self._get('/market/juniors', {'experience': experience}, fresh=fresh)

    async def market_salaries(self, profession: str, *, fresh: bool = False) -> dict[str, Any]:
        return await self._get('/market/salaries', {'profession': profession}, fresh=fresh)

    async def market_vacancies(
        self,
        *,
        profession: str | None = None,
        place: str | None = None,
        level: str | None = None,
        offset: int = 0,
        limit: int = 20,
        fresh: bool = False,
    ) -> dict[str, Any]:
        return await self._get(
            '/market/vacancies',
            {'profession': profession, 'place': place, 'level': level, 'offset': offset, 'limit': limit},
            fresh=fresh,
        )

    async def recommend(self, skills: list[str], *, lang: str = 'en') -> dict[str, Any]:
        clean = [skill.strip() for skill in skills if skill.strip()]
        response = await self._request('POST', '/recommend', json={'skills': clean, 'lang': lang})
        return response.json()

    async def filter_courses(
        self,
        skills_gaps: list[str],
        *,
        lang: str = 'en',
        filters: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        response = await self._request(
            'POST',
            '/courses/filter',
            json={'skills_gaps': skills_gaps, 'lang': lang, 'filters': filters or {}},
        )
        return response.json()

    # --- CLI auth & account ---

    async def cli_auth_start(self, device_name: str | None = None) -> dict[str, Any]:
        payload = {'device_name': device_name} if device_name else {}
        response = await self._request('POST', '/cli/auth/start', json=payload)
        return response.json()

    async def cli_auth_poll(self, device_code: str) -> dict[str, Any]:
        response = await self._request('POST', '/cli/auth/poll', json={'device_code': device_code})
        return response.json()

    async def cli_auth_logout(self) -> dict[str, Any]:
        response = await self._request('POST', '/cli/auth/logout')
        return response.json()

    async def cli_auth_tokens(self) -> dict[str, Any]:
        return await self._get('/cli/auth/tokens', fresh=True)

    async def account(self) -> dict[str, Any]:
        return await self._get('/account', fresh=True)

    # --- Applications tracker ---

    async def list_applications(self, *, fresh: bool = False) -> dict[str, Any]:
        return await self._get('/applications', fresh=fresh)

    async def import_application(self, url: str) -> dict[str, Any]:
        response = await self._request('POST', '/applications/import', json={'url': url})
        return response.json()

    async def add_application(self, payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        response = await self._request('POST', '/applications', json=payload)
        self.clear_cache()
        return response.json(), response.status_code == 201

    async def update_application(self, application_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        response = await self._request('PATCH', f'/applications/{application_id}', json=changes)
        self.clear_cache()
        return response.json()

    async def delete_application(self, application_id: str) -> dict[str, Any]:
        response = await self._request('DELETE', f'/applications/{application_id}')
        self.clear_cache()
        return response.json()

    # --- Recommendation history & roadmap progress ---

    async def recommendation_history(self, *, limit: int = 12, fresh: bool = False) -> dict[str, Any]:
        return await self._get('/recommendation/history', {'limit': limit}, fresh=fresh)

    async def recommendation_state(self, session_id: str, *, fresh: bool = False) -> dict[str, Any]:
        return await self._get(f'/recommendation/{session_id}/state', fresh=fresh)

    async def save_roadmap_progress(self, session_id: str, progress: dict[str, Any]) -> dict[str, Any]:
        response = await self._request('PUT', f'/recommendation/{session_id}/progress', json=progress)
        self.clear_cache()
        return response.json()

    # --- AI assistant (uses caller-supplied key from environment, never persisted) ---

    async def chat_stream(
        self,
        session_id: str,
        message: str,
        *,
        provider: str,
        api_key: str,
        history: list[dict[str, str]] | None = None,
        lang: str = 'en',
        deep: bool = False,
    ) -> str:
        response = await self._request(
            'POST',
            '/chat/stream',
            json={
                'session_id': session_id,
                'history': history or [],
                'message': message,
                'deep': deep,
                'lang': lang,
            },
            headers={
                'X-LLM-Provider': provider,
                'X-LLM-API-Key': api_key,
                'Accept': 'text/event-stream',
            },
        )
        content_type = response.headers.get('content-type', '')
        if 'application/json' in content_type:
            data = response.json()
            return str(data.get('response') or '')
        parts: list[str] = []
        for raw_line in response.text.splitlines():
            line = raw_line.strip()
            if not line.startswith('data:'):
                continue
            payload = line[5:].strip()
            if not payload or payload == '[DONE]':
                continue
            try:
                chunk = json.loads(payload)
            except ValueError:
                parts.append(payload)
                continue
            if isinstance(chunk, dict):
                kind = chunk.get('type')
                if kind == 'error':
                    raise ApiError(str(chunk.get('content') or 'AI request failed.'))
                if kind == 'text' and chunk.get('content'):
                    parts.append(str(chunk['content']))
            elif isinstance(chunk, str):
                parts.append(chunk)
        return ''.join(parts).strip()

    # --- Telegram account link ---

    async def telegram_link_status(self, *, fresh: bool = False) -> dict[str, Any]:
        return await self._get('/telegram/link', fresh=fresh)

    async def telegram_link_start(self) -> dict[str, Any]:
        response = await self._request('POST', '/telegram/link')
        return response.json()

    async def telegram_link_delete(self) -> None:
        await self._request('DELETE', '/telegram/link')
        self.clear_cache()
