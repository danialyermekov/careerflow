"""Telegram webhook for the weekly digest bot. Without TELEGRAM_BOT_TOKEN the route answers 404."""
import hmac

import httpx
from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.exc import SQLAlchemyError

from application.telegram_bot import Store, handle_update, webhook_secret
from core.logging import log_failure
from core.settings import get_settings
from infrastructure import database

router = APIRouter()


def answer_callback(token: str, callback_id: str) -> None:
    """Stop the spinner on a pressed button. The webhook's response already edits the message, and it can carry
    only one method, so this one goes out as a request; a failure only leaves the spinner on a little longer."""
    try:
        httpx.post(f'https://api.telegram.org/bot{token}/answerCallbackQuery', json={'callback_query_id': callback_id},
                   timeout=5)
    except httpx.HTTPError:
        pass
store = Store(save=lambda chat_id, profession, lang: database.save_telegram_subscription(chat_id, profession, lang),
              delete=lambda chat_id: database.delete_telegram_subscription(chat_id))


@router.get('/telegram/bot', include_in_schema=False)
def telegram_bot():
    """The bot's username for the site's "Follow in Telegram" button; null while the bot is not configured."""
    settings = get_settings()
    configured = settings.telegram_bot_token.get_secret_value() and settings.telegram_bot_username
    return {'username': settings.telegram_bot_username.lstrip('@') if configured else None}


@router.post('/telegram/webhook', include_in_schema=False)
async def telegram_webhook(request: Request, background: BackgroundTasks,
                           secret: str = Header('', alias='X-Telegram-Bot-Api-Secret-Token')):
    token = get_settings().telegram_bot_token.get_secret_value()
    if not token:
        raise HTTPException(404, 'Not found.')
    if not hmac.compare_digest(secret, webhook_secret(token)):
        raise HTTPException(403, 'Forbidden.')
    try:
        update = await request.json()
    except ValueError:
        return Response(status_code=200)
    if not isinstance(update, dict):
        return Response(status_code=200)
    try:
        reply = handle_update(update, store)
    except (SQLAlchemyError, RuntimeError) as error:
        # Telegram retries a failed delivery; a short outage should not lose the subscription.
        log_failure('Telegram webhook', error)
        raise HTTPException(503, 'Unavailable.') from None
    callback_id = (update.get('callback_query') or {}).get('id')
    if callback_id:
        background.add_task(answer_callback, token, str(callback_id))
    return JSONResponse(reply) if reply else Response(status_code=200)
