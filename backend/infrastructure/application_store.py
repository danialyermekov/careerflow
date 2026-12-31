"""Vacancies a user applied to."""
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from infrastructure import database
from infrastructure.tables import job_application_events, job_applications, users

MAX_APPLICATIONS = 1000  # per user
MANUAL_DEDUP_WINDOW = timedelta(seconds=60)


def _application_out(row, events: list[dict]) -> dict:
    data = dict(row)
    data.pop('user_id', None)
    for key in ('applied_at', 'created_at', 'updated_at'):
        data[key] = data[key].isoformat()
    data['published_at'] = data['published_at'].isoformat() if data.get('published_at') else None
    data.pop('reminded_at', None)
    data['skills'] = list(data['skills'] or [])
    data['history'] = [{'status': event['status'], 'at': event['created_at'].isoformat()} for event in events]
    return data


def list_job_applications(user_id: str) -> list[dict]:
    with database.get_connection() as conn:
        rows = conn.execute(sa.select(job_applications).where(job_applications.c.user_id == user_id)
                            .order_by(job_applications.c.updated_at.desc())).mappings().all()
        ids = [row['id'] for row in rows]
        events = conn.execute(sa.select(job_application_events).where(job_application_events.c.application_id.in_(ids))
                              .order_by(job_application_events.c.created_at)).mappings().all() if ids else []
    by_application: dict[str, list[dict]] = {}
    for event in events:
        by_application.setdefault(event['application_id'], []).append(dict(event))
    return [_application_out(row, by_application.get(row['id'], [])) for row in rows]


def list_application_outcomes(user_id: str) -> list[dict]:
    """What the tracker's summary counts, without titles, links and descriptions."""
    with database.get_connection() as conn:
        rows = conn.execute(sa.select(job_applications.c.id, job_applications.c.status, job_applications.c.reason, job_applications.c.skills)
                            .where(job_applications.c.user_id == user_id)).mappings().all()
        events = conn.execute(sa.select(job_application_events.c.application_id, job_application_events.c.status)
                              .join(job_applications, job_applications.c.id == job_application_events.c.application_id)
                              .where(job_applications.c.user_id == user_id)).all()
    history: dict[str, list[dict]] = {}
    for application_id, status in events:
        history.setdefault(application_id, []).append({'status': status})
    return [{**row, 'history': history.get(row['id'], [])} for row in rows]


def create_job_application(user_id: str, values: dict) -> tuple[dict | None, bool]:
    """(application, created). An application for a posting the user already tracks is returned as it is; None when
    the user reached MAX_APPLICATIONS."""
    with database.get_connection() as conn:
        conn.execute(sa.select(users.c.id).where(users.c.id == user_id).with_for_update()).first()
        at = database.now()
        if values.get('source'):
            existing = conn.execute(sa.select(job_applications.c.id).where(
                job_applications.c.user_id == user_id, job_applications.c.source == values['source'],
                job_applications.c.source_id == values['source_id'])).scalar()
            if existing:
                return _get_application(conn, existing), False
        else:
            existing = conn.execute(sa.select(job_applications.c.id).where(
                job_applications.c.user_id == user_id,
                job_applications.c.source.is_(None),
                job_applications.c.title == values.get('title'),
                job_applications.c.company == values.get('company'),
                job_applications.c.url == values.get('url'),
                job_applications.c.created_at >= at - MANUAL_DEDUP_WINDOW,
            ).order_by(job_applications.c.created_at.desc()).limit(1)).scalar()
            if existing:
                return _get_application(conn, existing), False
        count = conn.scalar(sa.select(sa.func.count()).select_from(job_applications).where(job_applications.c.user_id == user_id))
        if (count or 0) >= MAX_APPLICATIONS:
            return None, False
        application_id = str(uuid4())
        try:
            with conn.begin_nested():
                conn.execute(job_applications.insert().values(id=application_id, user_id=user_id, created_at=at, updated_at=at,
                                                               **{'applied_at': at, **values}))
                conn.execute(job_application_events.insert().values(id=str(uuid4()), application_id=application_id,
                                                                    status=values['status'], created_at=at))
        except IntegrityError:
            if values.get('source'):
                existing = conn.execute(sa.select(job_applications.c.id).where(
                    job_applications.c.user_id == user_id, job_applications.c.source == values['source'],
                    job_applications.c.source_id == values['source_id'])).scalar()
                if existing:
                    return _get_application(conn, existing), False
            raise
        return _get_application(conn, application_id), True


def _get_application(conn, application_id: str) -> dict | None:
    row = conn.execute(sa.select(job_applications).where(job_applications.c.id == application_id)).mappings().first()
    if not row:
        return None
    events = conn.execute(sa.select(job_application_events).where(job_application_events.c.application_id == application_id)
                          .order_by(job_application_events.c.created_at)).mappings().all()
    return _application_out(row, [dict(event) for event in events])


def _owned_application(conn, application_id: str, user_id: str):
    try:
        application_id = str(UUID(application_id))
    except ValueError:
        return None
    return conn.execute(sa.select(job_applications).where(job_applications.c.id == application_id,
                                                          job_applications.c.user_id == user_id).with_for_update()).mappings().first()


class NoteChanged(Exception):
    """The note was changed elsewhere since the user began writing."""


def update_job_application(application_id: str, user_id: str, changes: dict) -> dict | None:
    """Apply `changes` (status, reason, note, applied_at) to one of the user's applications; a new status is recorded
    in its history. None when the application is not the user's. `note_was` in the changes is the note the new one was
    written over: NoteChanged when it is neither saved now nor the same as the new one."""
    changes = dict(changes)
    checked, note_was = 'note_was' in changes, changes.pop('note_was', None)
    with database.get_connection() as conn:
        row = _owned_application(conn, application_id, user_id)
        if not row:
            return None
        if checked and 'note' in changes and (row['note'] or None) not in (note_was, changes['note']):
            raise NoteChanged
        at = database.now()
        if changes.get('status') and changes['status'] != row['status']:
            conn.execute(job_application_events.insert().values(id=str(uuid4()), application_id=row['id'],
                                                                status=changes['status'], created_at=at))
        if changes.get('status', row['status']) != 'rejected':
            changes = {**changes, 'reason': None}  # a reason belongs to a rejection only
        conn.execute(job_applications.update().where(job_applications.c.id == row['id']).values(updated_at=at, **changes))
        return _get_application(conn, row['id'])


def mark_application_reminded(application_id: str, at: datetime) -> None:
    with database.get_connection() as conn:
        conn.execute(job_applications.update().where(job_applications.c.id == application_id).values(reminded_at=at))


def list_applications_for_reminders(user_id: str) -> list[dict]:
    """The user's applications with the time of their last reminder, which the site's list leaves out."""
    reminded = dict(_reminded_at(user_id))
    return [{**item, 'reminded_at': reminded.get(item['id'])} for item in list_job_applications(user_id)]


def _reminded_at(user_id: str):
    with database.get_connection() as conn:
        for row in conn.execute(sa.select(job_applications.c.id, job_applications.c.reminded_at)
                                .where(job_applications.c.user_id == user_id)):
            yield row[0], database.aware(row[1]) if row[1] else None


def delete_job_application(application_id: str, user_id: str) -> bool:
    with database.get_connection() as conn:
        row = _owned_application(conn, application_id, user_id)
        if not row:
            return False
        conn.execute(job_applications.delete().where(job_applications.c.id == row['id']))
        return True
