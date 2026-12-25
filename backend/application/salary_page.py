"""The public page of salaries: what open vacancies state, by profession, level, skill and city, side by side.

Only the market's own currency, so that every number of the page can be compared with every other; reposts count once.
"""
from collections import defaultdict
from collections.abc import Iterable

from application.city_pages import CITY_PAGES
from application.profession_pages import PAGES_BY_SLUG, salary_summary
from domain.languages import counted_as
from domain.postings import MARKET_CURRENCY, VACANCY_LEVELS, distinct_postings, every_city, matches_level

SKILL_SAMPLE = 30  # skills are many: with fewer salaries the top of the list would be chance
SKILLS_LISTED = 15


def salaries_overview(rows: Iterable[dict], country: str) -> dict:
    currency = MARKET_CURRENCY[country]
    postings = distinct_postings(rows)
    stated = [row for row in postings if str(row.get('salary_currency') or '').upper() == currency]

    def pay(some: list[dict]) -> dict | None:
        """count, median, p25 and p75, or None when too few state a salary."""
        return next(({key: group[key] for key in ('count', 'median', 'p25', 'p75')} for group in salary_summary(some)['groups']), None)

    # (None or a profession, None or a level) -> postings: a level is read from the title, so once per posting.
    by_profession: dict[tuple[str | None, str | None], list[dict]] = defaultdict(list)
    by_skill: dict[str, list[dict]] = defaultdict(list)
    by_city: dict[str, list[dict]] = defaultdict(list)
    for row in stated:
        levels = [level for level in VACANCY_LEVELS if matches_level(row, level)]
        for name in (None, *counted_as(row)):
            for level in (None, *levels):
                by_profession[name, level].append(row)
        for skill in set(row.get('skills') or ()):
            by_skill[skill].append(row)

    for posting in (posting for row in postings for posting in every_city(row)):
        if posting.get('location_country') == country and str(posting.get('salary_currency') or '').upper() == currency:
            by_city[str(posting.get('location_city'))].append(posting)

    def by_level(name: str | None) -> dict[str, dict | None]:
        return {level: pay(by_profession[name, level]) for level in VACANCY_LEVELS}

    professions = [{'profession': name, 'slug': slug, 'salary': pay(by_profession[name, None]), 'levels': by_level(name)}
                   for slug, name in PAGES_BY_SLUG.items()]
    skills = [{'skill': skill, **found} for skill, some in by_skill.items() if (found := pay(some)) and found['count'] >= SKILL_SAMPLE]
    cities = [{'city': city, **found} for city in CITY_PAGES[country] if (found := pay(by_city[city]))]
    return {
        'currency': currency, 'open': len(postings), 'with_salary': salary_summary(stated)['with_salary'],
        'salary': pay(stated), 'levels': by_level(None),
        'professions': sorted((row for row in professions if row['salary']), key=lambda row: (-row['salary']['median'], row['profession'])),
        'skills': sorted(skills, key=lambda row: (-row['median'], -row['count'], row['skill']))[:SKILLS_LISTED],
        'cities': sorted(cities, key=lambda row: (-row['median'], row['city'])),
    }
