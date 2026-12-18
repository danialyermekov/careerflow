"""Daily Telegram reminders about job applications that got no update for a week (application_reminders.due), and
on Mondays the next step of a learning plan whose owner turned the weekly reminder on (application.plan_reminders).

Run by .github/workflows/telegram-reminders.yml for chats linked to an account. Without TELEGRAM_BOT_TOKEN it does
nothing and exits successfully. An application is marked reminded only after Telegram accepted the message, so a
rerun after a failure sends what is missing and nothing twice. A chat that blocked the bot (403) is unlinked. The
messages carry application titles and companies, so the log prints counts only.
"""
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

import httpx

from application import plan_reminders
from application.application_reminders import due
from application.telegram_bot import plan_reminder_message, reminder_message
from ingestion.telegram_digest import PAUSE, Telegram


def send_reminders(telegram: Telegram, links: list[dict], applications: Callable[[str], list[dict]],
                   mark_reminded: Callable[[str, datetime], object], unlink: Callable[[int], object], now: datetime,
                   sleep: Callable[[float], None] = time.sleep) -> dict:
    counts = {'sent': 0, 'chats': 0, 'unlinked': 0, 'failed': 0}
    for link in links:
        reminded = False
        for item in due(applications(link['user_id']), now):
            try:
                response = telegram.call('sendMessage', reminder_message(link['chat_id'], item, link['lang']))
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
                        vacancies: Callable[[str], list[dict]], mark_reminded: Callable[[str, datetime], object],
                        unlink: Callable[[int], object], now: datetime, origin: str,
                        sleep: Callable[[float], None] = time.sleep) -> dict:
    """One message per linked chat whose latest plan is due; a plan is marked only after Telegram accepted it."""
    counts = {'sent': 0, 'unlinked': 0, 'failed': 0}
    chats = {link['user_id']: link for link in links}
    rows: dict[str, list[dict]] = {}
    for plan in plans(list(chats)):
        if not plan_reminders.due(plan, now):
            continue
        if plan['profession'] not in rows:
            rows[plan['profession']] = vacancies(plan['profession'])
        progress = plan_reminders.next_step(plan, rows[plan['profession']])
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


def main() -> int:
    from core.settings import get_settings
    from infrastructure import database

    token = get_settings().telegram_bot_token.get_secret_value()
    if not token:
        print('telegram reminders: TELEGRAM_BOT_TOKEN is not set, nothing to do')
        return 0
    from application.market_profiles import COUNTRY, WINDOW_DAYS

    now = datetime.now(timezone.utc)
    settings = get_settings()

    def unlink(chat_id: int) -> object:
        return database.delete_telegram_link(chat_id=chat_id)

    def vacancies(profession: str) -> list[dict]:
        return database.list_recent_vacancies(profession, COUNTRY, now - timedelta(days=WINDOW_DAYS))

    with httpx.Client() as client:
        telegram = Telegram(token, client)
        counts = send_reminders(telegram, database.list_telegram_links(), database.list_applications_for_reminders,
                                database.mark_application_reminded, unlink, now)
        plans = send_plan_reminders(telegram, database.list_telegram_links(), database.list_weekly_plans, vacancies,
                                    database.mark_plan_reminded, unlink, now, settings.canonical_origin)
    print(f"telegram reminders: {counts['sent']} sent to {counts['chats']} chats, {counts['unlinked']} unlinked, "
          f"{counts['failed']} failed; plans: {plans['sent']} sent, {plans['unlinked']} unlinked, {plans['failed']} failed")
    failed = counts['failed'] + plans['failed']
    return 1 if failed and not (counts['sent'] or plans['sent']) else 0


if __name__ == '__main__':
    raise SystemExit(main())
