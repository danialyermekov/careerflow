"""HTTP client for CareerFlow's public JSON API (careerflow.live by default).

Handles Render cold starts with a generous timeout and automatic retries on transient
network / 5xx / 429 responses, while caching read-only GETs in memory for 5 minutes.
"""
import asyncio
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


class CareerFlowClient:
    """Thin async client for CareerFlow's public endpoints with TTL cache and retries."""

    def __init__(
        self,
        base_url: str | None = None,
        *,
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
        self._cache: dict[tuple[str, tuple[tuple[str, str], ...]], tuple[float, Any]] = {}
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=timeout,
            transport=transport,
            headers={
                'User-Agent': f'careerflow-cli/{__version__}',
                'Accept': 'application/json',
                'X-Guest-Token': self._guest_token,
            },
        )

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
                raise ApiError(f'Rate limit reached on {path}. Try again in a minute.')
            if response.status_code >= 400:
                raise ApiError(f'API {path} returned HTTP {response.status_code}')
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
