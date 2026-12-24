"""The entry-level view of the market: how many open vacancies a junior can apply to, where entry is easier,
which skills they ask for, stated salaries and who hires juniors.

Counts follow the market page: postings seen on the latest collected day, not stale, reposts counted once.
"""
from collections import Counter
from collections.abc import Iterable

from application.market_vacancies import aggregate_companies
from application.profession_pages import salary_summary
from domain.postings import distinct_postings, is_fresh, is_junior, is_junior_or_early, market_day

SKILLS_SHOWN = 12
COMPANIES_SHOWN = 10
MIN_PROFESSION_OPEN = 10  # a share of juniors over fewer postings says little


def junior_market(rows: Iterable[dict], country: str, include_one_to_three: bool = False) -> dict:
    """`rows`: postings seen on the latest collected day (MarketVacancies.open_postings)."""
    rows = list(rows)
    latest = max((row['last_seen_at'] for row in rows), default=None)
    current = distinct_postings(row for row in rows if latest is not None and is_fresh(row, latest))
    matches = is_junior_or_early if include_one_to_three else is_junior
    juniors = [row for row in current if matches(row)]
    totals = Counter(row['profession'] for row in current)
    junior_totals = Counter(row['profession'] for row in juniors)
    professions = [{'profession': name, 'junior': junior_totals[name], 'open': open_,
                    'share': round(junior_totals[name] / open_, 3)}
                   for name, open_ in totals.items() if open_ >= MIN_PROFESSION_OPEN and junior_totals[name]]
    professions.sort(key=lambda row: (-row['share'], -row['junior'], row['profession']))
    skills = Counter(skill for row in juniors for skill in set(row.get('skills') or []))
    companies = aggregate_companies(juniors, limit=COMPANIES_SHOWN, min_open=2)
    return {
        'updated': market_day(latest).isoformat() if latest else None,
        'open': len(current),
        'junior': len(juniors),
        'in_country': sum(row.get('location_country') == country for row in juniors),
        'remote': sum(row.get('location_country') != country for row in juniors),
        # hh states the experience it asks for; "1-3 years" is not counted as junior but is the next step up.
        'experience': {'none': sum(row.get('experience') == 'none' for row in current),
                       'one_to_three': sum(row.get('experience') == '1-3' for row in current)},
        'professions': professions,
        'skills': [{'skill': skill, 'share': round(count / len(juniors), 3)}
                   for skill, count in sorted(skills.items(), key=lambda pair: (-pair[1], pair[0]))[:SKILLS_SHOWN]],
        'companies': [{'company': row['company'], 'open': row['open']} for row in companies],
        'salary': salary_summary(juniors),
    }
