"""Live job-market facts added to the assistant's context when a question is asked.

The recommendation context is frozen when the profile is evaluated; vacancies change daily, so they
are read at question time. Postings are third-party text, so only titles, companies and canonical
skill names are passed on, and a database problem leaves the assistant working without them.
"""
from collections import Counter
from datetime import timedelta

from application.vacancy_matches import match_vacancies
from domain.postings import COUNTRY_NAMES, MARKETS, effective_work_format, every_city, in_city, normalize_city, shareable
from core.logging import log_failure
from infrastructure import database, market_store

COUNTRY = 'KZ'  # the default market
WINDOW_DAYS = 30
MAX_JOBS = 5
MAX_CITIES = 8
MAX_FIELD = 80


def result_skills(result: dict) -> list[str]:
    form = result.get('_formData') or {}
    if form.get('skills'):
        return [str(skill) for skill in form['skills'] if skill]
    return [item['skill'] for item in result.get('user_skills_ranked') or [] if item.get('skill')]


def result_country(result: dict) -> str:
    """The market a result was calculated for; results saved before the choice have none."""
    country = (result.get('_formData') or {}).get('country')
    return country if country in MARKETS else COUNTRY


def market_context(result: dict) -> str:
    profession = result.get('top_profession')
    if not profession:
        return ''
    country = result_country(result)
    try:
        rows = market_store.list_recent_vacancies(profession, country, database.now() - timedelta(days=WINDOW_DAYS))
    except Exception as error:
        log_failure('Assistant market context', error)
        return ''
    data = match_vacancies(rows, result_skills(result), country)
    if not data['total']:
        return ''
    market = data['market']
    lines = [
        f'## Live job market for {profession}',
        f'{data["total"]} vacancies open to candidates in {COUNTRY_NAMES[country]}, remote or on-site, collected over the last {WINDOW_DAYS} days '
        f'({"hh.ru" if country == "RU" else "hh.kz"}, freehire.me, Himalayas and Remote OK).',
    ]
    if not market['reliable']:
        lines.append('The sample is small, so treat the shares as an early signal and say so.')
    if market['coverage'] is not None:
        lines.append(f'The user covers {round(market["coverage"] * 100)}% of the required skills, weighted by how often each is asked.')
    if market['skills']:
        lines.append('Required skills by share of vacancies: ' + ', '.join(
            f'{item["skill"]} {round(item["share"] * 100)}% ({"has" if item["known"] else "missing"})' for item in market['skills']))
    if cities := _cities(rows, result_skills(result), country):
        lines.append(f'{profession} vacancies by city, and how many of them are close to the user\'s skills: {cities}. Close ones that '
                     'are not listed below are on CareerFlow\'s vacancies page: tell the user.')
    # A job the user shares no skill with is not "close", even with only two skills listed.
    jobs = [job for job in data['ready'] + data['almost'] if job['matched_skills'] and shareable(job)][:MAX_JOBS]
    if jobs:
        lines.append('Closest vacancies of the whole country, not of one city (missing required skills; nice-to-have skills never count as missing):')
        for job in jobs:
            title = _clip(job.get('title'))
            company = _clip(job.get('company'))
            missing = ', '.join(job['missing_skills']) or 'none'
            nice = ', '.join(job.get('nice_skills') or [])
            lines.append(f'- {title}{f" at {company}" if company else ""} ({_place(job)}): missing {missing}' + (f'; nice to have {nice}' if nice else ''))
    return '\n\n' + '\n'.join(lines) + '\n'


def _cities(rows: list[dict], skills: list[str], country: str) -> str:
    """The largest cities. In the context because the model often answered about a city without looking it up."""
    counts = Counter(posting['location_city'] for row in rows for posting in every_city(row)
                     if normalize_city(posting.get('location_city'), country) and posting.get('location_country') in (country, None))
    parts = []
    for city, _ in sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:MAX_CITIES]:
        found = match_vacancies(in_city(rows, city), skills, country)
        close = sum(bool(job['matched_skills']) for job in found['ready'] + found['almost'])
        parts.append(f'{city} {found["total"]} ({close} close)')
    return ', '.join(parts)


def _place(job: dict) -> str:
    cities = [city for city in (job.get('location_city'), *job.get('other_cities', ())) if city]
    return f'{", ".join(cities) or "city not stated"}, {effective_work_format(job) or "format not stated"}'


def _clip(value) -> str:
    return ' '.join(str(value or '').split())[:MAX_FIELD]
