"""What the collector last wrote for a market, so cached views are rebuilt when the data changes, not on a timer."""
import logging
import time
from collections.abc import Callable
from threading import Lock

log = logging.getLogger(__name__)

CHECK_SECONDS = 60
# How long after it was last known to be current an old view may still be served while the new one is read. It is meant for
# the minutes after a collection: without a limit, a view nobody opened for days answered with the numbers of days ago.
STALE_SECONDS = 3600


class DataVersion:
    """`version()` is a small value that changes with the data, read at most once per CHECK_SECONDS.

    None when it cannot be read: the caller then cannot tell whether its copy is current."""

    def __init__(self, read: Callable[[], object], clock: Callable[[], float] = time.monotonic) -> None:
        self._read, self._clock = read, clock
        self._lock = Lock()
        self._checked: float | None = None
        self._value: object | None = None

    def __call__(self) -> object | None:
        with self._lock:
            if self._checked is None or self._clock() - self._checked >= CHECK_SECONDS:
                try:
                    self._value = self._read()
                except Exception:
                    log.warning('Could not read the market data version')
                    self._value = None
                self._checked = self._clock()
            return self._value
