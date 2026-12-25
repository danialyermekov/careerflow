"""The connection to PostgreSQL. Queries are in the *_store.py modules, tables in tables.py."""
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache

import sqlalchemy as sa

from core.config import DATABASE_URL


def now():
    return datetime.now(timezone.utc)


def aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)  # SQLite drops the zone


# Supabase's session pooler gives each connection its own server one, 15 by default. A release runs two servers for a
# minute and the collector takes one more: 7 + 7 + 1. More does not help: with 5 connections the server's own
# work, not the database, is the limit.
POOL_SIZE, POOL_OVERFLOW = 5, 2
POOL_TIMEOUT = 5  # seconds a request waits for a connection before it answers 503

# For the site only. Its slowest query takes under a second; a stuck one must not keep a connection, or a lock on a
# user's row, until the server restarts. The collector and the migrations have no such limits.
WEB_LIMITS = {'statement_timeout': '15s', 'lock_timeout': '5s', 'idle_in_transaction_session_timeout': '30s'}
_web_limits = False


def use_web_limits() -> None:
    """Called when the site starts, before its first connection."""
    global _web_limits
    _web_limits = True


@lru_cache(maxsize=1)
def get_engine():
    if not DATABASE_URL:
        raise RuntimeError('DATABASE_URL is required. Apply Alembic migrations before startup.')
    url = sa.make_url(DATABASE_URL)
    if url.get_backend_name() not in {'postgresql', 'postgres'}:
        raise RuntimeError('CareerFlow requires PostgreSQL.')
    query = dict(url.query)
    if query.get('sslmode', 'require') not in {'require', 'verify-ca', 'verify-full'}:
        raise RuntimeError('PostgreSQL SSL is required.')
    query.setdefault('sslmode', 'require')
    engine = sa.create_engine(url.set(drivername='postgresql+psycopg', query=query), pool_size=POOL_SIZE,
        max_overflow=POOL_OVERFLOW, pool_timeout=POOL_TIMEOUT, pool_pre_ping=True, pool_recycle=300, hide_parameters=True,
        connect_args={'connect_timeout': 10, 'keepalives_idle': 30, 'keepalives_interval': 10, 'keepalives_count': 3})
    if _web_limits:
        @sa.event.listens_for(engine, 'connect')
        def limit_connection(connection, _record):
            with connection.cursor() as cursor:
                for setting, value in WEB_LIMITS.items():
                    cursor.execute(f"SET {setting} = '{value}'")
            connection.commit()
    return engine


@contextmanager
def get_connection():
    with get_engine().begin() as conn:
        yield conn
