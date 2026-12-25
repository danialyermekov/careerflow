"""Weekly Telegram digest: each chat gets the last 7 days of the profession it follows.

Run by .github/workflows/telegram-digest.yml. Without TELEGRAM_BOT_TOKEN it does nothing and exits successfully, so
the workflow stays green until the bot is configured. Each run also (re)registers the webhook at
<CANONICAL_ORIGIN>/telegram/webhook, so running the workflow once by hand after adding the token sets the bot up.

A chat that blocked the bot or was deleted (Telegram answers 403) is unsubscribed. A 429 is waited out once, as
Telegram asks. Each profession's numbers are computed once, however many chats follow it. A chat that got a digest
in the last RESEND_AFTER is skipped, so running the job again after a failure does not send anyone a second copy;
a network error, or a profession whose numbers cannot be read, fails only its own chats.
"""
import argparse
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone

import httpx

from application.market_history import MarketHistory, build
from application.profession_pages import salary_summary
from application.telegram_bot import JUNIOR_SHOWN, JUNIORS, PROFILE, digest_text, followed_market, webhook_secret
from core.logging import log_failure
from domain.postings import is_junior, market_day, shareable

DAYS = 7
OPEN_WINDOW = timedelta(days=30)  # the window the site's open postings come from
API = 'https://api.telegram.org'
PAUSE = 0.05  # Telegram allows about 30 messages a second to different chats
RETRY_PAUSE = 2
RESEND_AFTER = timedelta(hours=20)  # covers a rerun the same day; a test send days earlier does not block Monday


class Telegram:
    def __init__(self, token: str, client: httpx.Client, sleep: Callable[[float], None] = time.sleep) -> None:
        self._url = f'{API}/bot{token}'
        self._client = client
        self._sleep = sleep

    def call(self, method: str, payload: dict, files: dict | None = None) -> httpx.Response:
        """A Bot API method: JSON, or a multipart form when `files` are uploaded (sendPhoto)."""
        def post() -> httpx.Response:
            if files:
                return self._client.post(f'{self._url}/{method}', data={key: str(value) for key, value in payload.items()},
                                         files=files, timeout=60)
            return self._client.post(f'{self._url}/{method}', json=payload, timeout=30)

        response = post()
        if response.status_code == 429:
            retry = (response.json().get('parameters') or {}).get('retry_after', 5)
            self._sleep(min(float(retry), 60))
            response = post()
        return response


def new_sources(first_seen: dict[str, datetime], series: list[dict], since: date, until: date) -> list[str]:
    """Sources whose earliest collected posting falls inside the digest window (after its first day):
    their arrival inflates 7-day open and skill changes, so weekly deltas are hidden and these sources are noted."""
    start = series[0]['day'] if series else since
    end = series[-1]['day'] if series else until
    added = [(seen, source) for source, seen in first_seen.items() if start < market_day(seen) <= end]
    return [source for _, source in sorted(added)]


def market_week(profession: str, today: datetime, country: str = 'KZ') -> tuple[dict, list[dict]]:
    """build() over the last DAYS days, with the juniors and salaries of the open postings, and the postings first
    seen in those days, newest first."""
    from infrastructure import market_store

    since = (today - timedelta(days=DAYS - 1)).date()
    totals, skills, snapshot = market_store.list_market(country, profession, since)
    week = build(totals, skills, snapshot, DAYS)
    month = build(*market_store.list_market(country, profession, (today - OPEN_WINDOW + timedelta(days=1)).date()),
                  OPEN_WINDOW.days)
    rows = market_store.list_recent_vacancies(profession, country, today - OPEN_WINDOW)
    extras, new_postings = summarise(rows, today - timedelta(days=DAYS))
    added = new_sources(market_store.list_source_first_seen(country), week['series'], since, today.date())
    return {**week, **extras, 'month': month['series'], 'new_sources': added}, new_postings


def junior_week(today: datetime, country: str = 'KZ') -> tuple[dict, list[dict]]:
    """market_week() for JUNIORS: vacancies open to juniors in every profession, counted like /market?level=junior."""
    from infrastructure import market_store

    since = (today - timedelta(days=DAYS - 1)).date()
    history = MarketHistory(lambda profession, since: market_store.list_market(country, profession, since), lambda: today.date(),
                            load_postings=lambda since: market_store.list_market_postings(
                                country, datetime.combine(since, datetime.min.time(), timezone.utc)), country=country)
    week = history.get(None, DAYS, None, 'junior')
    month = history.get(None, OPEN_WINDOW.days, None, 'junior')
    rows = [row for row in market_store.list_recent_vacancies(None, country, today - OPEN_WINDOW) if is_junior(row)]
    extras, new_postings = summarise(rows, today - timedelta(days=DAYS))
    added = new_sources(market_store.list_source_first_seen(country), week['series'], since, today.date())
    # Every posting here is open to juniors: no separate junior line or list.
    return {**week, 'salary': extras['salary'], 'month': month['series'], 'new_sources': added}, new_postings


def followed_week(followed: str, today: datetime) -> tuple[dict, list[dict]]:
    country, profession = followed_market(followed)
    return junior_week(today, country) if profession == JUNIORS else market_week(profession, today, country)


def card(profession: str, lang: str, market: dict, new_postings: list[dict]) -> bytes | None:
    """The digest's picture (ingestion/digest_card.py), or None when Playwright or Chromium is missing or drawing
    fails: the text is sent either way."""
    try:
        from ingestion.digest_card import render
        return render(profession, lang, market, len(new_postings))
    except Exception as error:  # a picture is optional, the digest text is not
        print(f'telegram digest: card for {profession} failed: {type(error).__name__}: {error}')
        return None


def summarise(rows: list[dict], since: datetime) -> tuple[dict, list[dict]]:
    """From a profession's postings of the last OPEN_WINDOW: the ones open now (seen on the latest collected day,
    as on the site) give the junior count, the newest junior postings and the salaries; those of them published
    since `since` are the week's new postings, so a posting already closed is not offered. A posting is dated by
    its source's publication date, and by when it was first collected only without one. Both lists are newest
    first."""
    def newest(row: dict) -> datetime:
        stamp = row.get('published_at') or row['first_seen_at']
        return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)

    cutoff = since if since.tzinfo else since.replace(tzinfo=timezone.utc)
    latest = max((market_day(row['last_seen_at']) for row in rows), default=None)
    current = sorted((row for row in rows if market_day(row['last_seen_at']) == latest), key=newest, reverse=True)
    juniors = [row for row in current if is_junior(row)]
    new_postings = [row for row in current if newest(row) >= cutoff]
    shown = [row for row in juniors if shareable(row)][:JUNIOR_SHOWN * 2]  # hh postings are counted, not sent
    return {'junior_open': len(juniors), 'junior_postings': shown,
            'salary': salary_summary(current)}, new_postings


def send_digests(telegram: Telegram, subscriptions: list[dict], week: Callable[[str], tuple[dict, list[dict]]],
                 origin: str, unsubscribe: Callable[[int], object], mark_sent: Callable[[int], object],
                 sleep: Callable[[float], None] = time.sleep, now: datetime | None = None,
                 picture: Callable[[str, str, dict, list[dict]], bytes | None] | None = None) -> dict:
    """Each chat gets the picture (when `picture` draws one) and then the text. A failed picture does not hold
    the text back; a 403 on either unsubscribes the chat."""
    counts = {'sent': 0, 'unsubscribed': 0, 'failed': 0, 'skipped': 0}
    weeks: dict[str, tuple[dict, list[dict]] | None] = {}
    pictures: dict[tuple[str, str], bytes | None] = {}
    for subscription in subscriptions:
        last_sent = subscription.get('last_sent_at')
        if now and last_sent and now - last_sent < RESEND_AFTER:
            counts['skipped'] += 1
            continue
        profession = subscription['profession']
        if profession not in weeks:
            try:
                weeks[profession] = week(profession)
            except Exception as error:  # one profession must not leave everyone after it without a digest
                log_failure('Telegram digest', error)
                weeks[profession] = None
        found = weeks[profession]
        if found is None:
            counts['failed'] += 1
            continue
        market, postings = found
        text = digest_text(profession, subscription['lang'], market, postings, origin)
        key = (profession, subscription['lang'])
        if picture and key not in pictures:
            pictures[key] = picture(profession, subscription['lang'], market, postings)
        try:
            if pictures.get(key):
                photo = telegram.call('sendPhoto', {'chat_id': subscription['chat_id']},
                                      files={'photo': ('digest.png', pictures[key], 'image/png')})
                if photo.status_code == 403:
                    unsubscribe(subscription['chat_id'])
                    counts['unsubscribed'] += 1
                    continue
            message = {'chat_id': subscription['chat_id'], 'text': text, 'parse_mode': 'HTML', 'link_preview_options': {'is_disabled': True}}
            response = telegram.call('sendMessage', message)
            if response.status_code >= 500:  # tried again at once: another run would send the picture a second time
                sleep(RETRY_PAUSE)
                response = telegram.call('sendMessage', message)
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


def set_profile(telegram: Telegram) -> list[str]:
    """Description, short description and commands in every language of PROFILE; returns the calls that failed,
    which are reported but do not stop the job."""
    failed = []
    for lang, profile in PROFILE.items():
        scope = {'language_code': lang} if lang else {}
        calls = (('setMyDescription', {'description': profile['description']}),
                 ('setMyShortDescription', {'short_description': profile['short']}),
                 ('setMyCommands', {'commands': [{'command': name, 'description': hint}
                                                 for name, hint in profile['commands'].items()]}))
        for method, payload in calls:
            try:
                ok = telegram.call(method, {**payload, **scope}).status_code == 200
            except httpx.HTTPError:
                ok = False
            if not ok:
                failed.append(f'{method}({lang or "default"})')
    return failed


def main(argv: list[str] | None = None) -> int:
    from core.settings import get_settings
    from infrastructure import telegram_store

    parser = argparse.ArgumentParser(description='Send the weekly Telegram digest.')
    parser.add_argument('--webhook-only', action='store_true',
                        help='register the webhook and set the bot profile without sending digests')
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
        failed = set_profile(telegram)
        print(f'telegram digest: profile set in {len(PROFILE)} languages' if not failed
              else f'telegram digest: profile calls failed: {", ".join(failed)}')
        if args.webhook_only:
            print('telegram digest: webhook registered')
            return 0
        now = datetime.now(timezone.utc)
        counts = send_digests(telegram, telegram_store.list_telegram_subscriptions(),
                              lambda followed: followed_week(followed, now),
                              settings.canonical_origin, telegram_store.delete_telegram_subscription,
                              lambda chat_id: telegram_store.mark_telegram_sent(chat_id, now), now=now, picture=card)
    print(f"telegram digest: {counts['sent']} sent, {counts['skipped']} already sent this week, "
          f"{counts['unsubscribed']} unsubscribed, {counts['failed']} failed")
    return 1 if counts['failed'] and not counts['sent'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
