"""What changed for a user this week: vacancies first seen in the last WEEK_DAYS days that fit their profile.

The profile is the user's latest saved result: its chosen profession and the skills from the form plus the roadmap
skills they marked done. Matching is vacancy_matches.match_vacancies over the open postings first seen this week,
so `ready` and `almost` mean what they mean on the results page.
"""
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone

from application.vacancy_matches import match_vacancies
from domain.postings import listed_at

WEEK_DAYS = 7
SHOWN = 5


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def weekly_summary(rows: Iterable[dict], profession: str, skills: Iterable[str], country: str = 'KZ') -> dict:
    """`rows`: the profession's open postings (MarketVacancies.open_postings). The week ends on the latest collected
    day, so a day without a collection does not shrink it."""
    rows = list(rows)
    latest = max((_aware(row['last_seen_at']) for row in rows), default=None)
    since = latest - timedelta(days=WEEK_DAYS) if latest else None
    fresh = [row for row in rows if since and listed_at(row) > since]
    matched = match_vacancies(fresh, skills, country)
    fitting = matched['ready'] + matched['almost']
    in_country = sum(item.get('location_country') == country for item in fitting)
    learn = max((skill for skill in matched['market']['skills'] if not skill['known'] and skill['unlocks']),
                key=lambda skill: (skill['unlocks'], skill['vacancies']), default=None)
    return {
        'profession': profession, 'days': WEEK_DAYS,
        'since': since.date().isoformat() if since else None,
        'new': len(fresh), 'ready': len(matched['ready']), 'almost': len(matched['almost']),
        'in_country': in_country, 'remote': len(fitting) - in_country,
        'vacancies': (matched['ready'] + matched['almost'])[:SHOWN],
        'learn': {'skill': learn['skill'], 'unlocks': learn['unlocks']} if learn else None,
    }
