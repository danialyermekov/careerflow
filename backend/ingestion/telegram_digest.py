"""Weekly Telegram digest: each chat gets the last 7 days of the profession it follows.

Run by .github/workflows/telegram-digest.yml. Without TELEGRAM_BOT_TOKEN it does nothing and exits successfully, so
the workflow stays green until the bot is configured. Each run also (re)registers the webhook at
<CANONICAL_ORIGIN>/telegram/webhook, so running the workflow once by hand after adding the token sets the bot up.

A chat that blocked the bot or was deleted (Telegram answers 403) is unsubscribed. A 429 is waited out once, as
Telegram asks. Each profession's numbers are computed once, however many chats follow it. A chat that got a digest
in the last RESEND_AFTER is skipped, so running the job again after a failure does not send anyone a second copy;
a network error fails that chat only.
"""
import argparse
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

import httpx

from application.market_history import build
from application.profession_pages import salary_summary
from application.telegram_bot import JUNIOR_SHOWN, digest_text, webhook_secret
from domain.postings import is_junior

COUNTRY = 'KZ'
DAYS = 7
OPEN_WINDOW = timedelta(days=30)  # the window the site's open postings come from
API = 'https://api.telegram.org'
PAUSE = 0.05  # Telegram allows about 30 messages a second to different chats
RESEND_AFTER = timedelta(days=6)


class Telegram:
    def __init__(self, token: str, client: httpx.Client, sleep: Callable[[float], None] = time.sleep) -> None:
        self._url = f'{API}/bot{token}'
        self._client = client
        self._sleep = sleep

    def call(self, method: str, payload: dict) -> httpx.Response:
        response = self._client.post(f'{self._url}/{method}', json=payload, timeout=30)
        if response.status_code == 429:
            retry = (response.json().get('parameters') or {}).get('retry_after', 5)
            self._sleep(min(float(retry), 60))
            response = self._client.post(f'{self._url}/{method}', json=payload, timeout=30)
        return response


def market_week(profession: str, today: datetime) -> tuple[dict, list[dict]]:
    """build() over the last DAYS days, with the juniors and salaries of the open postings, and the postings first
    seen in those days, newest first."""
    from infrastructure import database

    totals, skills, snapshot = database.list_market(COUNTRY, profession, (today - timedelta(days=DAYS - 1)).date())
    rows = database.list_recent_vacancies(profession, COUNTRY, today - OPEN_WINDOW)
    extras, new_postings = summarise(rows, today - timedelta(days=DAYS))
    return {**build(totals, skills, snapshot, DAYS), **extras}, new_postings


def summarise(rows: list[dict], since: datetime) -> tuple[dict, list[dict]]:
    """From a profession's postings of the last OPEN_WINDOW: the ones open now (seen on the latest collected day,
    as on the site) give the junior count, the newest junior postings and the salaries; those of them published
    since `since` are the week's new postings, so a posting already closed is not offered. A posting is dated by
    its source's publication date, and by when it was first collected only without one. Both lists are newest
    first."""
    def newest(row: dict) -> datetime:
        return row.get('published_at') or row['first_seen_at']

    latest = max((row['last_seen_at'].date() for row in rows), default=None)
    current = sorted((row for row in rows if row['last_seen_at'].date() == latest), key=newest, reverse=True)
    juniors = [row for row in current if is_junior(row)]
    new_postings = [row for row in current if newest(row) >= since]
    return {'junior_open': len(juniors), 'junior_postings': juniors[:JUNIOR_SHOWN * 2],
            'salary': salary_summary(current)}, new_postings


def send_digests(telegram: Telegram, subscriptions: list[dict], week: Callable[[str], tuple[dict, list[dict]]],
                 origin: str, unsubscribe: Callable[[int], object], mark_sent: Callable[[int], object],
                 sleep: Callable[[float], None] = time.sleep, now: datetime | None = None) -> dict:
    counts = {'sent': 0, 'unsubscribed': 0, 'failed': 0, 'skipped': 0}
    weeks: dict[str, tuple[dict, list[dict]]] = {}
    for subscription in subscriptions:
        last_sent = subscription.get('last_sent_at')
        if now and last_sent and now - last_sent < RESEND_AFTER:
            counts['skipped'] += 1
            continue
        profession = subscription['profession']
        if profession not in weeks:
            weeks[profession] = week(profession)
        market, postings = weeks[profession]
        text = digest_text(profession, subscription['lang'], market, postings, origin)
        try:
            response = telegram.call('sendMessage', {'chat_id': subscription['chat_id'], 'text': text, 'parse_mode': 'HTML',
                                                     'link_preview_options': {'is_disabled': True}})
        except httpx.HTTPError:
            counts['failed'] += 1
            continue
        if response.status_code == 200:
            mark_sent(subscription['chat_id'])
            counts['sent'] += 1
        elif response.status_code == 403:
            unsubscribe(subscription['chat_id'])
            counts['unsubscribed'] += 1
        else:
            counts['failed'] += 1
        sleep(PAUSE)
    return counts


def main(argv: list[str] | None = None) -> int:
    from core.settings import get_settings
    from infrastructure import database

    parser = argparse.ArgumentParser(description='Send the weekly Telegram digest.')
    parser.add_argument('--webhook-only', action='store_true', help='register the webhook without sending digests')
    args = parser.parse_args(argv)
    settings = get_settings()
    token = settings.telegram_bot_token.get_secret_value()
    if not token:
        print('telegram digest: TELEGRAM_BOT_TOKEN is not set, nothing to do')
        return 0
    with httpx.Client() as client:
        telegram = Telegram(token, client)
        webhook = telegram.call('setWebhook', {'url': f'{settings.canonical_origin}/telegram/webhook',
                                               'secret_token': webhook_secret(token),
                                               'allowed_updates': ['message', 'callback_query']})
        if webhook.status_code != 200:
            print(f'telegram digest: setWebhook failed with {webhook.status_code}')
            return 1
        if args.webhook_only:
            print('telegram digest: webhook registered')
            return 0
        now = datetime.now(timezone.utc)
        counts = send_digests(telegram, database.list_telegram_subscriptions(), lambda profession: market_week(profession, now),
                              settings.canonical_origin, database.delete_telegram_subscription,
                              lambda chat_id: database.mark_telegram_sent(chat_id, now), now=now)
    print(f"telegram digest: {counts['sent']} sent, {counts['skipped']} already sent this week, "
          f"{counts['unsubscribed']} unsubscribed, {counts['failed']} failed")
    return 1 if counts['failed'] and not counts['sent'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
