"""Which collected vacancies count as current demand.

Two kinds of posting inflate demand without being real openings:
- stale postings, published long ago and still listed (evergreen "always hiring" ads, forgotten or
  ghost postings). A posting counts while it is at most `STALE_AFTER` old; its age is taken from
  `published_at`, or from `first_seen_at` when the source gives no date.
- reposts and copies: the same company and title in one profession, listed again under a new id or by
  another source. They count once, as the most recently published copy. Titles and company names are
  compared loosely: case, punctuation, Latin and Cyrillic look-alikes ("1C" and "1С"), legal forms and a
  department after the name ("BI Group. BI Service") do not tell two postings apart.

Freshness is decided by day: a posting counts on a day when it was published at most STALE_AFTER days before.
The daily history, the market snapshot and the juniors page use this one rule, so their counts agree.
"""
import re
from collections.abc import Iterable
from datetime import date, datetime, timedelta

STALE_AFTER = timedelta(days=60)

# A posting is open to juniors when it asks for no experience (hh.kz), when the source labels it intern or entry
# level, or, without a senior label, when its title says so. About half of the postings carry no label at all;
# they are not counted as junior. hh's "1-3 years" is not junior by itself: it is shown separately.
JUNIOR_LABELS = {'intern', 'entry-level'}
SENIOR_LABELS = {'senior', 'manager', 'director'}
JUNIOR_TITLE = re.compile(r'\b(junior|jr\.?|intern(ship)?|trainee|graduate|entry[- ]level)\b|джун|джуниор|стаж[её]р|младш|начинающ',
                          re.IGNORECASE)


# Sources whose terms forbid passing their postings to third-party services (hh.kz's API agreement). Their
# postings are shown on the site with a link and counted in aggregates, but a single posting is never sent to the
# AI assistant's model or to Telegram.
RESTRICTED_SOURCES = frozenset({'hh'})


def shareable(row: dict) -> bool:
    """Whether this posting may be passed on to a third-party service (see RESTRICTED_SOURCES)."""
    return row.get('source') not in RESTRICTED_SOURCES


def posted_at(row: dict) -> datetime:
    return row.get('published_at') or row['first_seen_at']


def is_fresh(row: dict, at: datetime | date) -> bool:
    """Whether the posting still counts on the day of `at`."""
    day = at.date() if isinstance(at, datetime) else at
    return posted_at(row).date() >= day - STALE_AFTER


def is_junior(row: dict) -> bool:
    if row.get('experience') == 'none':
        return True
    label = (row.get('seniority') or '').lower()
    if label in JUNIOR_LABELS:
        return True
    if label in SENIOR_LABELS:
        return False
    return bool(JUNIOR_TITLE.search(row.get('title') or ''))


def is_junior_or_early(row: dict) -> bool:
    """Open to juniors, or asks for 1-3 years of experience (hh.kz) without a senior label."""
    if is_junior(row):
        return True
    return row.get('experience') == '1-3' and (row.get('seniority') or '').lower() not in SENIOR_LABELS


_LOOK_ALIKES = str.maketrans('асеорхукнвмт', 'aceopxykhbmt')
_NOT_WORD = re.compile(r'[^\w+#]+')
_LEGAL_FORM = re.compile(r'\b(?:ао|тоо|ооо|оао|зао|ип|кгу|ркп|гу|llp|llc|jsc|inc|ltd|limited|plc|gmbh|тм|tm)\b')
_DEPARTMENT = re.compile(r'\.\s.*$|,\s.*$')  # "Заммлер Казахстан. ИТ Департамент", "Beeline, ТМ"


def _loose(text: str) -> str:
    return ' '.join(_NOT_WORD.sub(' ', text.lower().translate(_LOOK_ALIKES)).split())


def company_key(company: str | None) -> str:
    name = re.sub(r'\([^)]*\)|[«»"“”]', ' ', (company or '').lower())
    name = _DEPARTMENT.sub('', name.strip())
    return _loose(_LEGAL_FORM.sub(' ', ' '.join(_NOT_WORD.sub(' ', name).split())))


def posting_key(row: dict) -> tuple[str, str, str]:
    return row.get('profession') or '', company_key(row.get('company')), _loose(row.get('title') or '')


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

def week_change(market: dict) -> int | None:
    """Open vacancies on the last day less those on the first comparable day (market_history.build's
    `compared_from`); None when no two days compare or a source joined this week."""
    series = market.get('series') or []
    if not series or market.get('new_sources'):
        return None
    base = market.get('compared_from')
    if base is None:  # built before compared_from existed: the first counted day
        counted = [point for point in series if not point.get('reconstructed')]
        return counted[-1]['open'] - counted[0]['open'] if len(counted) >= 2 else None
    start = next((point for point in series if point['day'] == base), None)
    return None if start is None or start is series[-1] else series[-1]['open'] - start['open']
