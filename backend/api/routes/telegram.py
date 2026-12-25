"""Telegram webhook for the bot, and linking a chat to an account for application reminders.

Without TELEGRAM_BOT_TOKEN the webhook answers 404 and a chat cannot be linked."""
import hmac
import secrets
from dataclasses import replace
from datetime import timedelta

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from sqlalchemy.exc import SQLAlchemyError

from api.auth import require_user
from api.routes.vacancies import MARKETS
from application.telegram_bot import JUNIORS, LINK_PREFIX, Store, followed_market, handle_update, link_code_hash, webhook_secret
from core.logging import log_failure
from core.settings import get_settings
from domain.postings import is_junior
from infrastructure import application_store, database, market_store, telegram_store
from ingestion.telegram_digest import DAYS, new_sources, summarise

router = APIRouter()
LINK_CODE_TTL = timedelta(minutes=15)


def answer_callback(token: str, callback_id: str) -> None:
    """Stop the spinner on a pressed button. The webhook's response already edits the message, and it can carry
    only one method, so this one goes out as a request; a failure only leaves the spinner on a little longer."""
    try:
        httpx.post(f'https://api.telegram.org/bot{token}/answerCallbackQuery', json={'callback_query_id': callback_id},
                   timeout=5)
    except httpx.HTTPError:
        pass


def linked_application(chat_id: int, application_id: str, status: str | None) -> dict | None:
    """An application of the account linked to the chat, after setting `status` if one is given."""
    user_id = telegram_store.telegram_link_user(chat_id)
    if not user_id:
        return None
    if status:
        return application_store.update_job_application(application_id, user_id, {'status': status})
    return next((item for item in application_store.list_job_applications(user_id) if item['id'] == application_id), None)


def week_now(followed: str) -> tuple[dict, list[dict]]:
    """What the weekly digest says (ingestion.telegram_digest.followed_week), from the data the site keeps in memory."""
    country, profession = followed_market(followed)
    history, postings = MARKETS[country]
    juniors = profession == JUNIORS
    market = history.get(None if juniors else profession, DAYS, None, 'junior' if juniors else None)
    rows = postings.open_postings(None if juniors else profession)
    now = database.now()
    extras, fresh = summarise([row for row in rows if is_junior(row)] if juniors else rows, now - timedelta(days=DAYS))
    if juniors:  # every posting here is open to juniors: no separate line or list
        extras = {'salary': extras['salary']}
    added = new_sources(market_store.list_source_first_seen(country), market['series'], (now - timedelta(days=DAYS - 1)).date(), now.date())
    return {**market, **extras, 'new_sources': added}, fresh


def followed(chat_id: int) -> str | None:
    subscription = telegram_store.get_telegram_subscription(chat_id)
    return subscription['profession'] if subscription else None


store = Store(save=lambda chat_id, profession, lang: telegram_store.save_telegram_subscription(chat_id, profession, lang),
              delete=lambda chat_id: telegram_store.delete_telegram_subscription(chat_id),
              link=lambda code_hash, chat_id, lang: telegram_store.redeem_telegram_link_code(code_hash, chat_id, lang) is not None,
              unlink=lambda chat_id: telegram_store.delete_telegram_link(chat_id=chat_id),
              application=linked_application, followed=followed, week=week_now)


def _bot_username() -> str | None:
    settings = get_settings()
    configured = settings.telegram_bot_token.get_secret_value() and settings.telegram_bot_username
    return settings.telegram_bot_username.lstrip('@') if configured else None


def _unavailable(error: Exception) -> HTTPException:
    log_failure('Telegram link', error)
    return HTTPException(503, 'Telegram reminders are unavailable right now.')


@router.get('/telegram/link')
def telegram_link(user=Depends(require_user)):
    """Whether the user's account has a Telegram chat for application reminders."""
    try:
        linked = telegram_store.get_telegram_link(user['id']) is not None
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    return {'linked': linked, 'available': _bot_username() is not None}


@router.post('/telegram/link')
def start_telegram_link(user=Depends(require_user)):
    """A bot link with a one-time code; opening it and pressing Start links the chat. The code lasts 15 minutes."""
    username = _bot_username()
    if not username:
        raise HTTPException(404, 'The Telegram bot is not configured.')
    code = secrets.token_urlsafe(24)
    try:
        telegram_store.create_telegram_link_code(user['id'], link_code_hash(code), database.now() + LINK_CODE_TTL)
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    return {'url': f'https://t.me/{username}?start={LINK_PREFIX}{code}', 'expires_in': int(LINK_CODE_TTL.total_seconds())}


@router.delete('/telegram/link', status_code=204)
def delete_telegram_link(user=Depends(require_user)):
    try:
        telegram_store.delete_telegram_link(user_id=user['id'])
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    return Response(status_code=204)


@router.get('/telegram/bot', include_in_schema=False)
def telegram_bot():
    """The bot's username for the site's "Follow in Telegram" button; null while the bot is not configured."""
    return {'username': _bot_username()}


@router.post('/telegram/webhook', include_in_schema=False)
async def telegram_webhook(request: Request, background: BackgroundTasks,
                           secret: str = Header('', alias='X-Telegram-Bot-Api-Secret-Token')):
    token = get_settings().telegram_bot_token.get_secret_value()
    if not token:
        raise HTTPException(404, 'Not found.')
    if not hmac.compare_digest(secret.encode(), webhook_secret(token).encode()):
        raise HTTPException(403, 'Forbidden.')
    try:
        update = await request.json()
    except ValueError:
        return Response(status_code=200)
    if not isinstance(update, dict):
        return Response(status_code=200)
    try:
        # The database is read off the event loop, or every other visitor would wait for it.
        reply = await run_in_threadpool(handle_update, update, replace(store, origin=getattr(get_settings(), 'canonical_origin', '')))
    except (SQLAlchemyError, RuntimeError) as error:
        # Telegram retries a failed delivery; a short outage should not lose the subscription.
        log_failure('Telegram webhook', error)
        raise HTTPException(503, 'Unavailable.') from None
    callback_id = (update.get('callback_query') or {}).get('id')
    if callback_id:
        background.add_task(answer_callback, token, str(callback_id))
    return JSONResponse(reply) if reply else Response(status_code=200)
