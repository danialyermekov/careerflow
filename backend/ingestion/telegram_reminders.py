"""Daily Telegram reminders about job applications that got no update for a week (application_reminders.due).

Run by .github/workflows/telegram-reminders.yml for chats linked to an account. Without TELEGRAM_BOT_TOKEN it does
nothing and exits successfully. An application is marked reminded only after Telegram accepted the message, so a
rerun after a failure sends what is missing and nothing twice. A chat that blocked the bot (403) is unlinked. The
messages carry application titles and companies, so the log prints counts only.
"""
import time
from collections.abc import Callable
from datetime import datetime, timezone

import httpx

from application.application_reminders import due
from application.telegram_bot import reminder_message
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


def main() -> int:
    from core.settings import get_settings
    from infrastructure import database

    token = get_settings().telegram_bot_token.get_secret_value()
    if not token:
        print('telegram reminders: TELEGRAM_BOT_TOKEN is not set, nothing to do')
        return 0
    with httpx.Client() as client:
        counts = send_reminders(Telegram(token, client), database.list_telegram_links(), database.list_applications_for_reminders,
                                database.mark_application_reminded, lambda chat_id: database.delete_telegram_link(chat_id=chat_id),
                                datetime.now(timezone.utc))
    print(f"telegram reminders: {counts['sent']} sent to {counts['chats']} chats, {counts['unlinked']} unlinked, "
          f"{counts['failed']} failed")
    return 1 if counts['failed'] and not counts['sent'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
