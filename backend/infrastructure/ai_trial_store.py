"""Server-owned Gemini preview; PostgreSQL serializes every budget reservation."""
import hashlib
from datetime import timedelta
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from infrastructure import database as db, tables
from core.errors import ServiceError
from core.settings import PREVIEW_MODELS, PreviewSettings

MODELS = PREVIEW_MODELS
UNAVAILABLE = 'Free AI preview is temporarily unavailable. You can still use career recommendations or connect your own AI provider key.'


def demo_api_key():
    return PreviewSettings().api_key


def settings():
    config = PreviewSettings()
    return config.enabled, config.gemini_demo_model, config.gemini_demo_free_messages, config.gemini_demo_global_daily_limit


def error(code, status=503):
    raise ServiceError(status, {'code': code, 'message': UNAVAILABLE})


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def identity(conn, user):
    if not user:
        error('trial_sign_in_required', 401)
    key = digest('user:' + user['id'])
    conn.execute(insert(tables.ai_trial_usage).values(identity=key, user_id=user['id'], used=0)
                 .on_conflict_do_nothing(index_elements=['identity']))
    return key


def budget_lock(conn, current):
    conn.execute(insert(tables.ai_trial_budget).values(id='gemini', day=current.date(), attempts=0).on_conflict_do_nothing())
    row = conn.execute(sa.select(tables.ai_trial_budget).where(tables.ai_trial_budget.c.id == 'gemini').with_for_update()).mappings().one()
    if row['day'] < current.date():
        conn.execute(tables.ai_trial_budget.update().values(day=current.date(), attempts=0).where(tables.ai_trial_budget.c.id == 'gemini'))
        return 0
    return row['attempts']


def ip_limit(conn, request, current):
    key = digest(current.date().isoformat() + ':' + request.client.host)
    conn.execute(tables.ai_trial_ip.delete().where(tables.ai_trial_ip.c.window < current - timedelta(days=1)))
    row = conn.execute(sa.select(tables.ai_trial_ip).where(tables.ai_trial_ip.c.identity == key)).mappings().first()
    if row and row['window'].replace(tzinfo=current.tzinfo) > current - timedelta(minutes=1):
        if row['attempts'] >= 10:
            error('trial_rate_limited', 429)
        conn.execute(tables.ai_trial_ip.update().where(tables.ai_trial_ip.c.identity == key).values(attempts=row['attempts'] + 1))
    else:
        conn.execute(insert(tables.ai_trial_ip).values(identity=key, window=current, attempts=1)
                     .on_conflict_do_update(index_elements=['identity'], set_={'window': current, 'attempts': 1}))


def status(request, response, user):
    enabled, model, total, daily = settings()
    if not enabled:
        return {'available': False, 'remaining': 0, 'total': max(0, total), 'provider': 'gemini'}
    with db.get_connection() as conn:
        current = db.now()
        attempts = budget_lock(conn, current)
        ip_limit(conn, request, current)
        key = identity(conn, user)
        used = conn.execute(sa.select(tables.ai_trial_usage.c.used).where(tables.ai_trial_usage.c.identity == key)).scalar_one()
    return {'available': attempts < daily, 'remaining': max(0, total - used), 'total': total, 'provider': 'gemini', 'model': model}


def reserve(request, response, user):
    enabled, model, total, daily = settings()
    if not enabled:
        error('trial_unavailable')
    with db.get_connection() as conn:
        current = db.now()
        attempts = budget_lock(conn, current)
        if attempts >= daily:
            error('trial_unavailable')
        ip_limit(conn, request, current)
        key = identity(conn, user)
        row = conn.execute(sa.select(tables.ai_trial_usage).where(tables.ai_trial_usage.c.identity == key).with_for_update()).mappings().one()
        if row['used'] >= total:
            error('trial_exhausted', 429)
        active = conn.execute(sa.select(sa.func.count()).select_from(tables.ai_trial_usage).where(tables.ai_trial_usage.c.lease_until > current)).scalar_one()
        if active >= 2 or (row['lease_until'] and row['lease_until'].replace(tzinfo=current.tzinfo) > current):
            error('trial_busy', 429)
        reservation = str(uuid4())
        conn.execute(tables.ai_trial_usage.update().where(tables.ai_trial_usage.c.identity == key).values(
            used=row['used'] + 1, reservation=reservation, lease_until=current + timedelta(seconds=90)))
        conn.execute(tables.ai_trial_budget.update().where(tables.ai_trial_budget.c.id == 'gemini').values(attempts=attempts + 1))
    return key, reservation, total - row['used'] - 1, model


def close_for_today():
    """Spend the rest of today's global budget, e.g. when the provider says the key is out of quota or credit.

    Everyone then sees the preview as unavailable until tomorrow instead of each person losing a try to a failure.
    """
    _, _, _, daily = settings()
    with db.get_connection() as conn:
        budget_lock(conn, db.now())
        conn.execute(tables.ai_trial_budget.update().where(tables.ai_trial_budget.c.id == 'gemini').values(attempts=daily))


def finish(key, reservation, *, refund=False):
    with db.get_connection() as conn:
        conn.execute(tables.ai_trial_usage.update().where(tables.ai_trial_usage.c.identity == key,
            tables.ai_trial_usage.c.reservation == reservation).values(reservation=None, lease_until=None,
                used=tables.ai_trial_usage.c.used - int(refund)))


