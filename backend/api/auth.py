"""Supabase Auth verifies tokens server-side; successful checks are cached briefly per process."""
import base64
import hashlib
import json
import time
from threading import Lock
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, Request
from sqlalchemy.exc import SQLAlchemyError

from application import cli_auth
from core.config import SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, SUPABASE_SECRET_KEY
from infrastructure import account_store

TOKEN_CACHE_TTL = 60.0
TOKEN_CACHE_MAX_SIZE = 1024

_client_lock = Lock()
_client: httpx.Client | None = None
_client_cls: object | None = None

_cache_lock = Lock()
_token_cache: dict[bytes, tuple[float, dict]] = {}


def _http_client() -> httpx.Client:
    """Return a shared httpx.Client (recreated if tests monkeypatch httpx.Client)."""
    global _client, _client_cls
    with _client_lock:
        if _client is None or _client_cls is not httpx.Client:
            _client = httpx.Client(timeout=10)
            _client_cls = httpx.Client
        return _client


def clear_token_cache() -> None:
    with _cache_lock:
        _token_cache.clear()


def _jwt_remaining_seconds(token: str, now_wall: float) -> float | None:
    """Extract remaining lifetime from an unverified JWT `exp` claim to cap cache TTL."""
    parts = token.split('.')
    if len(parts) != 3:
        return None
    try:
        padded = parts[1] + '=' * (-len(parts[1]) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode('ascii')))
    except (ValueError, UnicodeDecodeError):
        return None
    exp = payload.get('exp') if isinstance(payload, dict) else None
    if isinstance(exp, (int, float)) and not isinstance(exp, bool):
        return float(exp) - now_wall
    return None


def _token_key(token: str) -> bytes:
    return hashlib.sha256(token.encode('utf-8')).digest()


def _cache_get(key: bytes, now_mono: float) -> dict | None:
    with _cache_lock:
        entry = _token_cache.get(key)
        if entry is None:
            return None
        expires, user = entry
        if expires > now_mono:
            return dict(user)
        _token_cache.pop(key, None)
        return None


def _cache_put(key: bytes, user: dict, expires: float, now_mono: float) -> None:
    if expires <= now_mono:
        return
    with _cache_lock:
        expired = [k for k, (exp, _) in _token_cache.items() if exp <= now_mono]
        for k in expired:
            del _token_cache[k]
        while len(_token_cache) >= TOKEN_CACHE_MAX_SIZE and key not in _token_cache:
            _token_cache.pop(next(iter(_token_cache)))
        _token_cache[key] = (expires, dict(user))


def verify_access_token(token: str) -> dict:
    if not SUPABASE_URL or not SUPABASE_PUBLISHABLE_KEY:
        raise HTTPException(503, "Authentication is not configured.")
    key = _token_key(token)
    now_mono = time.monotonic()
    cached = _cache_get(key, now_mono)
    if cached is not None:
        return cached
    try:
        # Auth /user validates signatures, expiry and the live user for all signing modes.
        response = _http_client().get(f"{SUPABASE_URL}/auth/v1/user", headers={
            "apikey": SUPABASE_PUBLISHABLE_KEY, "Authorization": f"Bearer {token}"})
        if response.status_code in {401, 403}:
            raise HTTPException(401, "Invalid or expired access token.")
        if response.status_code != 200:
            raise HTTPException(503, "Authentication is temporarily unavailable.")
        data = response.json()
        user_id = str(UUID(data["id"]))
        metadata = data.get("user_metadata") or {}
        name = metadata.get("full_name") or metadata.get("name") or "CareerFlow user"
        user = {"id": user_id, "display_name": str(name)[:200]}
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(503, "Authentication is temporarily unavailable.") from None

    now_mono = time.monotonic()
    remaining = _jwt_remaining_seconds(token, time.time())
    ttl = TOKEN_CACHE_TTL if remaining is None else min(TOKEN_CACHE_TTL, remaining)
    _cache_put(key, user, now_mono + ttl, now_mono)
    return user


def optional_user(request: Request):
    header = request.headers.get("authorization")
    if header is None:
        return None
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token or len(token) > 8192:
        raise HTTPException(401, "Invalid access token.")
    if token.startswith(cli_auth.TOKEN_PREFIX):
        try:
            verified = cli_auth.verify_cli_token(token)
        except (SQLAlchemyError, RuntimeError):
            raise HTTPException(503, "Authentication is temporarily unavailable.") from None
        if verified is None:
            raise HTTPException(401, "Invalid or expired CLI token.")
        request.state.auth_method = "cli"
        request.state.cli_token_id = verified["token_id"]
        user = {"id": verified["id"], "display_name": verified["display_name"]}
        deleting = verified["deletion_pending"]
    else:
        user = verify_access_token(token)
        deleting = account_store.ensure_user(user)
    if deleting and request.scope["path"] != "/account":
        raise HTTPException(403, "Account deletion is pending. Retry deletion from your account page.")
    return user


def require_user(user=Depends(optional_user)):
    if user is None:
        raise HTTPException(401, "Sign in to access your account.")
    return user


def require_web_user(request: Request, user=Depends(require_user)):
    """A person signed in on the site. A CLI token lives for months in a file, so it must not delete the account or
    manage the devices connected to it."""
    if getattr(request.state, "auth_method", None) == "cli":
        raise HTTPException(403, "Do this on the website: a CLI token is not enough.")
    return user


def delete_auth_user(user_id: str):
    if not SUPABASE_SECRET_KEY:
        raise HTTPException(503, "Account deletion requires server configuration. Contact contact@careerflow.live.")
    try:
        response = _http_client().delete(f"{SUPABASE_URL}/auth/v1/admin/users/{user_id}", headers={
            "apikey": SUPABASE_SECRET_KEY, "Authorization": f"Bearer {SUPABASE_SECRET_KEY}"}, timeout=15)
        if response.status_code not in {200, 204, 404}:
            raise HTTPException(503, "Account deletion is pending. Please retry or contact support.")
    except httpx.HTTPError:
        raise HTTPException(503, "Account deletion is pending. Please retry or contact support.") from None
    with _cache_lock:
        for k in [k for k, (_, u) in _token_cache.items() if u.get('id') == user_id]:
            del _token_cache[k]
