"""Which applications to ask about in Telegram: those with no update for a week after applying or an interview.

Each status is asked about once. "Still waiting" in the chat changes nothing, so the reminder is not repeated;
any later status change starts a new week.
"""
from datetime import datetime, timedelta, timezone

REMIND_AFTER = timedelta(days=7)
PER_RUN = 3  # at most this many reminders to one chat in a day
NEXT = {'applied': ('interview', 'rejected', 'no_response'), 'interview': ('offer', 'rejected')}


def status_since(item: dict) -> datetime:
    """When the application got its current status: its last history entry with that status, else applied_at."""
    times = [event['at'] for event in item.get('history') or [] if event.get('status') == item['status']]
    return _time(times[-1] if times else item['applied_at'])


def due(items: list[dict], now: datetime) -> list[dict]:
    """Applications to ask about now, the longest unchanged first."""
    waiting = [item for item in items if item['status'] in NEXT and status_since(item) <= now - REMIND_AFTER
               and (item.get('reminded_at') is None or _time(item['reminded_at']) < status_since(item))]
    return sorted(waiting, key=status_since)[:PER_RUN]


def _time(value) -> datetime:
    value = datetime.fromisoformat(value) if isinstance(value, str) else value
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
