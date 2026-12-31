"""Public pages of single professions: their address and the salaries their open postings state.

Every profession the classifier can assign, and every language of domain.languages, gets a page at /professions/<slug>. The slug is derived from the
profession's name, so the frontend's list (frontend/src/data/professionPages.js) must produce the same slugs;
tests/test_profession_pages.py checks that.

Salaries are summarised only from open postings that state one, per currency, as a monthly amount: annual
figures are divided by 12; hourly ones and those without a period are left out, because hours per month differ
too much to convert honestly. A posting with a range counts by its midpoint. A currency needs at least
MIN_SAMPLE postings to be shown, so one generous posting cannot pass for the profession's salary.
"""
import re
from collections import Counter
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from statistics import median

from domain.languages import LANGUAGE_MIN_JOBS, LANGUAGES, counted_as
from domain.postings import MARKET_CURRENCY, VACANCY_LEVELS, is_junior, listed_at, matches_level
from ingestion.classify import PROFESSION_RULES

MIN_SAMPLE = 5
MONTHLY = {'month': 1, 'monthly': 1, 'annual': 12, 'year': 12, 'yearly': 12}
KZT_PER_RUB = 5  # as in frontend/src/pages/ProfessionPage.jsx, which divides by it


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def profession_slug(name: str) -> str:
    """'UI/UX Designer' -> 'ui-ux-designer', '1C Developer' -> '1c-developer', 'C# Developer' -> 'csharp-developer'."""
    return re.sub(r'[^a-z0-9]+', '-', name.lower().replace('+', 'p').replace('#', 'sharp')).strip('-')


PROFESSIONS_BY_SLUG = {profession_slug(name): name for name, _ in PROFESSION_RULES}
LANGUAGES_BY_SLUG = {profession_slug(name): name for name in LANGUAGES}
PAGES_BY_SLUG = PROFESSIONS_BY_SLUG | LANGUAGES_BY_SLUG


def _monthly(row: dict) -> float | None:
    divisor = MONTHLY.get(str(row.get('salary_period') or '').lower())
    values = [value for value in (row.get('salary_min'), row.get('salary_max')) if value and value > 0]
    if not divisor or not values or not row.get('salary_currency'):
        return None
    return sum(values) / len(values) / divisor


def _quantile(values: list[float], share: float) -> float:
    """Linear interpolation between the closest ranks; `values` is sorted."""
    position = (len(values) - 1) * share
    low = int(position)
    high = min(low + 1, len(values) - 1)
    return values[low] + (values[high] - values[low]) * (position - low)


def salary_summary(rows: list[dict]) -> dict:
    """`rows`: open postings of one profession. Returns how many state a usable salary, and per currency with at
    least MIN_SAMPLE of them the monthly median and quartiles, the largest group first."""
    by_currency: dict[str, list[float]] = {}
    for row in rows:
        amount = _monthly(row)
        if amount is not None:
            by_currency.setdefault(str(row['salary_currency']).upper(), []).append(amount)
    groups = []
    for currency, amounts in by_currency.items():
        if len(amounts) < MIN_SAMPLE:
            continue
        amounts.sort()
        groups.append({'currency': currency, 'count': len(amounts), 'median': round(median(amounts)),
                       'p25': round(_quantile(amounts, 0.25)), 'p75': round(_quantile(amounts, 0.75))})
    groups.sort(key=lambda group: (-group['count'], group['currency']))
    return {'open': len(rows), 'with_salary': sum(len(amounts) for amounts in by_currency.values()),
            'period': 'month', 'groups': groups}


def market_salary(postings: list[dict], country: str) -> dict | None:
    """The stated salaries in the currency of the market, when enough postings state one."""
    return next((group for group in salary_summary(postings)['groups'] if group['currency'] == MARKET_CURRENCY[country]), None)


def salaries_by_level(rows: list[dict]) -> list[dict]:
    """`salary_summary` of every level, picked as the level filter of the vacancies picks it: a posting for "junior/middle"
    is in both, one that states no level is in none."""
    return [{'level': level, **salary_summary([row for row in rows if matches_level(row, level)])} for level in VACANCY_LEVELS]


def newly_posted(rows: Iterable[dict], now: datetime) -> int:
    """How many of the open postings were first seen in the last seven days."""
    since = _aware(now) - timedelta(days=7)
    return sum(
        isinstance(row.get('first_listed_at') or row.get('first_seen_at'), datetime) and listed_at(row) >= since
        for row in rows
    )


def professions_overview(rows: Iterable[dict], now: datetime | None = None,
                         names: Iterable[str] = tuple(PROFESSIONS_BY_SLUG.values()), country: str = 'KZ') -> list[dict]:
    """Per-profession (or per-language, with `names`) summary over already-loaded open postings: open count, new_7d, median monthly salary (if enough
    postings state one), junior share and top required skills.

    The salary is in the market's currency, as on the salaries page, and never converted from another: the largest group was
    dollars for some professions, so one page said $6,042 and the next one 900,000 tenge. `salary_kzt` is the same median in
    the unit the comparison sorts by: roubles times KZT_PER_RUB."""
    all_rows = list(rows)
    ref_now = _aware(now) if now is not None else max(
        (_aware(row['last_seen_at']) for row in all_rows if isinstance(row.get('last_seen_at'), datetime)),
        default=datetime.now(timezone.utc),
    )

    by_profession: dict[str, list[dict]] = {name: [] for name in names}
    for row in all_rows:
        for name in counted_as(row):
            if name in by_profession:
                by_profession[name].append(row)
    items = []
    for name, prof_rows in by_profession.items():
        open_count = len(prof_rows)
        junior_count = sum(1 for row in prof_rows if is_junior(row))
        skills = Counter(skill for row in prof_rows for skill in set(row.get('skills') or []))
        ranked_skills = [skill for skill, _ in sorted(skills.items(), key=lambda pair: (-pair[1], pair[0]))]
        top_skills = ranked_skills[:3]
        salary = market_salary(prof_rows, country)
        items.append({
            'profession': name,
            'slug': profession_slug(name),
            'open': open_count,
            'new_7d': newly_posted(prof_rows, ref_now),
            'junior': junior_count,
            'junior_share': round(junior_count / open_count, 3) if open_count else None,
            'top_skills': top_skills,
            'skills': ranked_skills[:8],
            'salary': salary,
            'salary_kzt': salary['median'] * (KZT_PER_RUB if country == 'RU' else 1) if salary else None,
        })
    items.sort(key=lambda item: (-item['open'], item['profession']))
    return items


def languages_overview(rows: Iterable[dict], country: str = 'KZ') -> list[dict]:
    """`professions_overview` of the languages with enough open postings to show. A posting counts under every language it
    names and under its profession, so these do not add up with the professions."""
    return [item for item in professions_overview(rows, names=LANGUAGES, country=country) if item['open'] >= LANGUAGE_MIN_JOBS]
