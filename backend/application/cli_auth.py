"""Device-flow sign-in and personal access tokens (`cf_cli_...`) for CareerFlow CLI.

Tables attach to `infrastructure.database.metadata` so the existing test harness creates them automatically
without modifying `infrastructure/database.py`. Raw device codes and CLI tokens are never persisted: only
their SHA-256 digests are stored.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from typing import Any
from uuid import UUID, uuid4

import sqlalchemy as sa

from infrastructure import database

TOKEN_PREFIX = 'cf_cli_'
DEVICE_CODE_TTL = timedelta(minutes=10)
POLL_INTERVAL_SECONDS = 5
TOKEN_TTL = timedelta(days=90)
LAST_USED_UPDATE_INTERVAL = timedelta(minutes=5)
MAX_ACTIVE_TOKENS = 20
CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'

cli_device_codes = sa.Table(
    'cli_device_codes',
    database.metadata,
    sa.Column('device_code_hash', sa.String(64), primary_key=True),
    sa.Column('user_code', sa.String(16), nullable=False),
    sa.Column('device_name', sa.String(120), nullable=False),
    sa.Column('status', sa.String(20), nullable=False),
    sa.Column('user_id', database.uuid_type, sa.ForeignKey(database.users.c.id, ondelete='CASCADE')),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.UniqueConstraint('user_code', name='uq_cli_device_user_code'),
    sa.CheckConstraint("status IN ('pending', 'approved', 'denied', 'consumed')", name='ck_cli_device_status'),
    extend_existing=True,
)
sa.Index('ix_cli_device_codes_user', cli_device_codes.c.user_id)

cli_tokens = sa.Table(
    'cli_tokens',
    database.metadata,
    sa.Column('id', database.uuid_type, primary_key=True),
    sa.Column('user_id', database.uuid_type, sa.ForeignKey(database.users.c.id, ondelete='CASCADE'), nullable=False),
    sa.Column('token_hash', sa.String(64), nullable=False),
    sa.Column('device_name', sa.String(120), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_used_at', sa.DateTime(timezone=True)),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True)),
    sa.UniqueConstraint('token_hash', name='uq_cli_token_hash'),
    extend_existing=True,
)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def hash_secret(value: str) -> str:
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def normalize_user_code(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = ''.join(ch for ch in raw.upper() if ch.isalnum())
    if len(cleaned) != 8 or any(ch not in CODE_ALPHABET for ch in cleaned):
        return None
    return f'{cleaned[:4]}-{cleaned[4:]}'


def clean_device_name(raw: str | None) -> str:
    cleaned = ' '.join((raw or '').split())
    return cleaned[:120] or 'CareerFlow CLI'


def _generate_user_code() -> str:
    chars = ''.join(secrets.choice(CODE_ALPHABET) for _ in range(8))
    return f'{chars[:4]}-{chars[4:]}'


def start_device_flow(device_name: str | None, origin: str) -> dict[str, Any]:
    """Create a pending device login request and return the one-time codes and browser URL."""
    stamp = database.now()
    expires_at = stamp + DEVICE_CODE_TTL
    device_code = secrets.token_urlsafe(32)
    user_code = _generate_user_code()
    label = clean_device_name(device_name)

    with database.get_connection() as conn:
        conn.execute(cli_device_codes.delete().where(cli_device_codes.c.expires_at <= stamp))
        conn.execute(cli_device_codes.insert().values(
            device_code_hash=hash_secret(device_code),
            user_code=user_code,
            device_name=label,
            status='pending',
            user_id=None,
            created_at=stamp,
            expires_at=expires_at,
        ))

    base = origin.rstrip('/')
    return {
        'device_code': device_code,
        'user_code': user_code,
        'verification_uri': f'{base}/cli',
        'verification_uri_complete': f'{base}/cli?code={user_code}',
        'expires_in': int(DEVICE_CODE_TTL.total_seconds()),
        'interval': POLL_INTERVAL_SECONDS,
    }


def get_device_code(user_code: str) -> dict[str, Any] | None:
    """Return non-secret metadata for a user code so `/cli` can show the device name and state."""
    normalized = normalize_user_code(user_code)
    if not normalized:
        return None
    stamp = database.now()
    with database.get_connection() as conn:
        row = conn.execute(
            sa.select(
                cli_device_codes.c.user_code,
                cli_device_codes.c.device_name,
                cli_device_codes.c.status,
                cli_device_codes.c.expires_at,
            ).where(cli_device_codes.c.user_code == normalized)
        ).mappings().first()
    if row is None:
        return None
    expires = _aware(row['expires_at'])
    status = 'expired' if expires <= stamp and row['status'] == 'pending' else row['status']
    return {
        'user_code': row['user_code'],
        'device_name': row['device_name'],
        'status': status,
        'expires_at': expires.isoformat(),
    }


def approve_device_code(user_code: str, user_id: str) -> str:
    """Approve a pending device code on behalf of `user_id`."""
    normalized = normalize_user_code(user_code)
    if not normalized:
        return 'not_found'
    stamp = database.now()
    with database.get_connection() as conn:
        row = conn.execute(
            sa.select(cli_device_codes)
            .where(cli_device_codes.c.user_code == normalized)
            .with_for_update()
        ).mappings().first()
        if row is None:
            return 'not_found'
        if _aware(row['expires_at']) <= stamp:
            return 'expired'
        if row['status'] != 'pending':
            return 'already_handled'
        conn.execute(
            cli_device_codes.update()
            .where(cli_device_codes.c.device_code_hash == row['device_code_hash'])
            .values(status='approved', user_id=user_id)
        )
    return 'approved'


def deny_device_code(user_code: str) -> str:
    """Deny a pending device code."""
    normalized = normalize_user_code(user_code)
    if not normalized:
        return 'not_found'
    stamp = database.now()
    with database.get_connection() as conn:
        row = conn.execute(
            sa.select(cli_device_codes)
            .where(cli_device_codes.c.user_code == normalized)
            .with_for_update()
        ).mappings().first()
        if row is None:
            return 'not_found'
        if _aware(row['expires_at']) <= stamp:
            return 'expired'
        if row['status'] != 'pending':
            return 'already_handled'
        conn.execute(
            cli_device_codes.update()
            .where(cli_device_codes.c.device_code_hash == row['device_code_hash'])
            .values(status='denied')
        )
    return 'denied'


def poll_device_flow(device_code: str) -> dict[str, Any]:
    """Check whether the user confirmed the device code; mints a one-time `cf_cli_...` token upon approval."""
    if not device_code or len(device_code) > 256:
        return {'status': 'expired'}
    digest = hash_secret(device_code)
    stamp = database.now()
    with database.get_connection() as conn:
        row = conn.execute(
            sa.select(cli_device_codes)
            .where(cli_device_codes.c.device_code_hash == digest)
            .with_for_update()
        ).mappings().first()
        if row is None or _aware(row['expires_at']) <= stamp:
            return {'status': 'expired'}
        status = row['status']
        if status == 'pending':
            return {'status': 'pending'}
        if status == 'denied':
            return {'status': 'denied'}
        if status != 'approved' or not row['user_id']:
            return {'status': 'expired'}

        user_id = row['user_id']
        # Cap active devices per user by revoking the oldest excess tokens before minting a new one.
        active_ids = conn.scalars(
            sa.select(cli_tokens.c.id)
            .where(
                cli_tokens.c.user_id == user_id,
                cli_tokens.c.revoked_at.is_(None),
                cli_tokens.c.expires_at > stamp,
            )
            .order_by(cli_tokens.c.created_at.asc())
        ).all()
        excess = len(active_ids) - (MAX_ACTIVE_TOKENS - 1)
        if excess > 0:
            conn.execute(
                cli_tokens.update()
                .where(cli_tokens.c.id.in_(active_ids[:excess]))
                .values(revoked_at=stamp)
            )

        raw_token = f'{TOKEN_PREFIX}{secrets.token_urlsafe(32)}'
        token_id = str(uuid4())
        token_expires = stamp + TOKEN_TTL
        conn.execute(cli_tokens.insert().values(
            id=token_id,
            user_id=user_id,
            token_hash=hash_secret(raw_token),
            device_name=row['device_name'],
            created_at=stamp,
            last_used_at=stamp,
            expires_at=token_expires,
            revoked_at=None,
        ))
        conn.execute(
            cli_device_codes.update()
            .where(cli_device_codes.c.device_code_hash == digest)
            .values(status='consumed')
        )
    return {
        'status': 'approved',
        'token': raw_token,
        'token_id': token_id,
        'expires_at': token_expires.isoformat(),
    }


def verify_cli_token(token: str) -> dict | None:
    """Validate a `cf_cli_...` bearer token and return the owning user dict, or None if invalid/revoked/expired."""
    if not token.startswith(TOKEN_PREFIX) or not (16 <= len(token) <= 200):
        return None
    digest = hash_secret(token)
    stamp = database.now()
    with database.get_connection() as conn:
        row = conn.execute(
            sa.select(
                cli_tokens.c.id,
                cli_tokens.c.user_id,
                cli_tokens.c.expires_at,
                cli_tokens.c.revoked_at,
                cli_tokens.c.last_used_at,
                database.users.c.display_name,
                database.users.c.deletion_pending,
            )
            .select_from(cli_tokens.join(database.users, cli_tokens.c.user_id == database.users.c.id))
            .where(cli_tokens.c.token_hash == digest)
        ).mappings().first()
        if row is None or row['revoked_at'] is not None or _aware(row['expires_at']) <= stamp:
            return None
        last_used = _aware(row['last_used_at']) if row['last_used_at'] else None
        if last_used is None or stamp - last_used >= LAST_USED_UPDATE_INTERVAL:
            conn.execute(
                cli_tokens.update()
                .where(cli_tokens.c.id == row['id'])
                .values(last_used_at=stamp)
            )
    return {
        'id': row['user_id'],
        'display_name': row['display_name'],
        'deletion_pending': bool(row['deletion_pending']),
        'token_id': row['id'],
    }


def list_user_tokens(user_id: str) -> list[dict[str, Any]]:
    """Active (non-revoked, unexpired) CLI tokens for the Account page; never exposes hashes."""
    stamp = database.now()
    with database.get_connection() as conn:
        rows = conn.execute(
            sa.select(
                cli_tokens.c.id,
                cli_tokens.c.device_name,
                cli_tokens.c.created_at,
                cli_tokens.c.last_used_at,
                cli_tokens.c.expires_at,
            )
            .where(
                cli_tokens.c.user_id == user_id,
                cli_tokens.c.revoked_at.is_(None),
                cli_tokens.c.expires_at > stamp,
            )
            .order_by(cli_tokens.c.created_at.desc())
        ).mappings().all()
    return [
        {
            'id': row['id'],
            'device_name': row['device_name'],
            'created_at': _aware(row['created_at']).isoformat(),
            'last_used_at': _aware(row['last_used_at']).isoformat() if row['last_used_at'] else None,
            'expires_at': _aware(row['expires_at']).isoformat(),
        }
        for row in rows
    ]


def revoke_token(token_id: str, user_id: str) -> bool:
    """Revoke one of `user_id`'s CLI tokens by id."""
    try:
        parsed_id = str(UUID(token_id))
    except ValueError:
        return False
    stamp = database.now()
    with database.get_connection() as conn:
        result = conn.execute(
            cli_tokens.update()
            .where(
                cli_tokens.c.id == parsed_id,
                cli_tokens.c.user_id == user_id,
                cli_tokens.c.revoked_at.is_(None),
            )
            .values(revoked_at=stamp)
        )
    return (result.rowcount or 0) > 0


def revoke_raw_token(raw_token: str, user_id: str) -> bool:
    """Revoke the currently presented `cf_cli_...` token (used by `careerflow logout`)."""
    if not raw_token.startswith(TOKEN_PREFIX):
        return False
    digest = hash_secret(raw_token)
    stamp = database.now()
    with database.get_connection() as conn:
        result = conn.execute(
            cli_tokens.update()
            .where(
                cli_tokens.c.token_hash == digest,
                cli_tokens.c.user_id == user_id,
                cli_tokens.c.revoked_at.is_(None),
            )
            .values(revoked_at=stamp)
        )
    return (result.rowcount or 0) > 0
