"""Feedback, its votes, and anonymous usage events."""
from datetime import datetime
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from infrastructure import database
from infrastructure.tables import ROADMAP_KEYS, feedback, feedback_votes, usage_events


def insert_usage_events(rows: list[dict]) -> None:
    with database.get_engine().begin() as conn:
        conn.execute(sa.insert(usage_events), [{'id': str(uuid4()), **row} for row in rows])


def list_usage_events(since: datetime) -> list[dict]:
    query = sa.select(usage_events.c.name, usage_events.c.visitor, usage_events.c.page, usage_events.c.detail,
                      usage_events.c.created_at).where(usage_events.c.created_at >= since)
    with database.get_engine().connect() as conn:
        return [dict(row._mapping) for row in conn.execute(query)]


def purge_usage_events(before: datetime, connection: sa.Connection) -> int:
    return connection.execute(sa.delete(usage_events).where(usage_events.c.created_at < before)).rowcount or 0


def save_feedback(payload, user_id=None):
    from core.config import DEVELOPER_USER_IDS
    kind = payload['type']
    with database.get_connection() as conn:
        conn.execute(feedback.insert().values(id=str(uuid4()), user_id=user_id, created_at=database.now(), updated_at=database.now(),
            category={'review': 'general', 'feature': 'suggestion', 'bug': 'bug'}[kind],
            origin='developer' if user_id in DEVELOPER_USER_IDS else 'unverified',
            development_status='suggested' if kind == 'feature' else None, **payload))


def _public_feedback():
    return sa.and_(feedback.c.public_consent.is_(True), feedback.c.moderation_status == 'approved',
        feedback.c.type.in_(['review', 'feature']), feedback.c.origin.in_(['community', 'developer']))


def list_public_feedback(kind, user_id=None, offset=0, limit=20, roadmap_only=False):
    vote_count = sa.select(sa.func.count()).where(feedback_votes.c.feedback_id == feedback.c.id).scalar_subquery()
    voted = sa.exists().where(feedback_votes.c.feedback_id == feedback.c.id, feedback_votes.c.user_id == user_id) if user_id else sa.false()
    # Public identity is deliberately Anonymous; publication consent covers the text, not account metadata.
    query = sa.select(feedback.c.id, feedback.c.type, feedback.c.title, feedback.c.message, feedback.c.rating,
        feedback.c.created_at, feedback.c.development_status, feedback.c.roadmap_key,
        (feedback.c.origin == 'developer').label('developer_feedback'), vote_count.label('votes'), voted.label('voted'))
    query = query.where(_public_feedback(), feedback.c.type == kind)
    if roadmap_only:
        query = query.where(feedback.c.roadmap_key.is_not(None))
    with database.get_connection() as conn:
        rows = conn.execute(query.order_by(feedback.c.created_at.desc(), feedback.c.id).offset(offset).limit(limit + 1)).mappings().all()
    return {'items': [dict(row, display_name='Anonymous') for row in rows[:limit]], 'has_more': len(rows) > limit}


def set_feedback_vote(feedback_id, user_id, voted):
    with database.get_connection() as conn:
        row = conn.execute(sa.select(feedback.c.id).where(feedback.c.id == feedback_id, _public_feedback(),
            feedback.c.type == 'feature').with_for_update()).first()
        if row is None:
            return None
        if voted:
            conn.execute(insert(feedback_votes).values(id=str(uuid4()), feedback_id=feedback_id, user_id=user_id, created_at=database.now())
                .on_conflict_do_nothing(index_elements=['feedback_id', 'user_id']))
        else:
            conn.execute(feedback_votes.delete().where(feedback_votes.c.feedback_id == feedback_id, feedback_votes.c.user_id == user_id))
        count = conn.scalar(sa.select(sa.func.count()).select_from(feedback_votes).where(feedback_votes.c.feedback_id == feedback_id))
    return {'votes': count, 'voted': voted}


def moderate_feedback(feedback_id, action, *, origin=None, status=None, roadmap_key=None, note=''):
    from core.config import DEVELOPER_USER_IDS
    with database.get_connection() as conn:
        row = conn.execute(sa.select(feedback).where(feedback.c.id == feedback_id).with_for_update()).mappings().first()
        if row is None:
            raise ValueError('Feedback not found.')
        values = {'updated_at': database.now()}
        if action == 'approve':
            if not row['type'] or not row['public_consent'] or row['type'] == 'bug':
                raise ValueError('Only typed reviews/features with publication consent may be approved.')
            if origin not in {'community', 'developer', 'test'} or not note.strip():
                raise ValueError('Explicit origin and a moderation note are required.')
            if (row['user_id'] in DEVELOPER_USER_IDS or row['origin'] in {'developer', 'test'}) and origin == 'community':
                raise ValueError('Developer/test feedback cannot be relabeled as community feedback.')
            values.update(moderation_status='approved', origin=origin, moderation_note=note[:2000])
        elif action in {'reject', 'remove'}:
            values['moderation_status'] = 'rejected'
        elif action == 'status':
            if row['type'] != 'feature' or status not in {'suggested', 'planned', 'in_progress', 'released'} or not note.strip():
                raise ValueError('Feature status requires a valid status and verification note.')
            values.update(development_status=status, moderation_note=note[:2000])
        elif action == 'link':
            if row['type'] != 'feature' or roadmap_key not in ROADMAP_KEYS:
                raise ValueError('Use a known roadmap key for a feature suggestion.')
            values['roadmap_key'] = roadmap_key
        else:
            raise ValueError('Unknown moderation action.')
        conn.execute(feedback.update().where(feedback.c.id == feedback_id).values(**values))
