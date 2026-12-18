"""The open postings behind the market page's numbers, newest first, with the page's filters.

A posting is listed when it was seen on the latest collected day, like the "open now" count of the snapshot
(application/market_history.py), so the list and the count agree.
"""
import time
from collections.abc import Callable
from datetime import datetime

from application.market_history import segment
from application.vacancy_matches import PUBLIC_FIELDS

CACHE_SECONDS = 600
SKILLS_SHOWN = 6


class MarketVacancies:
    def __init__(self, load: Callable[[str | None], list[dict]], country: str = 'KZ',
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.load, self.country, self.clock = load, country, clock
        self._cache: dict[str | None, tuple[float, list[dict]]] = {}

    def open_postings(self, profession: str | None) -> list[dict]:
        """Postings seen on the latest collected day, newest first; cached for CACHE_SECONDS."""
        cached = self._cache.get(profession)
        if cached and self.clock() - cached[0] < CACHE_SECONDS:
            return cached[1]
        rows = self.load(profession)
        latest = max((row['last_seen_at'].date() for row in rows), default=None)
        current = [row for row in rows if row['last_seen_at'].date() == latest]
        current.sort(key=lambda row: row.get('published_at') or row['first_seen_at'], reverse=True)
        self._cache[profession] = (self.clock(), current)
        return current

    def get(self, profession: str | None, place: str | None, level: str | None, offset: int, limit: int,
            q: str | None = None, has_salary: bool = False, source: str | None = None) -> dict:
        rows = segment(self.open_postings(profession), self.country, profession, place, level)
        query = (q or '').strip().lower()
        if query:
            rows = [row for row in rows
                    if query in (row.get('title') or '').lower() or query in (row.get('company') or '').lower()]
        if has_salary:
            rows = [row for row in rows if (row.get('salary_min') or 0) > 0 or (row.get('salary_max') or 0) > 0]
        if source:
            rows = [row for row in rows if row.get('source') == source]
        page = rows[offset:offset + limit]
        return {'total': len(rows), 'offset': offset, 'items': [
            {**{field: row.get(field) for field in PUBLIC_FIELDS}, 'profession': row['profession'],
             'skills': list(dict.fromkeys(row.get('skills') or []))[:SKILLS_SHOWN],
             'published_at': _iso(row.get('published_at') or row['first_seen_at'])} for row in page]}


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None
