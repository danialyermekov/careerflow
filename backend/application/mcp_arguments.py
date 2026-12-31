"""Reading the arguments of MCP tools, with an error that names the allowed values, and the shapes shared by answers."""
from __future__ import annotations

import re
from difflib import get_close_matches
from datetime import date, datetime, timedelta
from typing import Any

from application.employers import employer_key
from application.profession_names import resolve_profession
from application.source_names import source_display
from application.vacancy_matches import similar_skill, unrecognized_skills
from domain.postings import (
    CITY_TABLES,
    normalize_city,
    effective_work_format,
    is_junior,
    is_junior_or_early,
    is_lead,
    is_middle,
    is_senior,
    MARKETS as MARKET_CODES,
    matches_level,
    VACANCY_LEVELS,
)

RUSSIA_SINCE = date(2026, 12, 20)
MAX_SINCE = timedelta(days=90)

_SINCE_RE = re.compile(r'^\s*(\d+)\s*([hdw])\s*$', re.IGNORECASE)
_CURRENCY_TO_MARKET_RATE = {
    'KZ': {'KZT': 1.0, 'USD': 500.0, 'EUR': 540.0, 'RUB': 5.0},
    'RU': {'RUB': 1.0, 'USD': 100.0, 'EUR': 108.0, 'KZT': 0.2},
}


def resolve_country(raw: Any) -> str:
    if raw is None or not str(raw).strip():
        return 'KZ'
    code = str(raw).strip().upper()
    if code in MARKET_CODES:
        return code
    raise ValueError(f'Invalid country "{raw}". Allowed: {", ".join(MARKET_CODES)}.')


def resolve_place(raw: Any, country: str) -> str | None:
    if raw is None or not str(raw).strip():
        return None
    low = str(raw).strip().lower()
    if low in {'country', 'local', 'in_country', country.lower()}:
        return 'country'
    if low.upper() in MARKET_CODES:
        raise ValueError(f'place "{raw}" contradicts country="{country}". Pass country="{low.upper()}" for that market.')
    if low == 'remote':
        return 'remote'
    raise ValueError(f'Invalid place "{raw}". Allowed: country, remote.')


def resolve_choice(raw: Any, allowed: tuple[str, ...], field: str) -> str | None:
    if raw is None or not str(raw).strip():
        return None
    low = str(raw).strip().lower()
    if low in allowed:
        return low
    raise ValueError(f'Invalid {field} "{raw}". Allowed: {", ".join(allowed)}.')


def resolve_city(raw: Any, country: str) -> str | None:
    return normalize_city(raw, country) or (str(raw).strip().lower() if raw else None)


def city_note(cities: dict[str, str], opened: int = 0) -> dict[str, str]:
    """Why nothing is open in the asked cities (city: its market), when the reason is the question and not the market: the name is
    misspelt or the city belongs to the other market. {} when there is something, and for a known city of its market."""
    if opened:
        return {}
    notes = []
    for city, country in cities.items():
        if normalize_city(city, country) or city in CITY_TABLES[country].values():
            continue
        if elsewhere := next((code for code, table in CITY_TABLES.items() if normalize_city(city, code) or city in table.values()), None):
            notes.append(f'City "{city}" belongs to country="{elsewhere}", not "{country}".')
            continue
        close = dict.fromkeys(CITY_TABLES[code][name] for code in CITY_TABLES for name in get_close_matches(city, CITY_TABLES[code], n=3, cutoff=0.75))
        notes.append(f'Unknown city "{city}".' + (f' Did you mean: {", ".join(close)}?' if close else ''))
    return {'note': ' '.join(notes)} if notes else {}


def search_note(rows: list[dict], country: str, company: str | None, query: str | None = None) -> dict[str, str]:
    """Why a search over `rows` (the whole market) found nothing, when it is the name asked for: no such employer, or no title
    with these words. {} when the other filters are the reason."""
    names = {str(row.get('company') or '').strip() for row in rows} - {''}
    if company:
        asked = company.lower()
        if any(asked in name.lower() or employer_key(name) == employer_key(company) for name in names):
            return {}
        spelled: dict[str, str] = {}
        for name in sorted(names):  # "Halik" is close to "Halyk", the first word of "Halyk Bank"
            spelled.setdefault(name.lower(), name)
            spelled.setdefault(name.lower().split()[0], name)
        close = dict.fromkeys(spelled[found] for found in get_close_matches(asked, spelled, n=3, cutoff=0.75))
        return {'note': f'No employer named "{company}" has open vacancies in {country}.' + (f' Did you mean: {", ".join(close)}?' if close else '')}
    if query and not any(query.lower() in f'{row.get("title") or ""}\n{row.get("company") or ""}'.lower() for row in rows):
        return {'note': f'No open vacancy in {country} has "{query}" in its title or employer. `query` searches only these two, as written; '
                        'for a skill use skill_brief or match_skills_to_vacancies.'}
    return {}


def join_notes(*found: dict[str, str]) -> dict[str, str]:
    notes = [note['note'] for note in found if note]
    return {'note': ' '.join(notes)} if notes else {}


def listed_but_unknown(text: str) -> dict[str, Any]:
    """The entries of a list of skills that CareerFlow does not know, with the skill each may be a misspelling of. {} for prose:
    there is no telling which of its words were meant as skills."""
    entries = [entry.strip(' .•-\t') for entry in re.split(r'[,;\n]', text)]
    entries = [entry for entry in entries if entry]
    if not entries or any(len(entry.split()) > 4 for entry in entries):
        return {}
    unknown = unrecognized_skills(entries)
    guesses = {entry: guess for entry in unknown if len(entry) > 4 and (guess := similar_skill(entry))}  # SHAP is not SAP
    return {**({'unrecognized_skills': unknown} if unknown else {}), **({'did_you_mean': guesses} if guesses else {})}


def resolve_professions(raw: Any) -> list[str]:
    if raw is None:
        return []
    parts = [raw] if isinstance(raw, str) else list(raw)
    out: list[str] = []
    for chunk in parts:
        for token in str(chunk).replace(';', ',').split(','):
            if token.strip():
                canon = resolve_profession(token)
                if canon and canon not in out:
                    out.append(canon)
    return out


def unrecognized(skills: list[str]) -> dict[str, list[str]]:
    """The given skills nothing can match, for the answer; {} when every one was recognised."""
    unknown = unrecognized_skills(skills)
    return {'unrecognized_skills': unknown} if unknown else {}


MAX_SKILLS, MAX_SKILL_LENGTH = 200, 200  # as on the site


def parse_skills_arg(raw: Any) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, (str, list)):
        raise ValueError('Pass skills as a list of names, or as one comma-separated text.')
    items = [raw] if isinstance(raw, str) else raw
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        for chunk in str(item).replace(';', ',').split(','):
            c = chunk.strip()
            if c and c.lower() not in seen:
                seen.add(c.lower())
                out.append(c)
    if len(out) > MAX_SKILLS or any(len(skill) > MAX_SKILL_LENGTH for skill in out):
        raise ValueError(f'Pass at most {MAX_SKILLS} skills of at most {MAX_SKILL_LENGTH} characters each.')
    return out


def parse_since(raw: Any, now: datetime) -> datetime | None:
    if raw is None or not str(raw).strip():
        return None
    m = _SINCE_RE.match(str(raw))
    if not m:
        raise ValueError(f'Invalid since "{raw}". Use e.g. "24h", "3d", "7d", or "2w".')
    amount = int(m.group(1))
    unit = m.group(2).lower()
    if amount <= 0:
        raise ValueError('`since` must be positive.')
    hours = amount * {'h': 1, 'd': 24, 'w': 168}[unit]
    # Nothing older than MAX_SINCE is ever open, so a longer period only means "all of them" (and could overflow).
    return now - min(timedelta(hours=min(hours, 10**6)), MAX_SINCE)


_MIN_SALARY_RE = re.compile(
    r'^\s*([\$€₽])?\s*(\d{1,3}(?:[\s\u00a0,.]\d{3})+|\d+(?:[.,]\d+)?)\s*(k|к|m|м)?\s*'
    r'(kzt|rub|usd|eur|тг|тенге|руб\.?|₽|\$|€)?\s*$',
    re.IGNORECASE,
)
_THOUSANDS_RE = re.compile(r'^\d{1,3}(?:[\s\u00a0,.]\d{3})+$')
_CUR_MAP = {
    '$': 'USD', 'usd': 'USD',
    '€': 'EUR', 'eur': 'EUR',
    '₽': 'RUB', 'rub': 'RUB', 'руб': 'RUB', 'руб.': 'RUB',
    'kzt': 'KZT', 'тг': 'KZT', 'тенге': 'KZT',
}


def parse_bool(raw: Any, field: str = 'value') -> bool:
    if raw is None:
        return False
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        low = raw.strip().lower()
        if low in {'true', '1', 'yes'}:
            return True
        if low in {'false', '0', 'no', ''}:
            return False
    raise ValueError(f'Invalid {field} "{raw}". Expected a boolean (true or false).')


def parse_min_salary(raw: Any, country: str) -> int | None:
    if raw is None or isinstance(raw, bool):
        if isinstance(raw, bool):
            raise ValueError(f'Invalid min_salary "{raw}". Examples: "500k", "200k₽", "$3k", "2500eur".')
        return None
    text = str(raw).strip()
    if not text:
        return None
    m = _MIN_SALARY_RE.match(text) if len(text) <= 40 else None  # bounded length avoids backtracking
    if not m:
        raise ValueError(f'Invalid min_salary "{raw}". Examples: "500k", "200k₽", "$3k", "2500eur".')
    prefix, num_str, mult, suffix = m.groups()
    if prefix and suffix and _CUR_MAP.get(prefix.lower()) != _CUR_MAP.get(suffix.lower()):
        raise ValueError(f'Conflicting currencies in min_salary "{raw}".')
    seps = set(re.findall(r'[\s\u00a0,.]', num_str))
    if seps:
        if len(seps) > 1:
            raise ValueError(f'Invalid min_salary "{raw}". Examples: "500k", "200k₽", "$3k", "2500eur".')
        if mult:
            # With k/m multiplier: accept thousands-grouped integer ("1,500k") or decimal ("1,5m", "1.5k").
            if _THOUSANDS_RE.fullmatch(num_str):
                value = float(re.sub(r'[\s\u00a0,.]', '', num_str))
            else:
                value = float(num_str.replace(',', '.'))
        else:
            # Without k/m multiplier: separators are allowed only between 3-digit thousands groups.
            if not _THOUSANDS_RE.fullmatch(num_str):
                raise ValueError(f'Invalid min_salary "{raw}". Examples: "500k", "500 000", "3,000 USD".')
            value = float(re.sub(r'[\s\u00a0,.]', '', num_str))
    else:
        value = float(num_str)
    if mult and mult.lower() in {'k', 'к'}:
        value *= 1_000
    elif mult and mult.lower() in {'m', 'м'}:
        value *= 1_000_000
    if value <= 0:
        raise ValueError(f'Invalid min_salary "{raw}". Amount must be positive.')
    cur_token = (suffix or prefix or '').lower()
    currency = _CUR_MAP.get(cur_token, 'RUB' if country == 'RU' else 'KZT')
    rate = _CURRENCY_TO_MARKET_RATE[country][currency]
    return max(1, round(value * rate))


def normalize_level(item: dict) -> str | None:
    if is_lead(item):
        return 'lead'
    if is_senior(item):
        return 'senior'
    if is_middle(item):
        return 'middle'
    if is_junior(item):
        return 'junior'
    return 'junior-1-3' if is_junior_or_early(item) else None


def format_salary(item: dict) -> str | None:
    lo = item.get('salary_min')
    hi = item.get('salary_max')
    cur = (item.get('salary_currency') or '').upper()
    if not cur or (not lo and not hi):
        return None
    period = (item.get('salary_period') or '').lower()
    suffix = '/hr' if period in {'hour', 'hourly'} else ('/yr' if period in {'annual', 'year', 'yearly'} else '/mo')
    if lo and hi and lo != hi:
        return f'{int(lo)}-{int(hi)} {cur}{suffix}'
    val = lo if lo else hi
    if val is None:
        return None
    return f'{int(val)} {cur}{suffix}'


def compact_vacancy(item: dict, country: str) -> dict[str, Any]:
    """Compact vacancy row with zero description text (complies with hh.kz/hh.ru terms)."""
    out: dict[str, Any] = {}
    if item.get('source') and item.get('source_id'):
        out['id'] = f"{item['source']}:{item['source_id']}"
    out.update({
        'title': item.get('title') or '',
        'profession': item.get('profession') or '',
        'source': source_display(item.get('source'), item.get('url'), country),
        'url': item.get('url') or '',
    })
    company = (item.get('company') or '').strip()
    if company:
        out['company'] = company
    lvl = normalize_level(item)
    if lvl:
        out['level'] = lvl
    # "Junior / Middle" is found by either level: without the list, level=junior seems to return a middle's job.
    levels = [level for level in VACANCY_LEVELS if level != 'junior-1-3' and matches_level(item, level)]
    if len(levels) > 1:
        out['levels'] = levels
    if item.get('location_city'):
        out['city'] = item['location_city']
    wf = item.get('work_format') or effective_work_format(item)
    if wf:
        out['work_format'] = wf
    if item.get('eligibility'):
        out['eligibility'] = item['eligibility']
    sal = format_salary(item)
    if sal:
        out['salary'] = sal
    pub = item.get('published_at')
    if pub:
        out['published'] = str(pub)[:10]
    skills = list(item.get('skills') or [])
    if skills:
        out['skills'] = skills
    if 'matched_skills' in item or 'missing_skills' in item:
        matched = list(item.get('matched_skills') or [])
        missing = list(item.get('missing_skills') or [])
        out['fit'] = {
            'matched': len(matched),
            'total': len(matched) + len(missing),
            'missing': missing,
        }
    return out


def effective_compared_from(dates: list[str], compared_from: str | None) -> str | None:
    if not dates:
        return compared_from
    base = compared_from or dates[-1]
    ru_iso = RUSSIA_SINCE.isoformat()
    if dates[0] < ru_iso <= dates[-1] and base < ru_iso:
        base = ru_iso
    return next((d for d in dates if d >= base), dates[-1])


def count_comparable(dates: list[str], reconstructed: list[bool], compared_from: str | None) -> tuple[int, int]:
    days_counted = sum(1 for r in reconstructed if not r)
    if not dates or not compared_from:
        return days_counted, 0
    comparable = sum(1 for d, r in zip(dates, reconstructed) if not r and d >= compared_from)
    return days_counted, comparable


def translate_sources(sources: dict[str, int], country: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for raw, cnt in sources.items():
        name = source_display(raw, None, country)
        out[name] = out.get(name, 0) + int(cnt)
    return out


def iso(value: Any) -> Any:
    return value.isoformat() if isinstance(value, date) else value


def skill_shares(rows: list[dict]) -> list[dict[str, Any]]:
    return [{'skill': r['skill'], 'open': int(r['open']), 'share_pct': round(float(r['share']) * 100, 1)} for r in rows]


def history_days(history: dict) -> tuple[list[str], list[int], list[bool]]:
    """Days, open vacancies on each, and whether the day was restored later rather than counted then."""
    dates = [str(iso(d)) for d in (history.get('dates') or [])]
    totals = [int(v) for v in (history.get('totals') or [])]
    return dates, totals, [bool(r) for r in (history.get('reconstructed') or [False] * len(dates))]


def comparable_window(dates: list[str], reconstructed: list[bool], compared_from: Any) -> tuple[str | None, int, int]:
    """The day changes are counted from, the days counted, and those of them that can be compared."""
    start = effective_compared_from(dates, str(iso(compared_from)) if compared_from else None)
    return (start, *count_comparable(dates, reconstructed, start))
