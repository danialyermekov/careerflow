"""Saved vacancy searches."""
from datetime import datetime
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from infrastructure import database
from infrastructure.tables import saved_searches, users

MAX_SAVED_SEARCHES = 10


def _saved_search_out(row) -> dict:
    return {
        'id': str(row['id']),
        'user_id': str(row['user_id']),
        'name': row['name'],
        'filters': dict(row['filters'] or {}),
        'notify_telegram': bool(row['notify_telegram']),
        'last_seen_at': database.aware(row['last_seen_at']),
        'last_notified_at': database.aware(row['last_notified_at']) if row['last_notified_at'] else None,
        'created_at': database.aware(row['created_at']),
    }


def _owned_saved_search(conn, search_id: str, user_id: str):
    try:
        search_id = str(UUID(search_id))
    except ValueError:
        return None
    return conn.execute(
        sa.select(saved_searches).where(saved_searches.c.id == search_id, saved_searches.c.user_id == user_id)
    ).mappings().first()


def list_saved_searches(user_id: str) -> list[dict]:
    with database.get_connection() as conn:
        rows = conn.execute(
            sa.select(saved_searches).where(saved_searches.c.user_id == user_id)
            .order_by(saved_searches.c.created_at.desc())
        ).mappings().all()
    return [_saved_search_out(row) for row in rows]


def get_saved_search(search_id: str, user_id: str) -> dict | None:
    with database.get_connection() as conn:
        row = _owned_saved_search(conn, search_id, user_id)
    return _saved_search_out(row) if row else None


def create_saved_search(user_id: str, name: str, filters: dict, notify_telegram: bool = False, seen_at: datetime | None = None) -> tuple[dict | None, str | None]:
    with database.get_connection() as conn:
        conn.execute(sa.select(users.c.id).where(users.c.id == user_id).with_for_update()).first()
        count = conn.scalar(sa.select(sa.func.count()).select_from(saved_searches).where(saved_searches.c.user_id == user_id))
        if (count or 0) >= MAX_SAVED_SEARCHES:
            return None, 'limit'
        duplicate = conn.scalar(
            sa.select(saved_searches.c.id).where(saved_searches.c.user_id == user_id, saved_searches.c.name == name)
        )
        if duplicate:
            return None, 'duplicate'
        at = database.now()
        search_id = str(uuid4())
        try:
            with conn.begin_nested():
                conn.execute(saved_searches.insert().values(
                    id=search_id, user_id=user_id, name=name, filters=filters,
                    notify_telegram=bool(notify_telegram), last_seen_at=seen_at or at, last_notified_at=None, created_at=at,
                ))
        except IntegrityError:
            return None, 'duplicate'
        row = conn.execute(sa.select(saved_searches).where(saved_searches.c.id == search_id)).mappings().first()
    return (_saved_search_out(row), None) if row else (None, 'error')


def update_saved_search(search_id: str, user_id: str, changes: dict) -> tuple[dict | None, str | None]:
    with database.get_connection() as conn:
        row = _owned_saved_search(conn, search_id, user_id)
        if not row:
            return None, 'not_found'
        if 'name' in changes and changes['name'] != row['name']:
            duplicate = conn.scalar(
                sa.select(saved_searches.c.id).where(
                    saved_searches.c.user_id == user_id,
                    saved_searches.c.name == changes['name'],
                    saved_searches.c.id != row['id'],
                )
            )
            if duplicate:
                return None, 'duplicate'
        if changes:
            conn.execute(saved_searches.update().where(saved_searches.c.id == row['id']).values(**changes))
        updated = conn.execute(sa.select(saved_searches).where(saved_searches.c.id == row['id'])).mappings().first()
    return (_saved_search_out(updated), None) if updated else (None, 'not_found')


def delete_saved_search(search_id: str, user_id: str) -> bool:
    with database.get_connection() as conn:
        row = _owned_saved_search(conn, search_id, user_id)
        if not row:
            return False
        conn.execute(saved_searches.delete().where(saved_searches.c.id == row['id']))
        return True


def mark_saved_search_seen(search_id: str, user_id: str, at: datetime | None = None) -> dict | None:
    with database.get_connection() as conn:
        row = _owned_saved_search(conn, search_id, user_id)
        if not row:
            return None
        seen_at = at or database.now()
        conn.execute(saved_searches.update().where(saved_searches.c.id == row['id']).values(last_seen_at=seen_at))
        updated = conn.execute(sa.select(saved_searches).where(saved_searches.c.id == row['id'])).mappings().first()
    return _saved_search_out(updated) if updated else None


def list_notifiable_saved_searches(user_ids: list[str]) -> list[dict]:
    if not user_ids:
        return []
    with database.get_connection() as conn:
        rows = conn.execute(
            sa.select(saved_searches).where(
                saved_searches.c.user_id.in_(user_ids),
                saved_searches.c.notify_telegram.is_(True),
            ).order_by(saved_searches.c.created_at)
        ).mappings().all()
    return [_saved_search_out(row) for row in rows]


def mark_saved_search_notified(search_id: str, at: datetime) -> None:
    with database.get_connection() as conn:
        conn.execute(saved_searches.update().where(saved_searches.c.id == search_id).values(last_notified_at=at))
