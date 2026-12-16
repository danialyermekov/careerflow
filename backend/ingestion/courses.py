"""Precompute top courses for market-profile skills across supported languages.

    uv run python -m ingestion.courses  # backfill careerflow.skill_courses from stored recent vacancies
"""
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from typing import Any

import sqlalchemy as sa

from application.market_profiles import WINDOW_DAYS, build_profiles
from infrastructure.database import _fresh, _open_to, get_connection, upsert_skill_courses, vacancies

LANGUAGES = ('en', 'ru', 'kk')


def market_skills_from_rows(rows: Iterable[dict]) -> list[str]:
    """Sorted distinct skills present in offered market profiles (`ProfessionProfile.shares`)."""
    profiles = build_profiles(rows)
    return sorted({skill for profile in profiles.values() for skill in profile.shares})


def refresh(connection: sa.Connection, countries: Iterable[str], now: datetime, finder: Any = None) -> int:
    """Compute and upsert courses in all three languages for current market-profile skills."""
    since = now - timedelta(days=WINDOW_DAYS)
    skills: set[str] = set()
    for country in countries:
        rows = [dict(row._mapping) for row in connection.execute(
            sa.select(vacancies.c.profession, vacancies.c.skills)
            .where(vacancies.c.last_seen_at >= since, _fresh(now), _open_to(country)))]
        skills.update(market_skills_from_rows(rows))
    if not skills:
        return 0
    if finder is None:
        from infrastructure.ml.course_finder import CourseFinderService
        finder = CourseFinderService()
    entries = [(skill, lang, finder.find_courses(skill, lang))
               for skill in sorted(skills) for lang in LANGUAGES]
    return upsert_skill_courses(entries, connection=connection, updated_at=now)


def main() -> int:
    from ingestion.run import COUNTRIES

    stamp = datetime.now(timezone.utc)
    with get_connection() as connection:
        written = refresh(connection, COUNTRIES, stamp)
    print(f'skill courses: {written} rows written')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
