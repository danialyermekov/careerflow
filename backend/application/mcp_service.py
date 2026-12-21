"""Read-only remote MCP server over Streamable HTTP (JSON-RPC 2.0) backed directly by in-process market services.

Exposes the 12 public KZ/RU market tools without login or local state so ChatGPT (Apps & Connectors),
Claude.ai (Custom Connectors), Cursor, and Claude Code (`--transport http`) connect directly to
`https://careerflow.live/mcp` with zero loopback HTTP overhead and zero extra runtime dependencies.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

from application.market_analytics import MarketAnalytics
from application.market_history import MarketHistory, segment
from application.market_vacancies import MarketVacancies
from application.profession_pages import MIN_SAMPLE, PROFESSIONS_BY_SLUG, salary_summary
from application.vacancy_matches import canonical_skills
from domain.postings import (
    MARKETS as MARKET_CODES,
    VACANCY_LEVELS,
    WORK_FORMATS,
    effective_work_format,
    eligibility,
    eligibility_values,
    is_junior,
    is_lead,
    is_middle,
    is_senior,
    normalize_city,
)
from ingestion.analytics import BREAKDOWN_DIMENSIONS
from ingestion.classify import PROFESSION_RULES, extract_skills as classify_extract_skills

SUPPORTED_PROTOCOLS = ('2025-06-18', '2025-03-26', '2024-11-05')
DEFAULT_PROTOCOL = '2025-03-26'
SERVER_INFO = {'name': 'careerflow', 'version': '0.5.3'}
PROFESSIONS: tuple[str, ...] = tuple(name for name, _ in PROFESSION_RULES)
VACANCY_SOURCES: tuple[str, ...] = ('hh', 'freehire', 'himalayas', 'remoteok')
PLACE_VALUES: tuple[str, ...] = ('country', 'remote')
ALL_ELIGIBILITY: tuple[str, ...] = ('kz', 'worldwide', 'kz_listed', 'ru', 'ru_listed')
RISING_MIN_PP = 0.01
RUSSIA_SINCE = date(2026, 12, 20)
MAX_EXTRACT_TEXT_LEN = 20_000

SERVER_INSTRUCTIONS = (
    'Daily-updated IT job-market data for Kazakhstan (KZ, default) and Russia (RU) from careerflow.live. '
    'Pass country="RU" for Russian cities or RUB. '
    'Tracked professions (accepts canonical names or aliases; call list_roles for live counts): '
    'Data Analyst (da), Data Scientist (ds), Data Engineer (de), Business Analyst (ba), '
    'Machine Learning Engineer (ml), QA Engineer (qa), Product Manager (pm), Project Manager (proj), '
    'UI/UX Designer (ux), Mobile Developer (mobile), Frontend Developer (fe), Full-stack Developer (fs), '
    'Backend Developer (be), 1C Developer (1c), DevOps / Cloud Engineer (devops/cloud), '
    'Cybersecurity Engineer (sec), System Administrator (sysadmin), IT Support / Helpdesk (support), '
    'Solutions Architect (architect), Software Engineer (se). '
    'Skills are normalized server-side (case-insensitive + common synonyms like PyTorch/k8s/Postgres/Power BI); '
    'for a CV or bio, call extract_skills first, then match_skills_to_vacancies -> what_if_skills. '
    'min_salary defaults to KZT for KZ and RUB for RU when no currency symbol/code is provided. '
    'Comparable trend history starts 2026-12-20 (after RU expansion); trend tools return insufficient_history=true '
    'until at least `days` consecutive comparable days exist (never extrapolate; use smaller days or report current open). '
    'Raw vacancy descriptions are never returned (hh.kz/hh.ru terms); use get_vacancy(id) for full extracted skills and url.'
)

_ALIASES: dict[str, str] = {
    'da': 'Data Analyst',
    'ds': 'Data Scientist',
    'de': 'Data Engineer',
    'ba': 'Business Analyst',
    'ml': 'Machine Learning Engineer',
    'mle': 'Machine Learning Engineer',
    'qa': 'QA Engineer',
    'pm': 'Product Manager',
    'proj': 'Project Manager',
    'ux': 'UI/UX Designer',
    'ui': 'UI/UX Designer',
    'mobile': 'Mobile Developer',
    'fe': 'Frontend Developer',
    'frontend': 'Frontend Developer',
    'fs': 'Full-stack Developer',
    'fullstack': 'Full-stack Developer',
    'be': 'Backend Developer',
    'backend': 'Backend Developer',
    '1c': '1C Developer',
    '1с': '1C Developer',
    'cloud': 'DevOps / Cloud Engineer',
    'devops': 'DevOps / Cloud Engineer',
    'sec': 'Cybersecurity Engineer',
    'security': 'Cybersecurity Engineer',
    'sysadmin': 'System Administrator',
    'support': 'IT Support / Helpdesk',
    'architect': 'Solutions Architect',
    'se': 'Software Engineer',
    'swe': 'Software Engineer',
    'аналитик данных': 'Data Analyst',
    'дата саентист': 'Data Scientist',
    'дата инженер': 'Data Engineer',
    'бизнес аналитик': 'Business Analyst',
    'тестировщик': 'QA Engineer',
    'бэкенд': 'Backend Developer',
    'фронтенд': 'Frontend Developer',
}

_SOURCE_LABELS = {'freehire': 'freehire.me', 'himalayas': 'Himalayas', 'remoteok': 'Remote OK'}
_SINCE_RE = re.compile(r'^\s*(\d+)\s*([hdw])\s*$', re.IGNORECASE)
_MIN_SALARY_RE = re.compile(r'^\s*([\$€₽])?\s*(\d+(?:[.,]\d+)?)\s*(k|к|m|м)?\s*(kzt|rub|usd|eur|тг|тенге|руб|₽|\$|€)?\s*$', re.IGNORECASE)
_CURRENCY_TO_MARKET_RATE = {
    'KZ': {'KZT': 1.0, 'USD': 500.0, 'EUR': 540.0, 'RUB': 5.0},
    'RU': {'RUB': 1.0, 'USD': 100.0, 'EUR': 108.0, 'KZT': 0.2},
}
_READONLY_ANNOTATIONS = {
    'readOnlyHint': True,
    'destructiveHint': False,
    'idempotentHint': True,
    'openWorldHint': False,
}


def _resolve_country(raw: Any) -> str:
    if raw is None or not str(raw).strip():
        return 'KZ'
    code = str(raw).strip().upper()
    if code in MARKET_CODES:
        return code
    raise ValueError(f'Invalid country "{raw}". Allowed: {", ".join(MARKET_CODES)}.')


def _resolve_place(raw: Any) -> str | None:
    if raw is None or not str(raw).strip():
        return None
    low = str(raw).strip().lower()
    if low in {'country', 'kz', 'ru', 'local', 'in_country'}:
        return 'country'
    if low == 'remote':
        return 'remote'
    raise ValueError(f'Invalid place "{raw}". Allowed: country, remote.')


def _resolve_choice(raw: Any, allowed: tuple[str, ...], field: str) -> str | None:
    if raw is None or not str(raw).strip():
        return None
    low = str(raw).strip().lower()
    if low in allowed:
        return low
    raise ValueError(f'Invalid {field} "{raw}". Allowed: {", ".join(allowed)}.')


def _resolve_profession(raw: Any) -> str | None:
    if raw is None or not str(raw).strip():
        return None
    text = str(raw).strip()
    low = text.lower()
    if low in _ALIASES:
        return _ALIASES[low]
    if low in PROFESSIONS_BY_SLUG:
        return PROFESSIONS_BY_SLUG[low]
    for name in PROFESSIONS:
        if name.lower() == low:
            return name
    raise ValueError(f'Unknown profession "{text}". Valid professions: {", ".join(PROFESSIONS)}.')


def _resolve_professions(raw: Any) -> list[str]:
    if raw is None:
        return []
    parts = [raw] if isinstance(raw, str) else list(raw)
    out: list[str] = []
    for chunk in parts:
        for token in str(chunk).replace(';', ',').split(','):
            if token.strip():
                canon = _resolve_profession(token)
                if canon and canon not in out:
                    out.append(canon)
    return out


def _parse_skills_arg(raw: Any) -> list[str]:
    if raw is None:
        return []
    items = [raw] if isinstance(raw, str) else list(raw)
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        for chunk in str(item).replace(';', ',').split(','):
            c = chunk.strip()
            if c and c.lower() not in seen:
                seen.add(c.lower())
                out.append(c)
    return out


def _parse_since(raw: Any, now: datetime) -> datetime | None:
    if raw is None or not str(raw).strip():
        return None
    m = _SINCE_RE.match(str(raw))
    if not m:
        raise ValueError(f'Invalid since "{raw}". Use e.g. "24h", "3d", "7d", or "2w".')
    amount = int(m.group(1))
    unit = m.group(2).lower()
    if amount <= 0:
        raise ValueError('`since` must be positive.')
    delta = timedelta(hours=amount) if unit == 'h' else timedelta(days=amount * (7 if unit == 'w' else 1))
    return now - delta


def _parse_min_salary(raw: Any, country: str) -> int | None:
    if raw is None or not str(raw).strip():
        return None
    m = _MIN_SALARY_RE.match(str(raw))
    if not m:
        raise ValueError(f'Invalid min_salary "{raw}". Examples: "500k", "200k₽", "$3k", "2500eur".')
    prefix, num_str, mult, suffix = m.groups()
    value = float(num_str.replace(',', '.'))
    if mult and mult.lower() in {'k', 'к'}:
        value *= 1_000
    elif mult and mult.lower() in {'m', 'м'}:
        value *= 1_000_000
    cur_token = (suffix or prefix or '').lower()
    cur_map = {
        '$': 'USD', 'usd': 'USD',
        '€': 'EUR', 'eur': 'EUR',
        '₽': 'RUB', 'rub': 'RUB', 'руб': 'RUB',
        'kzt': 'KZT', 'тг': 'KZT', 'тенге': 'KZT',
    }
    currency = cur_map.get(cur_token, 'RUB' if country == 'RU' else 'KZT')
    rate = _CURRENCY_TO_MARKET_RATE[country][currency]
    return max(1, round(value * rate))


def _source_display(source: str | None, url: str | None, country: str) -> str:
    low = (source or '').strip().lower()
    if low == 'hh':
        if url:
            host = (urlparse(str(url)).hostname or '').lower().removeprefix('www.')
            if host.endswith('hh.ru'):
                return 'hh.ru'
            if host.endswith('hh.kz'):
                return 'hh.kz'
        return 'hh.ru' if country == 'RU' else 'hh.kz'
    return _SOURCE_LABELS.get(low, source or 'unknown')


def _normalize_level(item: dict) -> str | None:
    if is_lead(item):
        return 'lead'
    if is_senior(item):
        return 'senior'
    if is_middle(item):
        return 'middle'
    if is_junior(item):
        return 'junior'
    return None


def _format_salary(item: dict) -> str | None:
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


def _compact_vacancy(item: dict, country: str) -> dict[str, Any]:
    """Compact vacancy row with zero description text (complies with hh.kz/hh.ru terms)."""
    out: dict[str, Any] = {}
    if item.get('source') and item.get('source_id'):
        out['id'] = f"{item['source']}:{item['source_id']}"
    out.update({
        'title': item.get('title') or '',
        'profession': item.get('profession') or '',
        'source': _source_display(item.get('source'), item.get('url'), country),
        'url': item.get('url') or '',
    })
    company = (item.get('company') or '').strip()
    if company:
        out['company'] = company
    lvl = _normalize_level(item)
    if lvl:
        out['level'] = lvl
    if item.get('location_city'):
        out['city'] = item['location_city']
    wf = item.get('work_format') or effective_work_format(item)
    if wf:
        out['work_format'] = wf
    if item.get('eligibility'):
        out['eligibility'] = item['eligibility']
    sal = _format_salary(item)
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


def _effective_compared_from(dates: list[str], compared_from: str | None) -> str | None:
    if not dates:
        return compared_from
    base = compared_from or dates[-1]
    ru_iso = RUSSIA_SINCE.isoformat()
    if dates[0] < ru_iso <= dates[-1] and base < ru_iso:
        base = ru_iso
    return next((d for d in dates if d >= base), dates[-1])


def _count_comparable(dates: list[str], reconstructed: list[bool], compared_from: str | None) -> tuple[int, int]:
    days_counted = sum(1 for r in reconstructed if not r)
    if not dates or not compared_from:
        return days_counted, 0
    comparable = sum(1 for d, r in zip(dates, reconstructed) if not r and d >= compared_from)
    return days_counted, comparable


def _translate_sources(sources: dict[str, int], country: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for raw, cnt in sources.items():
        name = _source_display(raw, None, country)
        out[name] = out.get(name, 0) + int(cnt)
    return out


# --- Tool catalog (exact 12 public read-only tools matching careerflow-cli/mcp_readonly.py) ---

def _prop_enum(values: tuple[str, ...], desc: str) -> dict[str, Any]:
    return {'type': 'string', 'enum': list(values), 'description': desc}


def _tool_def(name: str, description: str, properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        'name': name,
        'description': description,
        'inputSchema': {
            'type': 'object',
            'properties': properties,
            **({'required': required} if required else {}),
        },
        'annotations': dict(_READONLY_ANNOTATIONS),
    }


_COUNTRY_PROP = _prop_enum(MARKET_CODES, 'Market: KZ (default) or RU.')
_PLACE_PROP = _prop_enum(PLACE_VALUES, 'Location scope: country or remote.')
_LEVEL_PROP = _prop_enum(VACANCY_LEVELS, 'Seniority level.')
_FORMAT_PROP = _prop_enum(WORK_FORMATS, 'Work format: office, hybrid, or remote.')
_ELIGIBILITY_PROP = _prop_enum(ALL_ELIGIBILITY, 'Eligibility: kz/kz_listed (KZ), ru/ru_listed (RU), or worldwide.')
_SOURCE_PROP = _prop_enum(VACANCY_SOURCES, 'Job board source.')
_PROFESSION_PROP = _prop_enum(PROFESSIONS, 'Tracked IT profession (also accepts short aliases like da, ds, de, ml, be).')
_DIMENSION_PROP = _prop_enum(BREAKDOWN_DIMENSIONS, 'Market breakdown dimension.')
_MIN_SALARY_PROP = {
    'type': 'string',
    'description': (
        'Minimum monthly salary. Defaults to KZT for KZ and RUB for RU when no currency is specified; '
        'also accepts KZT/RUB/USD/EUR symbols or codes (e.g. "500k", "200k RUB", "$3k", "2500 EUR").'
    ),
}
_SKILLS_ARRAY_PROP = {
    'type': 'array',
    'items': {'type': 'string'},
    'description': (
        'Skills list (normalized server-side: case-insensitive + common synonyms like PyTorch/k8s/Postgres/Power BI). '
        'For a CV or bio, call extract_skills first.'
    ),
}

MCP_TOOLS: list[dict[str, Any]] = [
    _tool_def(
        'list_roles',
        'List all 20 tracked IT professions with canonical names, short aliases, and current open vacancy counts.',
        {'country': _COUNTRY_PROP},
    ),
    _tool_def(
        'extract_skills',
        'Extract and normalize canonical CareerFlow IT skills from a pasted CV, bio, or skills text (stateless, never stored). Feed output into match_skills_to_vacancies or what_if_skills.',
        {
            'text': {
                'type': 'string',
                'description': 'Candidate CV, bio, or free-text skills description (up to 20,000 chars).',
            },
        },
        required=['text'],
    ),
    _tool_def(
        'market_overview',
        'Daily IT market snapshot: open counts, in-country/remote, 7d new, sources, top roles/skills.',
        {
            'profession': _PROFESSION_PROP,
            'place': _PLACE_PROP,
            'level': _LEVEL_PROP,
            'country': _COUNTRY_PROP,
        },
    ),
    _tool_def(
        'search_vacancies',
        'Search daily-updated IT vacancies (no descriptions; returns id for get_vacancy). Filters: profession, company, city, work_format, eligibility, level, query, salary_only, min_salary, exclude, since, place, source, limit (1-50).',
        {
            'profession': {'type': 'string', 'description': 'Single or comma-separated role names/aliases (see list_roles).'},
            'company': {'type': 'string', 'description': 'Filter by employer name (normalized, e.g. Kaspi, Halyk, Kolesa, Yandex).'},
            'city': {'type': 'string', 'description': 'City slug or name (e.g. almaty, astana, moscow).'},
            'work_format': _FORMAT_PROP,
            'eligibility': _ELIGIBILITY_PROP,
            'level': _LEVEL_PROP,
            'query': {'type': 'string', 'description': 'Keyword search in title or company.'},
            'salary_only': {'type': 'boolean', 'description': 'Only postings with stated salary.'},
            'min_salary': _MIN_SALARY_PROP,
            'exclude': {'type': 'string', 'description': 'Comma-separated keywords/companies to exclude.'},
            'since': {'type': 'string', 'description': 'Freshness window: 24h, 3d, 7d, or 2w.'},
            'place': _PLACE_PROP,
            'source': _SOURCE_PROP,
            'country': _COUNTRY_PROP,
            'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50, 'description': 'Max results (default 20).'},
        },
    ),
    _tool_def(
        'get_vacancy',
        'Full structured details for one open vacancy by id (from search_vacancies, e.g. "hh:12345") or url: all extracted required_skills, nice_skills, experience, salary, format, city, and direct url (raw posting text is omitted per hh.kz/hh.ru terms).',
        {
            'id': {'type': 'string', 'description': 'Vacancy id (e.g. "hh:12345") or exact vacancy url.'},
            'country': _COUNTRY_PROP,
        },
        required=['id'],
    ),
    _tool_def(
        'top_companies',
        'Rank top currently hiring companies by open vacancies with salary count, top 3 skills, and sources. Filterable by role, city, format, level, source.',
        {
            'profession': _PROFESSION_PROP,
            'place': _PLACE_PROP,
            'level': _LEVEL_PROP,
            'city': {'type': 'string', 'description': 'City slug or name.'},
            'work_format': _FORMAT_PROP,
            'eligibility': _ELIGIBILITY_PROP,
            'source': _SOURCE_PROP,
            'country': _COUNTRY_PROP,
            'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50, 'description': 'Max companies (default 20).'},
        },
    ),
    _tool_def(
        'top_skills',
        'Top IT skills by share (%) and open count (updated daily). Optional role, place, level, limit.',
        {
            'profession': _PROFESSION_PROP,
            'place': _PLACE_PROP,
            'level': _LEVEL_PROP,
            'country': _COUNTRY_PROP,
            'limit': {'type': 'integer', 'minimum': 1, 'maximum': 30, 'description': 'Number of skills (default 15).'},
        },
    ),
    _tool_def(
        'salary_stats',
        'Monthly salary p25/median/p75/n by currency (excludes hourly; min_sample=5). Pass role + optional filters.',
        {
            'profession': _PROFESSION_PROP,
            'place': _PLACE_PROP,
            'level': _LEVEL_PROP,
            'country': _COUNTRY_PROP,
        },
        required=['profession'],
    ),
    _tool_def(
        'compare_professions',
        'Compare 2-6 IT roles: open, in-country/remote, 7d new, juniors, salaries, sources, top 5 skills.',
        {
            'professions': {
                'type': 'array',
                'items': _PROFESSION_PROP,
                'minItems': 2,
                'maxItems': 6,
            },
            'place': _PLACE_PROP,
            'level': _LEVEL_PROP,
            'country': _COUNTRY_PROP,
        },
        required=['professions'],
    ),
    _tool_def(
        'match_skills_to_vacancies',
        'Match candidate skills to daily-updated vacancies: counts (all, missing_0, missing_1, missing_2_3), ready_count, matched_count, top_missing_skills, top matches (returns id for get_vacancy). Skills are normalized server-side.',
        {
            'skills': _SKILLS_ARRAY_PROP,
            'profession': {'type': 'string', 'description': 'Optional single or comma-separated roles/aliases (see list_roles).'},
            'company': {'type': 'string', 'description': 'Filter by employer name (e.g. Kaspi, Halyk, Kolesa).'},
            'place': _PLACE_PROP,
            'city': {'type': 'string'},
            'work_format': _FORMAT_PROP,
            'eligibility': _ELIGIBILITY_PROP,
            'level': _LEVEL_PROP,
            'since': {'type': 'string'},
            'min_salary': _MIN_SALARY_PROP,
            'exclude': {'type': 'string'},
            'country': _COUNTRY_PROP,
            'missing_max': {'type': 'integer', 'minimum': 0, 'maximum': 3, 'description': 'Max missing skills (default 1).'},
            'limit': {'type': 'integer', 'minimum': 1, 'maximum': 25, 'description': 'Max items returned (default 20).'},
        },
        required=['skills'],
    ),
    _tool_def(
        'role_brief',
        'Single-turn role dossier: open, 7d new, salaries (with n), top 10 skills, sources, top cities.',
        {
            'profession': _PROFESSION_PROP,
            'country': _COUNTRY_PROP,
            'place': _PLACE_PROP,
            'level': _LEVEL_PROP,
        },
        required=['profession'],
    ),
    _tool_def(
        'get_cities_breakdown',
        'City & remote split: open counts per city plus work formats, salaries (min_sample=5), top skills.',
        {
            'profession': _PROFESSION_PROP,
            'country': _COUNTRY_PROP,
            'level': _LEVEL_PROP,
            'source': _SOURCE_PROP,
            'top': {'type': 'integer', 'minimum': 1, 'maximum': 30, 'description': 'Top cities count (default 15).'},
        },
    ),
    _tool_def(
        'compare_cities',
        'Compare 2-6 cities side by side across KZ and/or RU: open vacancies, market share (within each city\'s country), office/hybrid/remote split, monthly salaries (min_sample=5), top 5 skills, top roles, and sources. Auto-detects country for known KZ/RU cities when `country` is omitted, or accepts explicit "city:kz" / "city:ru" suffixes.',
        {
            'cities': {
                'type': 'array',
                'items': {'type': 'string'},
                'minItems': 2,
                'maxItems': 6,
                'description': '2-6 city names or slugs (EN/RU/KK), optionally with :kz/:ru suffix (e.g. ["almaty", "astana", "moscow"] or ["almaty:kz", "moscow:ru"]).',
            },
            'profession': _PROFESSION_PROP,
            'level': _LEVEL_PROP,
            'source': _SOURCE_PROP,
            'country': _prop_enum(MARKET_CODES, 'Optional default market (KZ or RU) when comparing within one market; omit to auto-detect known KZ/RU cities.'),
        },
        required=['cities'],
    ),
    _tool_def(
        'profession_trend',
        'Daily open-vacancy trend, % change & 7d new for one role (days=7..90). Comparable history starts 2026-12-20; returns delta only when comparable_days >= days, else insufficient_history=true (do not extrapolate).',
        {
            'profession': _PROFESSION_PROP,
            'days': {'type': 'integer', 'minimum': 7, 'maximum': 90, 'description': 'Window in days (default 30).'},
            'country': _COUNTRY_PROP,
            'place': _PLACE_PROP,
            'level': _LEVEL_PROP,
        },
        required=['profession'],
    ),
    _tool_def(
        'skill_trend',
        'Daily demand share & pp change for skills (days=7..90, optional role). Skills are normalized server-side. Comparable history starts 2026-12-20; returns change_pp only when comparable_days >= days, else insufficient_history=true.',
        {
            'skills': _SKILLS_ARRAY_PROP,
            'profession': _PROFESSION_PROP,
            'days': {'type': 'integer', 'minimum': 7, 'maximum': 90},
            'country': _COUNTRY_PROP,
        },
        required=['skills'],
    ),
    _tool_def(
        'rising_skills',
        'Top rising (>=+1 pp) & falling (<=-1 pp) skills (days=7..90, min_sample=5). Comparable history starts 2026-12-20; returns lists only when comparable_days >= days, else insufficient_history=true.',
        {
            'profession': _PROFESSION_PROP,
            'days': {'type': 'integer', 'minimum': 7, 'maximum': 90},
            'country': _COUNTRY_PROP,
            'limit': {'type': 'integer', 'minimum': 1, 'maximum': 15},
        },
    ),
    _tool_def(
        'what_if_skills',
        'Simulate adding add_skills to skills: before/after ready counts & newly unlocked vacancies. Skills are normalized server-side.',
        {
            'skills': _SKILLS_ARRAY_PROP,
            'add_skills': {
                'type': 'array',
                'items': {'type': 'string'},
                'description': 'Skills to simulate adding (normalized server-side).',
            },
            'profession': {'type': 'string', 'description': 'Optional single or comma-separated roles/aliases.'},
            'place': _PLACE_PROP,
            'city': {'type': 'string'},
            'work_format': _FORMAT_PROP,
            'eligibility': _ELIGIBILITY_PROP,
            'level': _LEVEL_PROP,
            'country': _COUNTRY_PROP,
            'missing_max': {'type': 'integer', 'minimum': 0, 'maximum': 3},
            'limit': {'type': 'integer', 'minimum': 1, 'maximum': 20},
        },
        required=['skills', 'add_skills'],
    ),
    _tool_def(
        'salary_trend',
        'Daily monthly-salary quantiles (p25/median/p75, min_sample=5) & salary-transparency share over 7-365d. Comparable history starts 2026-12-20; returns change only when comparable_days >= days.',
        {
            'profession': _PROFESSION_PROP,
            'level': _LEVEL_PROP,
            'currency': {'type': 'string', 'description': 'Optional 3-letter ISO currency code (KZT, RUB, USD, EUR).'},
            'days': {'type': 'integer', 'minimum': 7, 'maximum': 365, 'description': 'Window in days (default 30).'},
            'country': _COUNTRY_PROP,
        },
    ),
    _tool_def(
        'market_breakdown_trend',
        'Daily market share trend by level, experience, work_format, eligibility, city, or source (7-365d). Comparable history starts 2026-12-20; returns deltas only when comparable_days >= days.',
        {
            'dimension': _DIMENSION_PROP,
            'profession': _PROFESSION_PROP,
            'days': {'type': 'integer', 'minimum': 7, 'maximum': 365},
            'country': _COUNTRY_PROP,
        },
        required=['dimension'],
    ),
    _tool_def(
        'hiring_velocity',
        'Daily open, new, closed vacancies, net flow, median days open (min_sample=5), and unique hiring companies (7-365d). Comparable history starts 2026-12-20; returns change only when comparable_days >= days.',
        {
            'profession': _PROFESSION_PROP,
            'days': {'type': 'integer', 'minimum': 7, 'maximum': 365},
            'country': _COUNTRY_PROP,
        },
    ),
    _tool_def(
        'top_companies_weekly',
        'Weekly top hiring companies (1-52w): open count, WoW change (requires completed weeks >= max(2, weeks) since 2026-12-20), salary count, top roles.',
        {
            'weeks': {'type': 'integer', 'minimum': 1, 'maximum': 52},
            'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50},
            'country': _COUNTRY_PROP,
        },
    ),
]

TOOL_NAMES: frozenset[str] = frozenset(t['name'] for t in MCP_TOOLS)


def execute_tool(
    name: str,
    args: dict[str, Any],
    *,
    get_history: Callable[[str], MarketHistory],
    get_postings: Callable[[str], MarketVacancies],
    get_juniors: Callable[[str, str | None], dict],
    get_analytics: Callable[[str], MarketAnalytics] | None = None,
    now_fn: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
) -> dict[str, Any]:
    """Execute one read-only MCP market tool against in-process cached services."""
    if name not in TOOL_NAMES:
        raise KeyError(f'Unknown tool: {name}')

    if name == 'extract_skills':
        raw_text = args.get('text')
        if not isinstance(raw_text, str) or not raw_text.strip():
            raise ValueError('`text` must be a non-empty string (CV, bio, or skills text).')
        snippet = raw_text[:MAX_EXTRACT_TEXT_LEN]
        found = list(classify_extract_skills(snippet))
        # Also catch bare comma-separated short tokens via canonical_skills
        if ',' in snippet or ';' in snippet:
            extra = sorted(canonical_skills(_parse_skills_arg(snippet)))
            for sk in extra:
                if sk not in found:
                    found.append(sk)
        return {
            'skills': found,
            'count': len(found),
            'truncated': len(raw_text) > MAX_EXTRACT_TEXT_LEN,
            'note': 'Canonical CareerFlow skill names; pass directly into match_skills_to_vacancies or what_if_skills.',
        }

    country = _resolve_country(args.get('country'))
    history = get_history(country)
    postings = get_postings(country)

    if name == 'list_roles':
        data = history.get(None, 30)
        open_by_prof = {str(p['profession']): int(p['open']) for p in (data.get('professions') or [])}
        aliases_by_prof: dict[str, list[str]] = {p: [] for p in PROFESSIONS}
        for alias, canon in _ALIASES.items():
            if canon in aliases_by_prof and alias.isascii():
                aliases_by_prof[canon].append(alias)
        updated = data.get('updated')
        return {
            'country': country,
            'updated': updated.isoformat() if isinstance(updated, date) else updated,
            'roles': [
                {
                    'profession': prof,
                    'aliases': aliases_by_prof[prof],
                    'open': open_by_prof.get(prof, 0),
                }
                for prof in PROFESSIONS
            ],
        }

    if name == 'get_vacancy':
        raw_id = str(args.get('id') or '').strip()
        if not raw_id:
            raise ValueError('`id` is required (pass id from search_vacancies, e.g. "hh:12345", or vacancy url).')
        rows = postings.open_postings(None)
        matched_row: dict | None = None
        if ':' in raw_id and not raw_id.startswith(('http://', 'https://')):
            src, sid = raw_id.split(':', 1)
            src_low = src.strip().lower()
            sid_clean = sid.strip()
            for r in rows:
                if (r.get('source') or '').lower() == src_low and str(r.get('source_id') or '') == sid_clean:
                    matched_row = r
                    break
        if matched_row is None:
            for r in rows:
                if str(r.get('url') or '').strip() == raw_id or str(r.get('source_id') or '') == raw_id:
                    matched_row = r
                    break
        if matched_row is None:
            raise ValueError(f'Open vacancy "{raw_id}" not found in {country} market.')
        req_skills = list(dict.fromkeys(matched_row.get('skills') or ()))
        nice_skills = [s for s in dict.fromkeys(matched_row.get('nice_skills') or ()) if s not in req_skills]
        pub = matched_row.get('published_at') or matched_row.get('first_seen_at')
        out: dict[str, Any] = {
            'id': f"{matched_row['source']}:{matched_row['source_id']}",
            'country': country,
            'title': matched_row.get('title') or '',
            'profession': matched_row.get('profession') or '',
            'source': _source_display(matched_row.get('source'), matched_row.get('url'), country),
            'url': matched_row.get('url') or '',
            'required_skills': req_skills,
            'nice_skills': nice_skills,
            'description_policy': 'Full posting text is omitted by MCP (hh.kz/hh.ru terms); open url for full text.',
        }
        company_name = (matched_row.get('company') or '').strip()
        if company_name:
            out['company'] = company_name
        lvl = _normalize_level(matched_row)
        if lvl:
            out['level'] = lvl
        if matched_row.get('experience'):
            out['experience'] = matched_row['experience']
        if matched_row.get('location_city'):
            out['city'] = matched_row['location_city']
        wf = effective_work_format(matched_row)
        if wf:
            out['work_format'] = wf
        elig_val = eligibility(matched_row, country)
        if elig_val:
            out['eligibility'] = elig_val
        sal = _format_salary(matched_row)
        if sal:
            out['salary'] = sal
        if pub:
            out['published'] = pub.isoformat()[:10] if isinstance(pub, datetime) else str(pub)[:10]
        return out

    if name == 'top_companies':
        prof = _resolve_profession(args.get('profession'))
        place = _resolve_place(args.get('place'))
        level = _resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
        work_format = _resolve_choice(args.get('work_format'), WORK_FORMATS, 'work_format')
        elig = _resolve_choice(args.get('eligibility'), eligibility_values(country), 'eligibility')
        source = _resolve_choice(args.get('source'), VACANCY_SOURCES, 'source')
        city = normalize_city(args.get('city'), country) or (str(args['city']).strip().lower() if args.get('city') else None)
        limit = max(1, min(50, int(args.get('limit') or 20)))
        items = postings.companies(
            profession=prof, place=place, level=level, city=city,
            work_format=work_format, source=source, eligibility_filter=elig, limit=limit,
        )
        return {
            'country': country,
            'profession': prof,
            'city': city,
            'work_format': work_format,
            'level': level,
            'updated': postings.updated(prof),
            'companies': [
                {
                    'company': row['company'],
                    'open': int(row['open']),
                    'with_salary': int(row['with_salary']),
                    'top_skills': list(row['top_skills']),
                    'sources': [_source_display(s, None, country) for s in row['sources']],
                }
                for row in items
            ],
        }

    if name == 'market_overview':
        prof = _resolve_profession(args.get('profession'))
        place = _resolve_place(args.get('place'))
        level = _resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
        data = history.get(prof, 30, place, level)
        snap = data.get('snapshot') or {}
        series = list(data.get('series') or [])
        recent_real = [pt for pt in series[-7:] if not pt.get('reconstructed')]
        new_7d = sum(int(pt.get('new') or 0) for pt in recent_real) if recent_real else 0
        updated = data.get('updated')
        return {
            'country': country,
            'profession': prof,
            'place': place,
            'level': level,
            'updated': updated.isoformat() if isinstance(updated, date) else updated,
            'open': int(snap.get('open') or 0),
            'in_country': int(snap.get('country') or 0),
            'remote': int(snap.get('remote') or 0),
            'new_7d': new_7d,
            'sources': _translate_sources(dict(snap.get('sources') or {}), country),
            'top_professions': [
                {'profession': p['profession'], 'open': int(p['open']), 'change': int(p.get('change') or 0)}
                for p in (data.get('professions') or [])[:10]
            ],
            'top_skills': [
                {'skill': s['skill'], 'open': int(s['open']), 'share_pct': round(float(s['share']) * 100, 1)}
                for s in (data.get('skills') or [])[:10]
            ],
        }

    if name == 'search_vacancies':
        profs = _resolve_professions(args.get('profession'))
        place = _resolve_place(args.get('place'))
        level = _resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
        work_format = _resolve_choice(args.get('work_format'), WORK_FORMATS, 'work_format')
        elig = _resolve_choice(args.get('eligibility'), eligibility_values(country), 'eligibility')
        source = _resolve_choice(args.get('source'), VACANCY_SOURCES, 'source')
        city = normalize_city(args.get('city'), country) or (str(args['city']).strip().lower() if args.get('city') else None)
        pub_after = _parse_since(args.get('since'), now_fn())
        min_sal = _parse_min_salary(args.get('min_salary'), country)
        has_sal = bool(args.get('salary_only')) or (min_sal is not None)
        limit = max(1, min(50, int(args.get('limit') or 20)))
        q = str(args['query']).strip()[:100] if args.get('query') else None
        company = str(args['company']).strip()[:100] if args.get('company') else None
        exclude = str(args['exclude']).strip()[:200] if args.get('exclude') else None

        targets: list[str | None] = list(profs) if profs else [None]
        all_items: list[dict] = []
        total = 0
        agg_sources: Counter[str] = Counter()
        agg_with_sal = 0
        updated: str | None = None
        for target_prof in targets:
            res = postings.get(
                target_prof, place, level, 0, limit,
                q=q, has_salary=has_sal, source=source, city=city,
                work_format=work_format, published_after=pub_after,
                eligibility_filter=elig, exclude=exclude, min_salary=min_sal,
                company=company,
            )
            total += int(res.get('total') or 0)
            updated = updated or res.get('updated')
            agg_with_sal += int(res.get('with_salary') or 0)
            for src_k, cnt in (res.get('sources') or {}).items():
                agg_sources[src_k] += int(cnt)
            all_items.extend(res.get('items') or [])
        all_items.sort(key=lambda r: str(r.get('published_at') or ''), reverse=True)
        page = [_compact_vacancy(it, country) for it in all_items[:limit]]
        page_sources = Counter(it['source'] for it in page)
        return {
            'country': country,
            'updated': updated,
            'total': total,
            'shown': len(page),
            'aggregates': {
                'sources': _translate_sources(dict(agg_sources), country),
                'with_salary': agg_with_sal,
            },
            'page_aggregates': {
                'sources': dict(page_sources),
                'with_salary': sum(1 for it in page if 'salary' in it),
            },
            'items': page,
        }

    if name == 'top_skills':
        prof = _resolve_profession(args.get('profession'))
        place = _resolve_place(args.get('place'))
        level = _resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
        limit = max(1, min(30, int(args.get('limit') or 15)))
        data = history.get(prof, 30, place, level)
        updated = data.get('updated')
        return {
            'country': country,
            'profession': prof,
            'place': place,
            'level': level,
            'updated': updated.isoformat() if isinstance(updated, date) else updated,
            'open': int((data.get('snapshot') or {}).get('open') or 0),
            'skills': [
                {'skill': s['skill'], 'open': int(s['open']), 'share_pct': round(float(s['share']) * 100, 1)}
                for s in (data.get('skills') or [])[:limit]
            ],
        }

    if name == 'salary_stats':
        prof = _resolve_profession(args.get('profession'))
        if not prof:
            raise ValueError('`profession` is required.')
        place = _resolve_place(args.get('place'))
        level = _resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
        rows = postings.open_postings(prof)
        if place or level:
            rows = segment(rows, country, prof, place, level)
        summary = salary_summary(rows)
        return {
            'country': country,
            'profession': prof,
            'place': place,
            'level': level,
            'updated': postings.updated(prof),
            'min_sample_per_currency': MIN_SAMPLE,
            **summary,
        }

    if name == 'compare_professions':
        profs = _resolve_professions(args.get('professions'))
        if len(profs) < 2 or len(profs) > 6:
            raise ValueError('Pass between 2 and 6 professions to compare.')
        place = _resolve_place(args.get('place'))
        level = _resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
        updated: str | None = None
        compared = []
        for prof in profs:
            h = history.get(prof, 30, place, level)
            snap = h.get('snapshot') or {}
            u = h.get('updated')
            if u and not updated:
                updated = u.isoformat() if isinstance(u, date) else str(u)
            recent_real = [pt for pt in (h.get('series') or [])[-7:] if not pt.get('reconstructed')]
            rows = postings.open_postings(prof)
            if place or level:
                rows = segment(rows, country, prof, place, level)
            sal = salary_summary(rows)
            jun_cnt = sum(1 for r in rows if is_junior(r))
            compared.append({
                'profession': prof,
                'open': int(snap.get('open') or 0),
                'in_country': int(snap.get('country') or 0),
                'remote': int(snap.get('remote') or 0),
                'new_7d': sum(int(pt.get('new') or 0) for pt in recent_real) if recent_real else 0,
                'junior_open': None if (place or level) else jun_cnt,
                'junior_share_pct': (
                    None if (place or level or len(rows) < MIN_SAMPLE)
                    else round((jun_cnt / len(rows)) * 100, 1)
                ),
                'with_salary': int(sal['with_salary']),
                'salaries': sal['groups'],
                'sources': _translate_sources(dict(snap.get('sources') or {}), country),
                'top_skills': [s['skill'] for s in (h.get('skills') or [])[:5]],
            })
        return {
            'country': country,
            'place': place,
            'level': level,
            'updated': updated,
            'min_sample_per_currency': MIN_SAMPLE,
            'professions': compared,
        }

    if name == 'match_skills_to_vacancies':
        skills = _parse_skills_arg(args.get('skills'))
        if not skills:
            raise ValueError('`skills` must contain at least one skill (e.g. ["python", "sql"]).')
        profs = _resolve_professions(args.get('profession'))
        place = _resolve_place(args.get('place'))
        level = _resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
        work_format = _resolve_choice(args.get('work_format'), WORK_FORMATS, 'work_format')
        elig = _resolve_choice(args.get('eligibility'), eligibility_values(country), 'eligibility')
        city = normalize_city(args.get('city'), country) or (str(args['city']).strip().lower() if args.get('city') else None)
        pub_after = _parse_since(args.get('since'), now_fn())
        min_sal = _parse_min_salary(args.get('min_salary'), country)
        has_sal = min_sal is not None
        company = str(args['company']).strip()[:100] if args.get('company') else None
        exclude = str(args['exclude']).strip()[:200] if args.get('exclude') else None
        raw_mm = args.get('missing_max', 1)
        missing_max = None if raw_mm is None else max(0, min(3, int(raw_mm)))
        limit = max(1, min(25, int(args.get('limit') or 20)))

        targets: list[str | None] = list(profs) if profs else [None]
        counts = {'all': 0, 'missing_0': 0, 'missing_1': 0, 'missing_2_3': 0}
        matched_total = 0
        agg_sources: Counter[str] = Counter()
        agg_with_sal = 0
        top_missing_acc: dict[str, list[int]] = {}
        raw_items: list[dict] = []
        updated = None

        for target_prof in targets:
            res = postings.match(
                skills, target_prof, place, level, 0, limit,
                has_salary=has_sal, city=city, work_format=work_format,
                published_after=pub_after, eligibility_filter=elig,
                exclude=exclude, min_salary=min_sal, sort='fit',
                missing_max=missing_max, company=company,
            )
            c = res.get('counts') or {}
            counts['all'] += int(c.get('all') or 0)
            counts['missing_0'] += int(c.get('exact') or 0)
            counts['missing_1'] += int(c.get('one') or 0)
            counts['missing_2_3'] += int(c.get('almost') or 0)
            matched_total += int(res.get('total') or 0)
            agg_with_sal += int(res.get('with_salary') or 0)
            for src_k, cnt in (res.get('sources') or {}).items():
                agg_sources[src_k] += int(cnt)
            updated = updated or res.get('updated')
            for tm in res.get('top_missing') or []:
                sk = str(tm['skill'])
                entry = top_missing_acc.setdefault(sk, [0, 0])
                entry[0] += int(tm.get('count') or 0)
                entry[1] += int(tm.get('only_missing') or 0)
            raw_items.extend(res.get('items') or [])

        raw_items.sort(key=lambda it: (len(it.get('missing_skills') or []), -len(it.get('matched_skills') or [])))
        page = [_compact_vacancy(it, country) for it in raw_items[:limit]]
        top_missing = [
            {'skill': sk, 'count': vals[0], 'only_missing': vals[1]}
            for sk, vals in sorted(top_missing_acc.items(), key=lambda kv: (-kv[1][0], kv[0]))[:10]
        ]
        return {
            'country': country,
            'updated': updated,
            'total_open': counts['all'],
            'counts': counts,
            'ready_count': counts['missing_0'] + counts['missing_1'],
            'matched_count': matched_total,
            'missing_max': missing_max,
            'shown': len(page),
            'aggregates': {
                'sources': _translate_sources(dict(agg_sources), country),
                'with_salary': agg_with_sal,
                'top_missing_skills': top_missing,
            },
            'page_aggregates': {
                'sources': dict(Counter(it['source'] for it in page)),
                'with_salary': sum(1 for it in page if 'salary' in it),
            },
            'items': page,
        }

    if name == 'role_brief':
        prof = _resolve_profession(args.get('profession'))
        if not prof:
            raise ValueError('`profession` is required.')
        place = _resolve_place(args.get('place'))
        level = _resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
        h = history.get(prof, 30, place, level)
        snap = h.get('snapshot') or {}
        recent_real = [pt for pt in (h.get('series') or [])[-7:] if not pt.get('reconstructed')]
        rows = postings.open_postings(prof)
        if place or level:
            rows = segment(rows, country, prof, place, level)
        sal = salary_summary(rows)
        vac = postings.get(prof, place, level, 0, 1)
        out: dict[str, Any] = {
            'country': country,
            'profession': prof,
            'place': place,
            'level': level,
            'updated': vac.get('updated') or (h['updated'].isoformat() if isinstance(h.get('updated'), date) else h.get('updated')),
            'open': int(snap.get('open') or 0),
            'in_country': int(snap.get('country') or 0),
            'remote': int(snap.get('remote') or 0),
            'new_7d': sum(int(pt.get('new') or 0) for pt in recent_real) if recent_real else 0,
            'min_sample_per_currency': MIN_SAMPLE,
            'with_salary': int(sal['with_salary']),
            'salaries': sal['groups'],
            'sources': _translate_sources(dict(snap.get('sources') or {}), country),
            'top_skills': [
                {'skill': s['skill'], 'open': int(s['open']), 'share_pct': round(float(s['share']) * 100, 1)}
                for s in (h.get('skills') or [])[:10]
            ],
            'top_cities': list(vac.get('cities') or [])[:10],
            'top_cities_note': 'Employer city; may include remote jobs based abroad that accept this country.',
        }
        if not place and not level:
            jun_cnt = sum(1 for r in rows if is_junior(r))
            out['junior_open'] = jun_cnt
            out['junior_share_pct'] = round((jun_cnt / len(rows)) * 100, 1) if len(rows) >= MIN_SAMPLE else None
        return out

    if name == 'get_cities_breakdown':
        prof = _resolve_profession(args.get('profession'))
        level = _resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
        source = _resolve_choice(args.get('source'), VACANCY_SOURCES, 'source')
        top = max(1, min(30, int(args.get('top') or 15)))
        rows = postings.open_postings(prof)
        if level:
            rows = segment(rows, country, prof, None, level)
        if source:
            rows = [r for r in rows if (r.get('source') or '').lower() == source]
        total_open = len(rows)
        by_loc: dict[str, list[dict]] = {}
        for r in rows:
            slug = r.get('location_city') or ('remote' if r.get('is_remote') else 'unspecified')
            by_loc.setdefault(str(slug), []).append(r)
        locations = []
        for slug, loc_rows in sorted(by_loc.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:top]:
            fmts = Counter(effective_work_format(r) or 'unspecified' for r in loc_rows)
            sk = Counter(s for r in loc_rows for s in set(r.get('skills') or ()))
            sal = salary_summary(loc_rows)
            hourly = sum(1 for r in loc_rows if str(r.get('salary_period') or '').lower() in {'hour', 'hourly'})
            locations.append({
                'slug': slug,
                'open': len(loc_rows),
                'share_pct': round((len(loc_rows) / total_open) * 100, 1) if total_open else 0.0,
                'formats': {k: fmts.get(k, 0) for k in WORK_FORMATS},
                'with_salary': int(sal['with_salary']),
                'hourly': hourly,
                'salaries': sal['groups'],
                'top_skills': [s for s, _ in sk.most_common(5)],
            })
        return {
            'country': country,
            'profession': prof,
            'level': level,
            'source': source,
            'updated': postings.updated(prof),
            'total_open': total_open,
            'min_sample_per_currency': MIN_SAMPLE,
            'top_cities_note': 'Employer city; may include remote jobs based abroad that accept this country.',
            'locations': locations,
        }

    if name == 'compare_cities':
        raw_cities = args.get('cities')
        raw_list = [raw_cities] if isinstance(raw_cities, str) else list(raw_cities or [])
        explicit_country = _resolve_country(args['country']) if args.get('country') else None
        city_targets: list[tuple[str, str]] = []
        for chunk in raw_list:
            for token in str(chunk).replace(';', ',').split(','):
                cleaned = token.strip()
                if not cleaned:
                    continue
                city_part = cleaned
                target_country: str | None = None
                if ':' in cleaned:
                    head_part, suffix = cleaned.rsplit(':', 1)
                    if suffix.strip().upper() in MARKET_CODES:
                        city_part = head_part.strip()
                        target_country = suffix.strip().upper()
                if not city_part:
                    continue
                if target_country is not None:
                    slug = normalize_city(city_part, target_country) or city_part.lower()
                elif explicit_country is not None:
                    target_country = explicit_country
                    slug = normalize_city(city_part, target_country) or city_part.lower()
                else:
                    kz_slug = normalize_city(city_part, 'KZ')
                    ru_slug = normalize_city(city_part, 'RU')
                    if kz_slug:
                        slug, target_country = kz_slug, 'KZ'
                    elif ru_slug:
                        slug, target_country = ru_slug, 'RU'
                    else:
                        slug, target_country = city_part.lower(), 'KZ'
                pair = (slug, target_country)
                if pair not in city_targets:
                    city_targets.append(pair)
        if len(city_targets) < 2 or len(city_targets) > 6:
            raise ValueError('Pass between 2 and 6 distinct cities to compare (e.g. ["almaty", "astana"] or ["almaty", "moscow"]).')
        prof = _resolve_profession(args.get('profession'))
        level = _resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
        source = _resolve_choice(args.get('source'), VACANCY_SOURCES, 'source')

        distinct_countries = list(dict.fromkeys(c for _, c in city_targets))
        country_totals: dict[str, int] = {}
        by_city: dict[tuple[str, str], list[dict]] = {pair: [] for pair in city_targets}
        updated: str | None = None
        for c_code in distinct_countries:
            c_postings = get_postings(c_code)
            c_rows = c_postings.open_postings(prof)
            if level:
                c_rows = segment(c_rows, c_code, prof, None, level)
            if source:
                c_rows = [r for r in c_rows if (r.get('source') or '').lower() == source]
            country_totals[c_code] = len(c_rows)
            c_upd = c_postings.updated(prof)
            if c_upd and (updated is None or str(c_upd) > str(updated)):
                updated = str(c_upd)
            for r in c_rows:
                c_slug = str(r.get('location_city') or '').strip().lower()
                if (c_slug, c_code) in by_city:
                    by_city[(c_slug, c_code)].append(r)

        compared_cities = []
        for slug, c_code in city_targets:
            c_rows = by_city[(slug, c_code)]
            c_total = country_totals[c_code]
            fmts = Counter(effective_work_format(r) or 'unspecified' for r in c_rows)
            sk = Counter(s for r in c_rows for s in set(r.get('skills') or ()))
            profs_c = Counter(str(r['profession']) for r in c_rows if r.get('profession'))
            srcs = Counter(str(r.get('source') or 'unknown') for r in c_rows)
            sal = salary_summary(c_rows)
            hourly = sum(1 for r in c_rows if str(r.get('salary_period') or '').lower() in {'hour', 'hourly'})
            compared_cities.append({
                'city': slug,
                'country': c_code,
                'open': len(c_rows),
                'share_pct': round((len(c_rows) / c_total) * 100, 1) if c_total else 0.0,
                'formats': {k: fmts.get(k, 0) for k in WORK_FORMATS},
                'with_salary': int(sal['with_salary']),
                'hourly': hourly,
                'salaries': sal['groups'],
                'sources': _translate_sources(dict(srcs), c_code),
                'top_skills': [s for s, _ in sk.most_common(5)],
                'top_professions': [p for p, _ in profs_c.most_common(3)],
            })
        return {
            'country': distinct_countries[0] if len(distinct_countries) == 1 else '+'.join(distinct_countries),
            'profession': prof,
            'level': level,
            'source': source,
            'updated': updated,
            'total_open': sum(country_totals[c] for c in distinct_countries),
            'min_sample_per_currency': MIN_SAMPLE,
            'top_cities_note': 'Employer city; may include remote jobs based abroad that accept this country.',
            'cities': compared_cities,
        }

    if name == 'profession_trend':
        prof = _resolve_profession(args.get('profession'))
        if not prof:
            raise ValueError('`profession` is required.')
        days = max(7, min(90, int(args.get('days') or 30)))
        place = _resolve_place(args.get('place'))
        level = _resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
        if days > 30 and not place and not level:
            sh = history.skills_history(prof, days=days, limit=1)
            h = history.get(prof, 30)
            new_by_day = {pt['day'].isoformat(): int(pt.get('new') or 0) for pt in (h.get('series') or [])}
            dates = [d.isoformat() if isinstance(d, date) else str(d) for d in (sh.get('dates') or [])]
            totals = [int(v) for v in (sh.get('totals') or [])]
            reconstructed = [bool(r) for r in (sh.get('reconstructed') or [False] * len(dates))]
            raw_cf = sh.get('compared_from') or h.get('compared_from')
            updated = sh.get('updated') or h.get('updated')
            counted_since = sh.get('counted_since') or h.get('counted_since')
            hist_series = list(h.get('series') or [])
            series = [{'day': d, 'open': t, 'new': new_by_day.get(d), 'reconstructed': r}
                      for d, t, r in zip(dates, totals, reconstructed)]
        else:
            h = history.get(prof, min(days, 30), place, level)
            hist_series = list(h.get('series') or [])
            dates = [pt['day'].isoformat() if isinstance(pt['day'], date) else str(pt['day']) for pt in hist_series]
            totals = [int(pt.get('open') or 0) for pt in hist_series]
            reconstructed = [bool(pt.get('reconstructed')) for pt in hist_series]
            raw_cf = h.get('compared_from')
            updated = h.get('updated')
            counted_since = h.get('counted_since')
            series = [{'day': d, 'open': t, 'new': int(pt.get('new') or 0), 'reconstructed': r}
                      for d, t, r, pt in zip(dates, totals, reconstructed, hist_series)]
        cf_iso = _effective_compared_from(dates, raw_cf.isoformat() if isinstance(raw_cf, date) else (str(raw_cf) if raw_cf else None))
        days_counted, comparable_days = _count_comparable(dates, reconstructed, cf_iso)
        open_now = totals[-1] if totals else 0
        open_base = totals[dates.index(cf_iso)] if (cf_iso and cf_iso in dates) else None
        insufficient = comparable_days < days or open_now < MIN_SAMPLE or open_base is None or open_base < MIN_SAMPLE
        change_abs = None if insufficient else (open_now - open_base)  # type: ignore[operator]
        change_pct = None if insufficient else round(((open_now - open_base) / open_base) * 100, 1)  # type: ignore[operator]
        recent_real = [pt for pt in hist_series[-7:] if not pt.get('reconstructed')]
        return {
            'country': country,
            'profession': prof,
            'place': place,
            'level': level,
            'days': days,
            'updated': updated.isoformat() if isinstance(updated, date) else updated,
            'counted_since': counted_since.isoformat() if isinstance(counted_since, date) else counted_since,
            'compared_from': cf_iso,
            'days_counted': days_counted,
            'comparable_days': comparable_days,
            'insufficient_history': insufficient,
            'min_sample': MIN_SAMPLE,
            'open_now': open_now,
            'open_base': open_base,
            'change_abs': change_abs,
            'change_pct': change_pct,
            'new_7d': sum(int(pt.get('new') or 0) for pt in recent_real) if recent_real else None,
            'series': series,
        }

    if name == 'skill_trend':
        skills = _parse_skills_arg(args.get('skills'))
        if not skills:
            raise ValueError('Provide at least one skill (e.g. ["python", "sql"]).')
        prof = _resolve_profession(args.get('profession'))
        days = max(7, min(90, int(args.get('days') or 30)))
        normalized_filter: list[str] = []
        for raw_skill in skills[:20]:
            canon_set = canonical_skills([raw_skill])
            candidates = sorted(canon_set) if canon_set else [raw_skill.lower()]
            for c in candidates:
                if c not in normalized_filter:
                    normalized_filter.append(c)
        sh = history.skills_history(
            prof, days=days, skills_filter=tuple(normalized_filter[:20]), limit=min(20, len(normalized_filter)),
        )
        dates = [d.isoformat() if isinstance(d, date) else str(d) for d in (sh.get('dates') or [])]
        totals = [int(v) for v in (sh.get('totals') or [])]
        reconstructed = [bool(r) for r in (sh.get('reconstructed') or [False] * len(dates))]
        raw_cf = sh.get('compared_from')
        cf_iso = _effective_compared_from(dates, raw_cf.isoformat() if isinstance(raw_cf, date) else (str(raw_cf) if raw_cf else None))
        days_counted, comparable_days = _count_comparable(dates, reconstructed, cf_iso)
        open_now = totals[-1] if totals else 0
        insufficient = comparable_days < days or open_now < MIN_SAMPLE
        returned = list(sh.get('skills') or [])
        returned_low = {str(r['skill']).lower() for r in returned}
        items = []
        for row in returned:
            sk_open = int(row.get('open') or 0)
            items.append({
                'skill': str(row['skill']),
                'open_now': sk_open,
                'share_pct': round(float(row.get('share') or 0.0) * 100, 1),
                'change_pp': None if insufficient else round(float(row.get('change') or 0.0) * 100, 1),
                'small_sample': sk_open < MIN_SAMPLE,
                'series': [
                    {'day': d, 'open': int(c), 'share_pct': round(float(s_v) * 100, 1)}
                    for d, c, s_v, rec in zip(dates, row.get('series') or (), row.get('shares') or (), reconstructed)
                    if not rec
                ],
            })
        updated = sh.get('updated')
        counted_since = sh.get('counted_since')
        return {
            'country': country,
            'profession': prof,
            'days': days,
            'updated': updated.isoformat() if isinstance(updated, date) else updated,
            'counted_since': counted_since.isoformat() if isinstance(counted_since, date) else counted_since,
            'compared_from': cf_iso,
            'days_counted': days_counted,
            'comparable_days': comparable_days,
            'open_now': open_now,
            'insufficient_history': insufficient,
            'min_sample': MIN_SAMPLE,
            'skills': items,
            'not_found': [
                s for s in skills
                if not ((canonical_skills([s]) or {s.lower()}) & returned_low)
            ],
        }

    if name == 'rising_skills':
        prof = _resolve_profession(args.get('profession'))
        days = max(7, min(90, int(args.get('days') or 30)))
        limit = max(1, min(15, int(args.get('limit') or 5)))
        sh = history.skills_history(prof, days=days, limit=20)
        dates = [d.isoformat() if isinstance(d, date) else str(d) for d in (sh.get('dates') or [])]
        totals = [int(v) for v in (sh.get('totals') or [])]
        reconstructed = [bool(r) for r in (sh.get('reconstructed') or [False] * len(dates))]
        raw_cf = sh.get('compared_from')
        cf_iso = _effective_compared_from(dates, raw_cf.isoformat() if isinstance(raw_cf, date) else (str(raw_cf) if raw_cf else None))
        days_counted, comparable_days = _count_comparable(dates, reconstructed, cf_iso)
        open_now = totals[-1] if totals else 0
        insufficient = comparable_days < days or open_now < MIN_SAMPLE
        rising: list[dict] = []
        falling: list[dict] = []
        if not insufficient:
            raw_skills = list(sh.get('skills') or [])
            rising = [
                {'skill': str(r['skill']), 'open': int(r['open']), 'share_pct': round(float(r['share']) * 100, 1),
                 'change_pp': round(float(r['change']) * 100, 1)}
                for r in sorted(
                    (r for r in raw_skills if float(r.get('change') or 0.0) >= RISING_MIN_PP and int(r.get('open') or 0) >= MIN_SAMPLE),
                    key=lambda r: (-float(r['change']), -float(r['share']), str(r['skill'])),
                )[:limit]
            ]
            falling = [
                {'skill': str(r['skill']), 'open': int(r['open']), 'share_pct': round(float(r['share']) * 100, 1),
                 'change_pp': round(float(r['change']) * 100, 1)}
                for r in sorted(
                    (r for r in raw_skills if float(r.get('change') or 0.0) <= -RISING_MIN_PP and int(r.get('open') or 0) >= MIN_SAMPLE),
                    key=lambda r: (float(r['change']), -float(r['share']), str(r['skill'])),
                )[:limit]
            ]
        updated = sh.get('updated')
        counted_since = sh.get('counted_since')
        return {
            'country': country,
            'profession': prof,
            'days': days,
            'updated': updated.isoformat() if isinstance(updated, date) else updated,
            'counted_since': counted_since.isoformat() if isinstance(counted_since, date) else counted_since,
            'compared_from': cf_iso,
            'days_counted': days_counted,
            'comparable_days': comparable_days,
            'open_now': open_now,
            'insufficient_history': insufficient,
            'min_sample': MIN_SAMPLE,
            'threshold_pp': round(RISING_MIN_PP * 100, 1),
            'rising': rising,
            'falling': falling,
        }

    if name in {'salary_trend', 'market_breakdown_trend', 'hiring_velocity', 'top_companies_weekly'}:
        if get_analytics is None:
            raise RuntimeError('Analytics service is not configured.')
        analytics = get_analytics(country)
        if name == 'salary_trend':
            prof = _resolve_profession(args.get('profession'))
            level = _resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
            raw_cur = args.get('currency')
            cur: str | None = None
            if raw_cur is not None and str(raw_cur).strip():
                cur = str(raw_cur).strip().upper()
                if len(cur) != 3 or not cur.isalpha():
                    raise ValueError(f'Invalid currency "{raw_cur}". Pass a 3-letter ISO code like KZT, RUB, USD, EUR.')
            days = max(7, min(365, int(args.get('days') or 30)))
            return analytics.salaries_history(profession=prof, level=level, currency=cur, days=days)
        if name == 'market_breakdown_trend':
            dim = _resolve_choice(args.get('dimension'), BREAKDOWN_DIMENSIONS, 'dimension')
            if not dim:
                raise ValueError(f'`dimension` is required. Allowed: {", ".join(BREAKDOWN_DIMENSIONS)}.')
            prof = _resolve_profession(args.get('profession'))
            days = max(7, min(365, int(args.get('days') or 30)))
            return analytics.breakdown_history(dimension=dim, profession=prof, days=days)
        if name == 'hiring_velocity':
            prof = _resolve_profession(args.get('profession'))
            days = max(7, min(365, int(args.get('days') or 30)))
            return analytics.metrics_history(profession=prof, days=days)
        weeks = max(1, min(52, int(args.get('weeks') or 8)))
        limit = max(1, min(50, int(args.get('limit') or 15)))
        return analytics.companies_weekly(weeks=weeks, limit=limit)

    # what_if_skills
    base_skills = _parse_skills_arg(args.get('skills'))
    add_skills = _parse_skills_arg(args.get('add_skills'))
    if not base_skills or not add_skills:
        raise ValueError('Both `skills` and `add_skills` are required.')
    base_low = {s.lower() for s in base_skills}
    already_have = [s for s in add_skills if s.lower() in base_low]
    effective_add = [s for s in add_skills if s.lower() not in base_low]
    combined = [*base_skills, *effective_add]
    profs = _resolve_professions(args.get('profession'))
    place = _resolve_place(args.get('place'))
    level = _resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
    work_format = _resolve_choice(args.get('work_format'), WORK_FORMATS, 'work_format')
    elig = _resolve_choice(args.get('eligibility'), eligibility_values(country), 'eligibility')
    city = normalize_city(args.get('city'), country) or (str(args['city']).strip().lower() if args.get('city') else None)
    missing_max = max(0, min(3, int(args.get('missing_max', 1))))
    limit = max(1, min(20, int(args.get('limit') or 10)))

    targets: list[str | None] = list(profs) if profs else [None]
    before = {'all': 0, 'exact': 0, 'missing_1': 0, 'missing_2_3': 0, 'ready': 0, 'matched': 0}
    after = {'all': 0, 'exact': 0, 'missing_1': 0, 'missing_2_3': 0, 'ready': 0, 'matched': 0}
    before_urls: set[str] = set()
    after_items: list[dict] = []
    updated = None

    for target_prof in targets:
        b = postings.match(
            base_skills, target_prof, place, level, 0, 50,
            city=city, work_format=work_format, eligibility_filter=elig,
            sort='fit', missing_max=missing_max,
        )
        a = postings.match(
            combined, target_prof, place, level, 0, 50,
            city=city, work_format=work_format, eligibility_filter=elig,
            sort='fit', missing_max=missing_max,
        )
        updated = updated or a.get('updated')
        for acc, res in ((before, b), (after, a)):
            c = res.get('counts') or {}
            acc['all'] += int(c.get('all') or 0)
            acc['exact'] += int(c.get('exact') or 0)
            acc['missing_1'] += int(c.get('one') or 0)
            acc['missing_2_3'] += int(c.get('almost') or 0)
            acc['ready'] += int(c.get('exact') or 0) + int(c.get('one') or 0)
            acc['matched'] += int(res.get('total') or 0)
        for it in b.get('items') or []:
            if it.get('url'):
                before_urls.add(str(it['url']))
        after_items.extend(a.get('items') or [])

    unlocked = [_compact_vacancy(it, country) for it in after_items if str(it.get('url') or '') not in before_urls][:limit]
    return {
        'country': country,
        'updated': updated,
        'professions': profs,
        'base_skills': base_skills,
        'added_skills': effective_add,
        'already_have': already_have,
        'missing_max': missing_max,
        'before': before,
        'after': after,
        'delta': {
            'exact': after['exact'] - before['exact'],
            'ready': after['ready'] - before['ready'],
            'matched': after['matched'] - before['matched'],
        },
        'unlocked_count_shown': len(unlocked),
        'unlocked_vacancies': unlocked,
    }


def _rpc_result(req_id: Any, result: Any) -> dict[str, Any]:
    return {'jsonrpc': '2.0', 'id': req_id, 'result': result}


def _rpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {'jsonrpc': '2.0', 'id': req_id, 'error': {'code': code, 'message': message}}


def handle_jsonrpc_message(
    msg: Any,
    *,
    get_history: Callable[[str], MarketHistory],
    get_postings: Callable[[str], MarketVacancies],
    get_juniors: Callable[[str, str | None], dict],
    get_analytics: Callable[[str], MarketAnalytics] | None = None,
    on_tool_call: Callable[[str], None] | None = None,
    now_fn: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 request/notification. Returns None for notifications (HTTP 202)."""
    if not isinstance(msg, dict) or msg.get('jsonrpc') != '2.0' or not isinstance(msg.get('method'), str):
        return _rpc_error(msg.get('id') if isinstance(msg, dict) else None, -32600, 'Invalid JSON-RPC 2.0 request.')

    method = msg['method']
    raw_params = msg.get('params')
    params: dict[str, Any] = raw_params if isinstance(raw_params, dict) else {}
    has_id = 'id' in msg
    req_id = msg.get('id')

    # JSON-RPC notifications carry no `id` and expect no response body (HTTP 202).
    if not has_id or method.startswith('notifications/'):
        return None

    if method == 'initialize':
        client_ver = str(params.get('protocolVersion') or DEFAULT_PROTOCOL)
        chosen_ver = client_ver if client_ver in SUPPORTED_PROTOCOLS else DEFAULT_PROTOCOL
        return _rpc_result(req_id, {
            'protocolVersion': chosen_ver,
            'capabilities': {'tools': {'listChanged': False}},
            'serverInfo': SERVER_INFO,
            'instructions': SERVER_INSTRUCTIONS,
        })

    if method == 'ping':
        return _rpc_result(req_id, {})

    if method == 'tools/list':
        return _rpc_result(req_id, {'tools': MCP_TOOLS})

    if method == 'tools/call':
        tool_name = params.get('name')
        tool_args = params.get('arguments')
        if not isinstance(tool_name, str) or not tool_name:
            return _rpc_error(req_id, -32602, 'Missing tool `name`.')
        if tool_args is None:
            tool_args = {}
        if not isinstance(tool_args, dict):
            return _rpc_error(req_id, -32602, '`arguments` must be an object.')
        if tool_name not in TOOL_NAMES:
            return _rpc_error(req_id, -32602, f'Unknown tool "{tool_name}".')
        if on_tool_call is not None:
            on_tool_call(tool_name)
        try:
            payload = execute_tool(
                tool_name,
                tool_args,
                get_history=get_history,
                get_postings=get_postings,
                get_juniors=get_juniors,
                get_analytics=get_analytics,
                now_fn=now_fn,
            )
            return _rpc_result(req_id, {
                'content': [{'type': 'text', 'text': json.dumps(payload, ensure_ascii=False)}],
                'structuredContent': payload,
                'isError': False,
            })
        except ValueError as err:
            err_payload = {'error': str(err)}
            return _rpc_result(req_id, {
                'content': [{'type': 'text', 'text': json.dumps(err_payload, ensure_ascii=False)}],
                'structuredContent': err_payload,
                'isError': True,
            })

    return _rpc_error(req_id, -32601, f'Method not found: {method}')
