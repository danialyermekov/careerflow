"""Maintainer-only usage report: how many visitors reached each step of the product.

    python usage_report.py --days 7
    python usage_report.py --days 7 --telegram

Only aggregates are included — never visitor identifiers. When invoked with --telegram, sends the report through
the bot (TELEGRAM_BOT_TOKEN) to TELEGRAM_ADMIN_CHAT_ID; exits 0 without sending if either secret is missing.
"""
import argparse
import html
from datetime import timedelta

import httpx

from application.usage import funnel
from core.settings import get_settings
from infrastructure import community_store, database
from ingestion.telegram_digest import Telegram

MAX_BODY = 3900  # leaves room for the header and <pre> tags under Telegram's 4096-character limit


def report(days: int) -> str:
    result = funnel(community_store.list_usage_events(database.now() - timedelta(days=days)))
    lines = [f'Last {days} days, unique visitors per step '
             f"({result['excluded']} with no page view left out):"]
    first = result['steps'][0][1] or 1
    lines += [f'  {name:<18} {count:>6}  {count / first:>6.0%}' for name, count in result['steps']]
    pages = ', '.join(f'{page} {count}' for page, count in result['pages']) or '-'
    lines.append('Page views: ' + pages)
    # Course links people reported as broken come first: a long report is cut at the end.
    for name, top in sorted(result['details'].items(), key=lambda item: item[0] != 'course_broken'):
        lines.append(f'{name}: ' + ', '.join(f'{detail} {count}' for detail, count in top))
    return '\n'.join(lines)


def format_telegram(days: int, summary: str) -> str:
    body = summary if len(summary) <= MAX_BODY else summary[:MAX_BODY - 1] + '…'
    return f'<b>CareerFlow · usage report ({days}d)</b>\n<pre>{html.escape(body)}</pre>'


def send_telegram(days: int, token: str, chat_id: str, client: httpx.Client | None = None) -> int:
    token = token.strip()
    chat_id = chat_id.strip()
    if not token or not chat_id:
        print('usage report: TELEGRAM_BOT_TOKEN or TELEGRAM_ADMIN_CHAT_ID is not set, nothing to do')
        return 0
    try:
        target = int(chat_id)
    except ValueError:
        print('usage report: TELEGRAM_ADMIN_CHAT_ID must be an integer')
        return 1
    text = format_telegram(days, report(days))
    payload = {'chat_id': target, 'text': text, 'parse_mode': 'HTML',
               'link_preview_options': {'is_disabled': True}}
    try:
        if client is not None:
            response = Telegram(token, client).call('sendMessage', payload)
        else:
            with httpx.Client() as managed:
                response = Telegram(token, managed).call('sendMessage', payload)
    except httpx.HTTPError as error:
        print(f'usage report: Telegram request failed: {type(error).__name__}')
        return 1
    if response.status_code != 200:
        print(f'usage report: Telegram sendMessage failed with {response.status_code}')
        return 1
    print('usage report: sent to admin chat')
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--days', type=int, default=7)
    parser.add_argument('--telegram', action='store_true',
                        help='send the report to TELEGRAM_ADMIN_CHAT_ID via TELEGRAM_BOT_TOKEN')
    args = parser.parse_args(argv)
    if args.telegram:
        settings = get_settings()
        return send_telegram(
            args.days,
            settings.telegram_bot_token.get_secret_value(),
            settings.telegram_admin_chat_id.get_secret_value(),
        )
    print(report(args.days))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
