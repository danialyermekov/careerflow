"""Daily Telegram reminders about job applications that got no update for a week (application_reminders.due), and
on Mondays the next step of a learning plan whose owner turned the weekly reminder on (application.plan_reminders).

Run by .github/workflows/telegram-reminders.yml for chats linked to an account. Without TELEGRAM_BOT_TOKEN it does
nothing and exits successfully. An application is marked reminded only after Telegram accepted the message, so a
rerun after a failure sends what is missing and nothing twice. A chat that blocked the bot (403) is unlinked. The
messages carry application titles and companies (not those of hh, see domain.postings.RESTRICTED_SOURCES), so the log
prints counts only.
"""
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

import httpx

from application import plan_reminders
from application.application_reminders import due
from application.telegram_bot import plan_reminder_message, reminder_message, saved_search_message
from core.logging import log_failure
from ingestion.telegram_digest import PAUSE, Telegram


def send_reminders(telegram: Telegram, links: list[dict], applications: Callable[[str], list[dict]],
                   mark_reminded: Callable[[str, datetime], object], unlink: Callable[[int], object], now: datetime,
                   sleep: Callable[[float], None] = time.sleep, origin: str = '') -> dict:
    counts = {'sent': 0, 'chats': 0, 'unlinked': 0, 'failed': 0}
    for link in links:
        reminded = False
        try:
            items = due(applications(link['user_id']), now)
        except Exception as error:  # one unreadable account must not stop the messages of everyone after it
            log_failure('Application reminder', error)
            counts['failed'] += 1
            continue
        for item in items:
            try:
                response = telegram.call('sendMessage', reminder_message(link['chat_id'], item, link['lang'], origin))
            except httpx.HTTPError:
                counts['failed'] += 1
                continue
            if response.status_code == 403:
                unlink(link['chat_id'])
                counts['unlinked'] += 1
                break
            if response.status_code != 200:
                counts['failed'] += 1
                continue
            mark_reminded(item['id'], now)
            counts['sent'] += 1
            reminded = True
            sleep(PAUSE)
        counts['chats'] += reminded
    return counts


def send_plan_reminders(telegram: Telegram, links: list[dict], plans: Callable[[list[str]], list[dict]],
                        vacancies: Callable[[str, str], list[dict]], mark_reminded: Callable[[str, datetime], object],
                        unlink: Callable[[int], object], now: datetime, origin: str,
                        sleep: Callable[[float], None] = time.sleep) -> dict:
    """One message per linked chat whose latest plan is due; a plan is marked only after Telegram accepted it."""
    counts = {'sent': 0, 'unlinked': 0, 'failed': 0}
    chats = {link['user_id']: link for link in links}
    rows: dict[tuple[str, str], list[dict]] = {}
    for plan in plans(list(chats)):
        if not plan_reminders.due(plan, now):
            continue
        market = (plan['profession'], plan['country'])
        try:
            if market not in rows:
                rows[market] = vacancies(*market)
            progress = plan_reminders.next_step(plan, rows[market])
        except Exception as error:  # nor one unreadable plan
            log_failure('Plan reminder', error)
            counts['failed'] += 1
            continue
        if progress['step'] is None:
            continue
        link = chats[plan['user_id']]
        try:
            response = telegram.call('sendMessage', plan_reminder_message(link['chat_id'], plan, progress, link['lang'], origin))
        except httpx.HTTPError:
            counts['failed'] += 1
            continue
        if response.status_code == 403:
            unlink(link['chat_id'])
            counts['unlinked'] += 1
            continue
        if response.status_code != 200:
            counts['failed'] += 1
            continue
        mark_reminded(plan['session_id'], now)
        counts['sent'] += 1
        sleep(PAUSE)
    return counts


def send_saved_search_alerts(
    telegram: Telegram,
    links: list[dict],
    searches: Callable[[list[str]], list[dict]],
    count_new: Callable[[dict, datetime], int],
    mark_notified: Callable[[str, datetime], object],
    unlink: Callable[[int], object],
    now: datetime,
    origin: str,
    sleep: Callable[[float], None] = time.sleep,
) -> dict:
    """Send one message per notifiable saved search that has new postings since max(last_notified_at, last_seen_at).

    Messages carry ONLY count and site link (never individual hh vacancy titles or descriptions).
    """
    counts = {'sent': 0, 'unlinked': 0, 'failed': 0}
    chats = {link['user_id']: link for link in links}
    unlinked_chats: set[int] = set()
    for search in searches(list(chats)):
        link = chats.get(search['user_id'])
        if not link or link['chat_id'] in unlinked_chats:
            continue
        last_seen = search.get('last_seen_at')
        last_notified = search.get('last_notified_at')
        since = max(last_seen, last_notified) if (last_seen and last_notified) else (last_notified or last_seen)
        if since is None:
            continue
        try:
            new_count = count_new(search.get('filters') or {}, since)
        except Exception as error:  # one unreadable search must not stop the messages of everyone after it
            log_failure('Saved search alert', error)
            counts['failed'] += 1
            continue
        if new_count <= 0:
            continue
        try:
            response = telegram.call(
                'sendMessage',
                saved_search_message(link['chat_id'], search, new_count, link['lang'], origin, since),
            )
        except httpx.HTTPError:
            counts['failed'] += 1
            continue
        if response.status_code == 403:
            unlink(link['chat_id'])
            unlinked_chats.add(link['chat_id'])
            counts['unlinked'] += 1
            continue
        if response.status_code != 200:
            counts['failed'] += 1
            continue
        mark_notified(search['id'], now)
        counts['sent'] += 1
        sleep(PAUSE)
    return counts


def _part(name: str, send: Callable[[], dict]) -> dict:
    """One kind of message. Its rows are read in one query, so a failure there must not stop the other kinds."""
    try:
        return send()
    except Exception as error:
        log_failure(name, error)
        return {'sent': 0, 'chats': 0, 'unlinked': 0, 'failed': 1, 'broken': True}


def main() -> int:
    from core.settings import get_settings
    from infrastructure import account_store, application_store, market_store, search_store, telegram_store

    token = get_settings().telegram_bot_token.get_secret_value()
    if not token:
        print('telegram reminders: TELEGRAM_BOT_TOKEN is not set, nothing to do')
        return 0
    from application.market_profiles import COUNTRY, WINDOW_DAYS
    from application.market_vacancies import MarketVacancies
    from domain.postings import MARKETS

    now = datetime.now(timezone.utc)
    settings = get_settings()

    def unlink(chat_id: int) -> object:
        return telegram_store.delete_telegram_link(chat_id=chat_id)

    def vacancies(profession: str, country: str) -> list[dict]:
        return market_store.list_recent_vacancies(profession, country, now - timedelta(days=WINDOW_DAYS))

    def market(country: str) -> MarketVacancies:
        return MarketVacancies(
            lambda profession: market_store.list_recent_vacancies(profession, country, now - timedelta(days=WINDOW_DAYS)),
            country,
            now=lambda: now,
        )

    markets = {country: market(country) for country in MARKETS}

    def new_in_search(filters: dict, since) -> int:
        country = str((filters or {}).get('country') or COUNTRY).upper()
        return markets.get(country, markets[COUNTRY]).count_saved_search(filters, since)[1]

    with httpx.Client() as client:
        telegram = Telegram(token, client)
        counts = _part('Application reminders', lambda: send_reminders(
            telegram, telegram_store.list_telegram_links(), application_store.list_applications_for_reminders,
            application_store.mark_application_reminded, unlink, now, origin=settings.canonical_origin))
        plans = _part('Plan reminders', lambda: send_plan_reminders(
            telegram, telegram_store.list_telegram_links(), account_store.list_weekly_plans, vacancies,
            account_store.mark_plan_reminded, unlink, now, settings.canonical_origin))
        search_alerts = _part('Saved search alerts', lambda: send_saved_search_alerts(
            telegram,
            telegram_store.list_telegram_links(),
            search_store.list_notifiable_saved_searches,
            new_in_search,
            search_store.mark_saved_search_notified,
            unlink,
            now,
            settings.canonical_origin,
        ))
    print(f"telegram reminders: {counts['sent']} sent to {counts['chats']} chats, {counts['unlinked']} unlinked, "
          f"{counts['failed']} failed; plans: {plans['sent']} sent, {plans['unlinked']} unlinked, {plans['failed']} failed; "
          f"searches: {search_alerts['sent']} sent, {search_alerts['unlinked']} unlinked, {search_alerts['failed']} failed")
    failed = counts['failed'] + plans['failed'] + search_alerts['failed']
    sent = counts['sent'] + plans['sent'] + search_alerts['sent']
    broken = any(part.get('broken') for part in (counts, plans, search_alerts))
    return 1 if broken or (failed and not sent) else 0


if __name__ == '__main__':
    raise SystemExit(main())
