"""Anonymous usage events: which steps of the product visitors reach, to see where they leave.

Only a fixed set of event names, pages and short details is stored, with a visitor id that is a truncated
hash of the guest token or account id; never an IP address, a user agent or text the visitor typed.
Events are written off the request thread and dropped when the database is unavailable:
analytics must never slow down or break a page. Each visitor is limited to RATE_LIMIT events per
RATE_WINDOW seconds, and the process to GLOBAL_LIMIT, so a script cannot fill the table.
"""
import logging
import re
from collections import Counter, defaultdict, deque
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from hashlib import sha256
from threading import Lock
from time import monotonic

logger = logging.getLogger(__name__)

# Sent by the page.
CLIENT_EVENTS = {'page_view', 'form_started', 'plan_opened', 'vacancy_opened', 'course_opened', 'market_filtered', 'task_solved', 'telegram_follow',
                 'application_added'}
# Recorded by the server when the step succeeds.
SERVER_EVENTS = {'recommendation', 'assistant_message'}
PAGES = {'landing', 'form', 'results', 'market', 'juniors', 'professions', 'learn', 'account', 'history', 'login', 'feedback', 'about', 'applications', 'other'}
DETAIL = re.compile(r'^[A-Za-z0-9 ._:/+#-]{1,100}$')  # profession names, tab names, filter values
FUNNEL = ('page_view', 'form_started', 'recommendation', 'plan_opened', 'vacancy_opened', 'course_opened',
          'assistant_message')
RETENTION = timedelta(days=180)
RATE_LIMIT = 60
RATE_WINDOW = 600.0
GLOBAL_LIMIT = 600  # events per minute for the whole process


def visitor_id(user: dict | None, guest_token: str | None) -> str | None:
    if user is not None:
        source = f"user:{user['id']}"
    elif guest_token and 32 <= len(guest_token) <= 128 and guest_token.isascii() and guest_token.isalnum():
        source = f'guest:{guest_token}'
    else:
        return None
    return sha256(source.encode()).hexdigest()[:16]


def clean(name: str, page: str | None, detail: str | None) -> dict | None:
    """The stored fields, or None for an event outside the allowed set."""
    if name not in CLIENT_EVENTS | SERVER_EVENTS:
        return None
    if page is not None and page not in PAGES:
        page = 'other'
    if detail is not None and not DETAIL.match(detail):
        detail = None
    return {'name': name, 'page': page, 'detail': detail}


class Tracker:
    def __init__(self, write: Callable[[list[dict]], None], now: Callable, clock: Callable[[], float] = monotonic,
                 executor: ThreadPoolExecutor | None = None) -> None:
        self._write = write
        self._now = now
        self._clock = clock
        self._executor = executor or ThreadPoolExecutor(max_workers=1, thread_name_prefix='usage-events')
        self._lock = Lock()
        self._recent: dict[str, deque] = defaultdict(deque)
        self._global: deque = deque()

    def track(self, visitor: str | None, name: str, page: str | None = None, detail: str | None = None) -> bool:
        """Queue one event; False when it is not allowed, not identified or over the rate limit."""
        event = clean(name, page, detail)
        if event is None or visitor is None or not self._allow(visitor):
            return False
        row = {**event, 'visitor': visitor, 'created_at': self._now()}
        self._executor.submit(self._store, row)
        return True

    def _allow(self, visitor: str) -> bool:
        now = self._clock()
        with self._lock:
            for times, window in ((self._global, 60.0), (self._recent[visitor], RATE_WINDOW)):
                while times and times[0] <= now - window:
                    times.popleft()
            if len(self._global) >= GLOBAL_LIMIT or len(self._recent[visitor]) >= RATE_LIMIT:
                return False
            self._global.append(now)
            self._recent[visitor].append(now)
            if len(self._recent) > 10_000:
                self._recent = defaultdict(deque, {key: value for key, value in self._recent.items() if value})
            return True

    def _store(self, row: dict) -> None:
        try:
            self._write([row])
        except Exception as error:  # the table may not be migrated yet, or the database is unreachable
            logger.warning('Usage event dropped: %s', type(error).__name__)


def funnel(rows: Iterable[dict]) -> dict:
    """Unique visitors per funnel step, events per name, and the top details of a few events."""
    visitors: dict[str, set[str]] = defaultdict(set)
    events: Counter = Counter()
    details: dict[str, Counter] = defaultdict(Counter)
    pages: Counter = Counter()
    for row in rows:
        visitors[row['name']].add(row['visitor'])
        events[row['name']] += 1
        if row['detail']:
            details[row['name']][row['detail']] += 1
        if row['name'] == 'page_view' and row['page']:
            pages[row['page']] += 1
    return {
        'steps': [(name, len(visitors[name])) for name in FUNNEL],
        'events': dict(events),
        'pages': pages.most_common(),
        'details': {name: counter.most_common(10) for name, counter in details.items()},
    }
