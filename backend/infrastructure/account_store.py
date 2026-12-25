"""A user's row, saved results and the learning plan in them."""
from datetime import datetime
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from infrastructure import database
from infrastructure.tables import preferences, sessions, users

MAX_RECOMMENDATIONS = 50  # kept per user


def ensure_user(identity: dict) -> bool:
    """Create the user's row or update their name, when needed. Returns whether the account is being deleted."""
    with database.get_connection() as conn:
        row = conn.execute(sa.select(users.c.display_name, users.c.deletion_pending).where(users.c.id == identity['id'])).first()
        if row is not None and row.display_name == identity['display_name']:
            return bool(row.deletion_pending)
        stmt = insert(users).values(id=identity['id'], display_name=identity['display_name'], created_at=database.now(), updated_at=database.now())
        conn.execute(stmt.on_conflict_do_update(index_elements=[users.c.id], set_={'display_name': identity['display_name'], 'updated_at': database.now()}))
        return bool(row is not None and row.deletion_pending)


def is_deleting(user_id):
    with database.get_connection() as conn:
        return bool(conn.scalar(sa.select(users.c.deletion_pending).where(users.c.id == user_id)))


def _owned(conn, session_id, user_id, lock=False):
    """The user's result; with `lock`, only its id and progress, for a change: the whole of it is 65 KB."""
    try:
        session_id = str(UUID(session_id))
    except ValueError:
        return None
    columns = (sessions.c.id, sessions.c.progress_json) if lock else (sessions,)
    query = sa.select(*columns).where(sessions.c.id == session_id, sessions.c.user_id == user_id)
    return conn.execute(query.with_for_update() if lock else query).mappings().first()


def save_recommendation_session(*, session_id, user_id, profile, result_payload):
    """One row: the whole result is in `result_json`. The oldest results of a user over MAX_RECOMMENDATIONS go."""
    stamp = database.now()
    with database.get_connection() as conn:
        conn.execute(sessions.insert().values(
            id=session_id, user_id=user_id, top_profession=result_payload['top_profession'],
            alternative_profession=result_payload.get('alternative_profession'), profile_json=profile,
            result_json=result_payload, context='', progress_json={}, created_at=stamp, updated_at=stamp))
        latest = (sa.select(sessions.c.id).where(sessions.c.user_id == user_id)
                  .order_by(sessions.c.updated_at.desc()).limit(MAX_RECOMMENDATIONS))
        conn.execute(sessions.delete().where(sessions.c.user_id == user_id, sessions.c.id.not_in(latest.scalar_subquery())))


def list_recommendation_history(user_id, limit=12):
    """What a list of results shows. Whole results, 20-30 KB each, are read one at a time (get_recommendation_state)."""
    columns = [getattr(sessions.c, name) for name in ('id', 'top_profession', 'profile_json', 'progress_json', 'created_at', 'updated_at')]
    query = (sa.select(*columns, sessions.c.result_json['final_scores'].label('final_scores'))
             .where(sessions.c.user_id == user_id).order_by(sessions.c.updated_at.desc()).limit(limit))
    with database.get_connection() as conn:
        rows = conn.execute(query).mappings().all()
    return [{'id': row['id'], 'createdAt': row['created_at'].isoformat(), 'updatedAt': row['updated_at'].isoformat(),
        'top_profession': row['top_profession'], 'selectedProfession': row['progress_json'].get('selectedProfession') or row['top_profession'],
        'skillsCount': len((row['profile_json'] or {}).get('skills') or []),
        'results': {'session_id': row['id'], 'top_profession': row['top_profession'], 'final_scores': row['final_scores'] or {},
                    '_formData': row['profile_json'] or {}},
        'progress': {'done': row['progress_json'].get('doneSkills', []),
        'categoryOrder': row['progress_json'].get('categoryOrder', []), 'skillOrders': row['progress_json'].get('skillOrders', {})}} for row in rows]


def latest_profile(user_id) -> dict | None:
    """Profession, market and skills of the user's most recently updated result: form skills plus roadmap skills marked done."""
    with database.get_connection() as conn:
        row = conn.execute(sa.select(sessions.c.top_profession, sessions.c.profile_json, sessions.c.progress_json)
                           .where(sessions.c.user_id == user_id).order_by(sessions.c.updated_at.desc()).limit(1)).mappings().first()
    if row is None:
        return None
    progress = row['progress_json'] or {}
    skills = [*((row['profile_json'] or {}).get('skills') or []), *(progress.get('doneSkills') or [])]
    return {'profession': progress.get('selectedProfession') or row['top_profession'],
            'country': (row['profile_json'] or {}).get('country') or 'KZ', 'skills': [str(skill) for skill in dict.fromkeys(skills)]}


def get_recommendation_state(session_id, user_id):
    with database.get_connection() as conn:
        row = _owned(conn, session_id, user_id)
        if row is None:
            return None
        filters = conn.scalar(sa.select(preferences.c.filters_json).where(preferences.c.session_id == row['id']))
        return {'results': row['result_json'], 'progress': row['progress_json'], 'filters': filters or {}}


PLAN_DEFAULTS = {'priority': [], 'weeklyHours': None, 'remindWeekly': False}


def update_recommendation_progress(*, session_id, user_id, done_skills, category_order, skill_orders, selected_profession=None,
                                   plan: dict | None = None):
    """Saves the progress. Plan settings (PLAN_DEFAULTS keys) missing from `plan` keep their stored values: a client
    that does not know them, such as an older CLI, must not reset the pace or turn the weekly reminder off."""
    with database.get_connection() as conn:
        owned = _owned(conn, session_id, user_id, lock=True)
        if owned is None:
            return {'saved': False}
        previous = owned['progress_json'] or {}
        settings = {key: (plan or {}).get(key, previous.get(key, default)) for key, default in PLAN_DEFAULTS.items()}
        progress = dict(doneSkills=done_skills, categoryOrder=category_order, skillOrders=skill_orders,
                        selectedProfession=selected_profession, **settings)
        # The last weekly plan reminder is the server's to keep: the page does not send it back.
        reminded = previous.get(PLAN_REMINDED_KEY)
        stored = {**progress, PLAN_REMINDED_KEY: reminded} if reminded else progress
        conn.execute(sessions.update().where(sessions.c.id == session_id, sessions.c.user_id == user_id).values(progress_json=stored, updated_at=database.now()))
        if previous.get('remindWeekly') and not stored.get('remindWeekly'):
            # Turned off here, it is off: an older analysis with the reminder on must not take its place.
            for row in conn.execute(sa.select(sessions.c.id, sessions.c.progress_json).where(
                    sessions.c.user_id == user_id, sessions.c.id != session_id, sessions.c.progress_json['remindWeekly'].as_boolean())).all():
                conn.execute(sessions.update().where(sessions.c.id == row.id).values(progress_json={**row.progress_json, 'remindWeekly': False}))
    return {'saved': True, 'progress': progress}


def save_course_filter_preferences(*, session_id, user_id, filters):
    with database.get_connection() as conn:
        if _owned(conn, session_id, user_id, lock=True) is None:
            return {'saved': False}
        conn.execute(preferences.delete().where(preferences.c.session_id == session_id))
        conn.execute(preferences.insert().values(session_id=session_id, filters_json=filters))
    return {'saved': True, 'filters': filters}


def delete_recommendation_history(user_id):
    with database.get_connection() as conn:
        conn.execute(sessions.delete().where(sessions.c.user_id == user_id))
    return {'deleted': True}


def delete_recommendation_session(session_id: str, user_id: str) -> bool:
    try:
        session_id = str(UUID(session_id))
    except ValueError:
        return False
    with database.get_connection() as conn:
        result = conn.execute(sessions.delete().where(sessions.c.id == session_id, sessions.c.user_id == user_id))
    return bool(result.rowcount)


def begin_account_deletion(user_id):
    with database.get_connection() as conn:
        conn.execute(users.update().where(users.c.id == user_id).values(deletion_pending=True, updated_at=database.now()))


def delete_application_user(user_id):
    with database.get_connection() as conn:
        conn.execute(users.delete().where(users.c.id == user_id))


def latest_profile_skills(user_id: str) -> list[str]:
    """Skills of the user's most recent analysis, as entered."""
    with database.get_connection() as conn:
        profile = conn.scalar(sa.select(sessions.c.profile_json).where(sessions.c.user_id == user_id)
                              .order_by(sessions.c.updated_at.desc()).limit(1))
    return [str(skill) for skill in (profile or {}).get('skills') or [] if skill]


PLAN_REMINDED_KEY = 'planRemindedAt'


def _plan_steps(result: dict, profession: str, progress: dict) -> list[dict]:
    """The roadmap of `profession` in the order the user gave it, with what they marked as done."""
    plan = (result.get('roadmaps_by_profession') or {}).get(profession, {}).get('roadmap_with_courses')
    if plan is None:
        plan = result.get('roadmap_with_courses') if profession == result.get('top_profession') else None
    done = set(progress.get('doneSkills') or [])

    def ordered(names, chosen) -> list[str]:
        names, places = list(names), {name: place for place, name in enumerate(chosen or [])}
        return sorted(names, key=lambda name: places.get(name, names.index(name)))
    return [{'category': category, 'skill': skill, 'is_done': f'{category}::{skill}' in done}
            for category in ordered(plan or {}, progress.get('categoryOrder'))
            for skill in ordered(plan[category], (progress.get('skillOrders') or {}).get(category))]


def list_weekly_plans(user_ids: list[str]) -> list[dict]:
    """For each of `user_ids`, the latest saved analysis whose plan asks for a weekly Telegram reminder: the profession
    picked in it, the profile's skills and market, the plan's steps for that profession and the progress saved with it."""
    if not user_ids:
        return []
    plans = {}
    with database.get_connection() as conn:
        rows = conn.execute(sa.select(sessions.c.id, sessions.c.user_id, sessions.c.top_profession, sessions.c.profile_json,
                                      sessions.c.progress_json).where(
                                sessions.c.user_id.in_(user_ids), sessions.c.progress_json['remindWeekly'].as_boolean())
                            .order_by(sessions.c.updated_at.desc())).mappings().all()
        for row in rows:
            progress = row['progress_json'] or {}
            user_id = str(row['user_id'])
            if user_id in plans:
                continue
            profession = progress.get('selectedProfession') or row['top_profession']
            result = conn.scalar(sa.select(sessions.c.result_json).where(sessions.c.id == row['id'])) or {}
            plans[user_id] = {
                'user_id': user_id, 'session_id': str(row['id']), 'profession': profession,
                'skills': list((row['profile_json'] or {}).get('skills') or []), 'country': (row['profile_json'] or {}).get('country') or 'KZ',
                'steps': _plan_steps(result, profession, progress), 'priority': list(progress.get('priority') or []),
                'weekly_hours': progress.get('weeklyHours'), 'reminded_at': progress.get(PLAN_REMINDED_KEY),
            }
    return list(plans.values())


def mark_plan_reminded(session_id: str, at: datetime) -> None:
    with database.get_connection() as conn:
        progress = conn.scalar(sa.select(sessions.c.progress_json).where(sessions.c.id == session_id).with_for_update())
        if progress is not None:
            conn.execute(sessions.update().where(sessions.c.id == session_id)
                         .values(progress_json={**progress, PLAN_REMINDED_KEY: at.isoformat()}))
