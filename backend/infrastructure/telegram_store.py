"""Telegram chats: subscriptions to a profession and links to an account."""
from datetime import datetime

import sqlalchemy as sa

from infrastructure import database
from infrastructure.tables import telegram_link_codes, telegram_links, telegram_subscriptions


def save_telegram_subscription(chat_id: int, profession: str, lang: str) -> None:
    """Follow one profession from a Telegram chat; following another replaces it."""
    values = {'chat_id': chat_id, 'profession': profession, 'lang': lang, 'created_at': database.now()}
    with database.get_engine().begin() as conn:
        if conn.execute(sa.update(telegram_subscriptions).where(telegram_subscriptions.c.chat_id == chat_id)
                        .values(profession=profession, lang=lang)).rowcount == 0:
            conn.execute(sa.insert(telegram_subscriptions).values(**values))


def delete_telegram_subscription(chat_id: int) -> bool:
    with database.get_engine().begin() as conn:
        return conn.execute(sa.delete(telegram_subscriptions).where(telegram_subscriptions.c.chat_id == chat_id)).rowcount > 0


def get_telegram_subscription(chat_id: int) -> dict | None:
    with database.get_engine().connect() as conn:
        row = conn.execute(sa.select(telegram_subscriptions).where(telegram_subscriptions.c.chat_id == chat_id)).first()
    return dict(row._mapping) if row else None


def list_telegram_subscriptions() -> list[dict]:
    with database.get_engine().connect() as conn:
        return [dict(row._mapping) for row in conn.execute(sa.select(telegram_subscriptions).order_by(telegram_subscriptions.c.chat_id))]


def mark_telegram_sent(chat_id: int, at: datetime) -> None:
    with database.get_engine().begin() as conn:
        conn.execute(sa.update(telegram_subscriptions).where(telegram_subscriptions.c.chat_id == chat_id).values(last_sent_at=at))


def create_telegram_link_code(user_id: str, code_hash: str, expires_at: datetime) -> None:
    """A new code replaces the user's earlier ones."""
    with database.get_connection() as conn:
        conn.execute(telegram_link_codes.delete().where(telegram_link_codes.c.user_id == user_id))
        conn.execute(telegram_link_codes.insert().values(code_hash=code_hash, user_id=user_id, expires_at=expires_at))


def redeem_telegram_link_code(code_hash: str, chat_id: int, lang: str) -> str | None:
    """Link the chat to the code's user and spend the code; the user id, or None for an unknown or expired code.
    The chat leaves any account it was linked to before, and the user any chat."""
    at = database.now()
    with database.get_connection() as conn:
        row = conn.execute(sa.select(telegram_link_codes).where(telegram_link_codes.c.code_hash == code_hash)).mappings().first()
        conn.execute(telegram_link_codes.delete().where(sa.or_(telegram_link_codes.c.code_hash == code_hash,
                                                               telegram_link_codes.c.expires_at <= at)))
        if not row or database.aware(row['expires_at']) <= at:
            return None
        conn.execute(telegram_links.delete().where(sa.or_(telegram_links.c.chat_id == chat_id,
                                                          telegram_links.c.user_id == row['user_id'])))
        conn.execute(telegram_links.insert().values(user_id=row['user_id'], chat_id=chat_id, lang=lang, linked_at=at))
        return row['user_id']


def get_telegram_link(user_id: str) -> dict | None:
    with database.get_connection() as conn:
        row = conn.execute(sa.select(telegram_links).where(telegram_links.c.user_id == user_id)).mappings().first()
    return dict(row) if row else None


def telegram_link_user(chat_id: int) -> str | None:
    with database.get_connection() as conn:
        return conn.scalar(sa.select(telegram_links.c.user_id).where(telegram_links.c.chat_id == chat_id))


def list_telegram_links() -> list[dict]:
    with database.get_connection() as conn:
        return [dict(row) for row in conn.execute(sa.select(telegram_links).order_by(telegram_links.c.linked_at)).mappings()]


def delete_telegram_link(user_id: str | None = None, chat_id: int | None = None) -> bool:
    column, value = (telegram_links.c.user_id, user_id) if user_id is not None else (telegram_links.c.chat_id, chat_id)
    with database.get_connection() as conn:
        return conn.execute(telegram_links.delete().where(column == value)).rowcount > 0
