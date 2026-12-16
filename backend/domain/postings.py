"""Which collected vacancies count as current demand.

Two kinds of posting inflate demand without being real openings:
- stale postings, published long ago and still listed (evergreen "always hiring" ads, forgotten or
  ghost postings). A posting counts while it is at most `STALE_AFTER` old; its age is taken from
  `published_at`, or from `first_seen_at` when the source gives no date.
- reposts and copies: the same company and title in one profession, listed again under a new id.
  They count once, as the most recently published copy.
"""
from collections.abc import Iterable
from datetime import datetime, timedelta

STALE_AFTER = timedelta(days=60)


def posted_at(row: dict) -> datetime:
    return row.get('published_at') or row['first_seen_at']


def is_fresh(row: dict, at: datetime) -> bool:
    return posted_at(row) >= at - STALE_AFTER


def posting_key(row: dict) -> tuple[str, str, str]:
    company = ' '.join((row.get('company') or '').lower().split())
    title = ' '.join((row.get('title') or '').lower().split())
    return row.get('profession') or '', company, title


def distinct_postings(rows: Iterable[dict]) -> list[dict]:
    """One row per (profession, company, title), the most recently published; order of first appearance kept.

    Rows without a company are never merged: their titles alone cannot tell two employers apart.
    """
    kept: dict[tuple, dict] = {}
    for index, row in enumerate(rows):
        key = posting_key(row)
        if not key[1]:
            key = ('', '', str(index))
        current = kept.get(key)
        if current is None or _published(row) > _published(current):
            kept[key] = row
    return list(kept.values())


def _published(row: dict) -> datetime:
    return row.get('published_at') or row.get('first_seen_at') or datetime.min
