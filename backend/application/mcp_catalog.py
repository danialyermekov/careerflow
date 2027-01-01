"""The MCP server's public description: instructions for the model and the read-only tools, the same set as in
careerflow-cli/mcp_readonly.py. What the tools do is in application/mcp_tools.py."""
from __future__ import annotations

from typing import Any

from application.market_analytics import RUSSIA_SINCE
from application.profession_names import PROFESSIONS
from domain.languages import LANGUAGES
from domain.postings import MARKETS as MARKET_CODES, VACANCY_LEVELS, WORK_FORMATS
from ingestion.analytics import BREAKDOWN_DIMENSIONS
from ingestion.classify import RULES_SINCE

VACANCY_SOURCES: tuple[str, ...] = ('hh', 'freehire', 'himalayas', 'remoteok')
PLACE_VALUES: tuple[str, ...] = ('country', 'remote')
ALL_ELIGIBILITY: tuple[str, ...] = ('kz', 'worldwide', 'kz_listed', 'ru', 'ru_listed')

SERVER_INSTRUCTIONS = (
    'Daily-updated IT job-market data for Kazakhstan (KZ, default) and Russia (RU) from careerflow.live. '
    'Pass country="RU" for Russian cities or RUB. '
    'Tracked professions (accepts canonical names or aliases; call list_roles for live counts): '
    'Data Analyst (da), Data Scientist (ds), Data Engineer (de), Business Analyst (ba), System Analyst (sa), '
    'Machine Learning Engineer (ml), AI Engineer (ai), QA Engineer (qa), Product Manager (pm), Project Manager (proj), '
    'UI/UX Designer (ux), Mobile Developer (mobile), Frontend Developer (fe), Full-stack Developer (fs), '
    'Backend Developer (be), 1C Developer (1c), Cloud Engineer (devops/cloud), '
    'Security Engineer (sec), System Administrator (sysadmin), IT Support Specialist (support), '
    'Solutions Architect (architect), Software Engineer (se), Embedded Engineer (embedded), Java Developer (java), Python Developer (python), '
    'Go Developer (go), C# Developer (c#/.net), PHP Developer (php), C++ Developer (c++). '
    'The last six are developers of one language, already counted inside Backend Developer, Software Engineer and Embedded Engineer. '
    'Skills are normalized server-side (case-insensitive + common synonyms like PyTorch/k8s/Postgres/Power BI); '
    'for a CV or bio, call extract_skills first, then match_skills_to_vacancies -> what_if_skills. '
    'min_salary defaults to KZT for KZ and RUB for RU when no currency symbol/code is provided. '
    f'Comparable trend history starts {RULES_SINCE} (when the counting rules last changed); trend tools return insufficient_history=true '
    'until comparable days cover the period, with at most a tenth of them missing (never extrapolate; use smaller days or report current open). '
    'Raw vacancy descriptions are never returned (hh.kz/hh.ru terms); use get_vacancy(id) for full extracted skills and url.'
)

_READONLY_ANNOTATIONS = {
    'readOnlyHint': True,
    'destructiveHint': False,
    'idempotentHint': True,
    'openWorldHint': False,
}


def _prop_enum(values: tuple[str, ...], desc: str) -> dict[str, Any]:
    return {'type': 'string', 'enum': list(values), 'description': desc}


def _tool_def(name: str, description: str, properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        'name': name,
        'description': description,
        'inputSchema': {
            'type': 'object',
            'properties': properties,
            'additionalProperties': False,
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
_PROFESSION_PROP = _prop_enum(PROFESSIONS + LANGUAGES, 'Tracked IT profession, or developers of one language (also accepts short aliases like da, ds, ml, be, java, c++).')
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
        'List all 20 tracked IT professions, and developers by programming language, with canonical names, short aliases, and current open vacancy counts.',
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
        'Monthly salary p25/median/p75/n by currency (excludes hourly; min_sample=5), in total and by level. Pass role + optional filters.',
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
        'skill_brief',
        'One skill on the market: open vacancies asking for it, 7d new, junior, salaries (with n) in total and by level, professions that ask for it, skills asked for along with it, and up to three free courses.',
        {
            'skill': {'type': 'string', 'description': 'One skill, by name or synonym (e.g. python, k8s, Power BI).'},
            'country': _COUNTRY_PROP,
            'lang': _prop_enum(('en', 'ru', 'kk'), 'Language of the courses: the one the user writes in (default en). Another is given when it has none.'),
        },
        required=['skill'],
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
        f'Daily open-vacancy trend, % change & 7d new for one role (days=7..90). Comparable history starts {RULES_SINCE}; returns delta only when comparable days cover the period, else insufficient_history=true (do not extrapolate).',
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
        f'Daily demand share & pp change for skills (days=7..90, optional role). Skills are normalized server-side. Comparable history starts {RULES_SINCE}; returns change_pp only when comparable days cover the period, else insufficient_history=true.',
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
        f'Top rising (>=+1 pp) & falling (<=-1 pp) skills (days=7..90, min_sample=5). Comparable history starts {RULES_SINCE}; returns lists only when comparable days cover the period, else insufficient_history=true.',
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
        f'Daily monthly-salary quantiles (p25/median/p75, min_sample=5) & salary-transparency share over 7-365d. Comparable history starts {RULES_SINCE}; returns change only when comparable days cover the period.',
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
        f'Daily market share trend by level, experience, work_format, eligibility, city, or source (7-365d). Comparable history starts {RULES_SINCE}; returns deltas only when comparable days cover the period.',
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
        f'Daily open, new, closed vacancies, net flow, median days open (min_sample=5), and unique hiring companies (7-365d). Comparable history starts {RULES_SINCE}; returns change only when comparable days cover the period.',
        {
            'profession': _PROFESSION_PROP,
            'days': {'type': 'integer', 'minimum': 7, 'maximum': 365},
            'country': _COUNTRY_PROP,
        },
    ),
    _tool_def(
        'top_companies_weekly',
        f'Weekly top hiring companies (1-52w): vacancies listed during the week (with those closed since; open_now is today\'s count), WoW change (requires completed weeks >= max(2, weeks) since {RUSSIA_SINCE}), salary count, top roles.',
        {
            'weeks': {'type': 'integer', 'minimum': 1, 'maximum': 52},
            'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50},
            'country': _COUNTRY_PROP,
        },
    ),
]

TOOL_NAMES: frozenset[str] = frozenset(t['name'] for t in MCP_TOOLS)
