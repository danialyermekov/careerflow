"""Public pages of single professions: their address and the salaries their open postings state.

Every profession the classifier can assign gets a page at /professions/<slug>. The slug is derived from the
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
from statistics import median

from domain.postings import is_junior
from ingestion.classify import PROFESSION_RULES

MIN_SAMPLE = 5
MONTHLY = {'month': 1, 'monthly': 1, 'annual': 12, 'year': 12, 'yearly': 12}


def profession_slug(name: str) -> str:
    """'UI/UX Designer' -> 'ui-ux-designer', '1C Developer' -> '1c-developer'."""
    return re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')


PROFESSIONS_BY_SLUG = {profession_slug(name): name for name, _ in PROFESSION_RULES}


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


def professions_overview(rows: Iterable[dict]) -> list[dict]:
    """Per-profession summary over already-loaded open postings: open count, median monthly salary (if enough
    postings state one), junior share and top 3 required skills."""
    by_profession: dict[str, list[dict]] = {name: [] for name in PROFESSIONS_BY_SLUG.values()}
    for row in rows:
        profession = row.get('profession')
        if profession in by_profession:
            by_profession[profession].append(row)
    items = []
    for name, prof_rows in by_profession.items():
        open_count = len(prof_rows)
        junior_count = sum(1 for row in prof_rows if is_junior(row))
        skills = Counter(skill for row in prof_rows for skill in set(row.get('skills') or []))
        top_skills = [skill for skill, _ in sorted(skills.items(), key=lambda pair: (-pair[1], pair[0]))[:3]]
        salary_groups = salary_summary(prof_rows)['groups'] if open_count else []
        items.append({
            'profession': name,
            'slug': profession_slug(name),
            'open': open_count,
            'junior': junior_count,
            'junior_share': round(junior_count / open_count, 3) if open_count else None,
            'top_skills': top_skills,
            'salary': salary_groups[0] if salary_groups else None,
        })
    items.sort(key=lambda item: (-item['open'], item['profession']))
    return items
