"""The open postings behind the market page's numbers, newest first, with the page's filters.

A posting is listed when it was seen on the latest collected day, like the "open now" count of the snapshot
(application/market_history.py), so the list and the count agree.
"""
import time
from collections import Counter
from collections.abc import Callable, Iterable
from datetime import datetime, timezone

from application.market_history import segment
from application.vacancy_matches import ALMOST_MAX_MISSING, MIN_JOB_SKILLS, PUBLIC_FIELDS, canonical_skills
from domain.postings import effective_work_format, eligibility, normalize_city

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

    def _filtered(
        self,
        profession: str | None,
        place: str | None,
        level: str | None,
        q: str | None = None,
        has_salary: bool = False,
        source: str | None = None,
        city: str | None = None,
        work_format: str | None = None,
        published_after: datetime | None = None,
    ) -> list[dict]:
        rows = segment(self.open_postings(profession), self.country, profession, place, level)
        query = (q or '').strip().lower()
        if query:
            rows = [row for row in rows
                    if query in (row.get('title') or '').lower() or query in (row.get('company') or '').lower()]
        if has_salary:
            rows = [row for row in rows if (row.get('salary_min') or 0) > 0 or (row.get('salary_max') or 0) > 0]
        if source:
            rows = [row for row in rows if row.get('source') == source]
        if city:
            target_city = normalize_city(city) or city.strip().lower()
            rows = [row for row in rows if (row.get('location_city') or '').lower() == target_city]
        if work_format:
            rows = [row for row in rows if effective_work_format(row) == work_format]
        if published_after is not None:
            cutoff = published_after if published_after.tzinfo else published_after.replace(tzinfo=timezone.utc)
            rows = [row for row in rows if _aware(row.get('published_at') or row['first_seen_at']) > cutoff]
        return rows

    def cities(self, profession: str | None, place: str | None, level: str | None, **filters) -> list[dict]:
        """Cities of the postings matching every filter but the city, most vacancies first: the city picker's
        options, so it never offers a city with nothing to show."""
        counts = Counter(row.get('location_city') for row in self._filtered(profession, place, level, **filters))
        counts.pop(None, None)
        counts.pop('', None)
        return [{'city': city, 'count': count} for city, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))]

    def get(
        self,
        profession: str | None,
        place: str | None,
        level: str | None,
        offset: int,
        limit: int,
        q: str | None = None,
        has_salary: bool = False,
        source: str | None = None,
        city: str | None = None,
        work_format: str | None = None,
        published_after: datetime | None = None,
    ) -> dict:
        rows = self._filtered(
            profession, place, level, q=q, has_salary=has_salary, source=source,
            city=city, work_format=work_format, published_after=published_after,
        )
        page = rows[offset:offset + limit]
        cities = self.cities(profession, place, level, q=q, has_salary=has_salary, source=source,
                             work_format=work_format, published_after=published_after)
        return {'total': len(rows), 'offset': offset, 'cities': cities, 'items': [
            {**{field: row.get(field) for field in PUBLIC_FIELDS},
             'work_format': effective_work_format(row),
             'eligibility': eligibility(row, self.country),
             'profession': row['profession'],
             'skills': list(dict.fromkeys(row.get('skills') or []))[:SKILLS_SHOWN],
             'published_at': _iso(row.get('published_at') or row['first_seen_at'])} for row in page]}

    def match(
        self,
        skills: Iterable[str],
        profession: str | None,
        place: str | None,
        level: str | None,
        offset: int,
        limit: int,
        q: str | None = None,
        has_salary: bool = False,
        source: str | None = None,
        bucket: str = 'all',
        city: str | None = None,
        work_format: str | None = None,
        published_after: datetime | None = None,
    ) -> dict:
        rows = self._filtered(
            profession, place, level, q=q, has_salary=has_salary, source=source,
            city=city, work_format=work_format, published_after=published_after,
        )
        known = canonical_skills(skills)
        scored: list[tuple[dict, list[str], list[str], list[str], list[str], bool]] = []
        counts = {'all': len(rows), 'exact': 0, 'one': 0, 'almost': 0, 'matched': 0}
        for row in rows:
            job_skills = list(dict.fromkeys(row.get('skills') or []))
            matched = [skill for skill in job_skills if skill in known]
            missing = [skill for skill in job_skills if skill not in known]
            nice = [skill for skill in dict.fromkeys(row.get('nice_skills') or [])
                    if skill not in job_skills and skill not in known]
            matchable = len(job_skills) >= MIN_JOB_SKILLS
            if matchable:
                gap = len(missing)
                if gap == 0:
                    counts['exact'] += 1
                    counts['matched'] += 1
                elif gap == 1:
                    counts['one'] += 1
                    counts['matched'] += 1
                elif gap <= ALMOST_MAX_MISSING:
                    counts['almost'] += 1
                    counts['matched'] += 1
            scored.append((row, job_skills, matched, missing, nice, matchable))

        if bucket == 'exact':
            selected = [entry for entry in scored if entry[5] and len(entry[3]) == 0]
        elif bucket == 'one':
            selected = [entry for entry in scored if entry[5] and len(entry[3]) == 1]
        elif bucket == 'almost':
            selected = [entry for entry in scored if entry[5] and 2 <= len(entry[3]) <= ALMOST_MAX_MISSING]
        elif bucket == 'matched':
            selected = [entry for entry in scored if entry[5] and len(entry[3]) <= ALMOST_MAX_MISSING]
        else:
            selected = scored

        if bucket != 'all':
            selected = sorted(selected, key=lambda entry: (
                len(entry[3]),
                -len(entry[2]),
                -_timestamp(entry[0].get('published_at') or entry[0]['first_seen_at']),
            ))

        page = selected[offset:offset + limit]
        return {
            'total': len(selected),
            'offset': offset,
            'counts': counts,
            'cities': self.cities(profession, place, level, q=q, has_salary=has_salary, source=source,
                                  work_format=work_format, published_after=published_after),
            'items': [
                {
                    **{field: row.get(field) for field in PUBLIC_FIELDS},
                    'work_format': effective_work_format(row),
                    'eligibility': eligibility(row, self.country),
                    'profession': row['profession'],
                    'skills': job_skills[:SKILLS_SHOWN],
                    'matched_skills': matched,
                    'missing_skills': missing,
                    'nice_skills': nice,
                    'matchable': matchable,
                    'published_at': _iso(row.get('published_at') or row['first_seen_at']),
                }
                for row, job_skills, matched, missing, nice, matchable in page
            ],
        }


def _aware(value: datetime | None) -> datetime:
    if not isinstance(value, datetime):
        return datetime.min.replace(tzinfo=timezone.utc)
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _timestamp(value: datetime | None) -> float:
    return value.timestamp() if isinstance(value, datetime) else 0.0


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None
