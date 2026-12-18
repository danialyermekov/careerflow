"""Secure local storage for CareerFlow CLI personal access tokens.

Prefers the OS keychain via `keyring`. When no working keyring backend is available (e.g. headless
Linux containers or CI), falls back to a JSON file next to `config.toml` restricted to the owner
(`0600` on POSIX, owner-only ACL via `icacls` on Windows). Tokens are never logged or printed.
"""
import contextlib
import json
import os
import subprocess
import sys
from pathlib import Path

from careerflow_cli.api import DEFAULT_API_URL
from careerflow_cli.config import config_path

SERVICE_NAME = 'careerflow-cli'


def _keyring_errors() -> tuple[type[BaseException], ...]:
    try:
        from keyring.errors import KeyringError

        return (KeyringError, OSError, RuntimeError, ImportError)
    except ImportError:
        return (OSError, RuntimeError, ImportError)


def _account_key(api_url: str | None) -> str:
    return (api_url or DEFAULT_API_URL).strip().rstrip('/').lower()


def credentials_path(path: Path | None = None) -> Path:
    return path or (config_path().parent / 'credentials.json')


def _restrict_owner_only(file_path: Path) -> None:
    if sys.platform != 'win32':
        try:
            os.chmod(file_path.parent, 0o700)
        except OSError:
            pass
        try:
            os.chmod(file_path, 0o600)
        except OSError:
            pass
        return

    user = os.environ.get('USERNAME')
    if not user:
        return
    try:
        subprocess.run(
            ['icacls', str(file_path), '/inheritance:r', '/grant:r', f'{user}:(R,W)'],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        pass


def _read_fallback_map(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding='utf8'))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): str(v) for k, v in raw.items() if isinstance(k, str) and isinstance(v, str) and v}


def _write_fallback_map(path: Path, data: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not data:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        return
    payload = json.dumps(data, indent=2) + '\n'
    if sys.platform != 'win32':
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, payload.encode('utf8'))
        finally:
            os.close(fd)
    else:
        path.write_text(payload, encoding='utf8')
    _restrict_owner_only(path)


def save_token(token: str, api_url: str | None = None, *, fallback_path: Path | None = None) -> str:
    """Persist `token` for `api_url`; returns `'keyring'` or `'file'`."""
    key = _account_key(api_url)
    target = credentials_path(fallback_path)
    try:
        import keyring

        keyring.set_password(SERVICE_NAME, key, token)
        # Remove any stale plaintext fallback entry once keyring succeeds.
        existing = _read_fallback_map(target)
        if key in existing:
            existing.pop(key, None)
            _write_fallback_map(target, existing)
        return 'keyring'
    except _keyring_errors():
        existing = _read_fallback_map(target)
        existing[key] = token
        _write_fallback_map(target, existing)
        return 'file'


def get_token(api_url: str | None = None, *, fallback_path: Path | None = None) -> str | None:
    """Load the stored CLI token for `api_url`, or None when signed out."""
    key = _account_key(api_url)
    with contextlib.suppress(*_keyring_errors()):
        import keyring

        stored = keyring.get_password(SERVICE_NAME, key)
        if stored:
            return stored.strip() or None
    data = _read_fallback_map(credentials_path(fallback_path))
    value = data.get(key)
    return value.strip() or None if value else None


def clear_token(api_url: str | None = None, *, fallback_path: Path | None = None) -> bool:
    """Remove stored credentials from both keyring and fallback file; returns True if anything was removed."""
    key = _account_key(api_url)
    removed = False
    with contextlib.suppress(*_keyring_errors()):
        import keyring

        if keyring.get_password(SERVICE_NAME, key) is not None:
            keyring.delete_password(SERVICE_NAME, key)
            removed = True
    target = credentials_path(fallback_path)
    existing = _read_fallback_map(target)
    if key in existing:
        existing.pop(key, None)
        _write_fallback_map(target, existing)
        removed = True
    return removed
