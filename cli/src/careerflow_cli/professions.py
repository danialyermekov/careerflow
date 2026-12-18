"""Canonical CareerFlow professions, slugs, localized names, and fuzzy alias resolution."""
import difflib
import re

PROFESSIONS: tuple[str, ...] = (
    'Machine Learning Engineer',
    'Data Scientist',
    'Data Engineer',
    'Business Analyst',
    'Data Analyst',
    'Product Manager',
    'Project Manager',
    'UI/UX Designer',
    'QA Engineer',
    'Mobile Developer',
    'Frontend Developer',
    'Full-stack Developer',
    'Backend Developer',
    '1C Developer',
    'Cloud Engineer',
    'Security Engineer',
    'System Administrator',
    'IT Support Specialist',
    'Solutions Architect',
    'Software Engineer',
)

LOCAL_NAMES: dict[str, dict[str, str]] = {
    'ru': {
        'Machine Learning Engineer': 'ML-инженер',
        'Data Scientist': 'Специалист по Data Science',
        'Data Engineer': 'Инженер данных',
        'Business Analyst': 'Бизнес-аналитик',
        'Data Analyst': 'Аналитик данных',
        'Product Manager': 'Продакт-менеджер',
        'Project Manager': 'Проджект-менеджер',
        'UI/UX Designer': 'UI/UX-дизайнер',
        'QA Engineer': 'QA-инженер',
        'Mobile Developer': 'Мобильный разработчик',
        'Frontend Developer': 'Фронтенд-разработчик',
        'Full-stack Developer': 'Fullstack-разработчик',
        'Backend Developer': 'Бэкенд-разработчик',
        '1C Developer': 'Программист 1С',
        'Cloud Engineer': 'Облачный инженер',
        'Security Engineer': 'Специалист по информационной безопасности',
        'System Administrator': 'Системный администратор',
        'IT Support Specialist': 'Специалист техподдержки',
        'Solutions Architect': 'Архитектор решений',
        'Software Engineer': 'Инженер-программист',
    },
    'kk': {
        'Machine Learning Engineer': 'ML инженері',
        'Data Scientist': 'Data Science маманы',
        'Data Engineer': 'Деректер инженері',
        'Business Analyst': 'Бизнес-аналитик',
        'Data Analyst': 'Деректер аналитигі',
        'Product Manager': 'Өнім менеджері',
        'Project Manager': 'Жоба менеджері',
        'UI/UX Designer': 'UI/UX дизайнері',
        'QA Engineer': 'QA инженері',
        'Mobile Developer': 'Мобильді әзірлеуші',
        'Frontend Developer': 'Фронтенд-әзірлеуші',
        'Full-stack Developer': 'Fullstack-әзірлеуші',
        'Backend Developer': 'Бэкенд-әзірлеуші',
        '1C Developer': '1С бағдарламашысы',
        'Cloud Engineer': 'Бұлттық инженер',
        'Security Engineer': 'Ақпараттық қауіпсіздік маманы',
        'System Administrator': 'Жүйелік әкімші',
        'IT Support Specialist': 'Техникалық қолдау маманы',
        'Solutions Architect': 'Шешімдер сәулетшісі',
        'Software Engineer': 'Бағдарламалық инженер',
    },
}

ALIASES: dict[str, str] = {
    'ml': 'Machine Learning Engineer',
    'mle': 'Machine Learning Engineer',
    'ml engineer': 'Machine Learning Engineer',
    'ai engineer': 'Machine Learning Engineer',
    'ds': 'Data Scientist',
    'data science': 'Data Scientist',
    'de': 'Data Engineer',
    'ba': 'Business Analyst',
    'da': 'Data Analyst',
    'bi': 'Data Analyst',
    'pm': 'Product Manager',
    'product': 'Product Manager',
    'proj': 'Project Manager',
    'project': 'Project Manager',
    'ux': 'UI/UX Designer',
    'ui': 'UI/UX Designer',
    'ui/ux': 'UI/UX Designer',
    'designer': 'UI/UX Designer',
    'qa': 'QA Engineer',
    'tester': 'QA Engineer',
    'тестировщик': 'QA Engineer',
    'mobile': 'Mobile Developer',
    'android': 'Mobile Developer',
    'ios': 'Mobile Developer',
    'fe': 'Frontend Developer',
    'frontend': 'Frontend Developer',
    'фронтенд': 'Frontend Developer',
    'fs': 'Full-stack Developer',
    'fullstack': 'Full-stack Developer',
    'full stack': 'Full-stack Developer',
    'be': 'Backend Developer',
    'backend': 'Backend Developer',
    'бэкенд': 'Backend Developer',
    '1c': '1C Developer',
    '1с': '1C Developer',
    'cloud': 'Cloud Engineer',
    'devops': 'Cloud Engineer',
    'sre': 'Cloud Engineer',
    'sec': 'Security Engineer',
    'security': 'Security Engineer',
    'infosec': 'Security Engineer',
    'иб': 'Security Engineer',
    'sysadmin': 'System Administrator',
    'сисадмин': 'System Administrator',
    'support': 'IT Support Specialist',
    'helpdesk': 'IT Support Specialist',
    'техподдержка': 'IT Support Specialist',
    'architect': 'Solutions Architect',
    'se': 'Software Engineer',
    'swe': 'Software Engineer',
    'dev': 'Software Engineer',
    'developer': 'Software Engineer',
    'разработчик': 'Software Engineer',
}


class ProfessionNotFoundError(ValueError):
    """Raised when a user-supplied profession name does not match any known profession."""

    def __init__(self, query: str, suggestions: list[str]) -> None:
        self.query = query
        self.suggestions = suggestions
        hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ''
        super().__init__(f"Unknown profession '{query}'.{hint} Run 'careerflow professions' to list all 20.")


def profession_slug(name: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')


def local_profession(name: str, lang: str = 'en') -> str:
    return LOCAL_NAMES.get(lang, {}).get(name, name)


def _lookup_table() -> dict[str, str]:
    table: dict[str, str] = {}
    for prof in PROFESSIONS:
        table[prof.lower()] = prof
        table[profession_slug(prof)] = prof
        table[profession_slug(prof).replace('-', ' ')] = prof
    for mapping in LOCAL_NAMES.values():
        for canonical, translated in mapping.items():
            table[translated.lower()] = canonical
    for alias, canonical in ALIASES.items():
        table[alias.lower()] = canonical
    return table


_LOOKUP = _lookup_table()


def resolve_profession(raw: str, extra_names: list[str] | None = None) -> str:
    """Resolve a profession name case-insensitively with slug, localized name, and alias support."""
    cleaned = ' '.join(raw.strip().split())
    key = cleaned.lower()
    if key in _LOOKUP:
        return _LOOKUP[key]
    for name in extra_names or ():
        if name.lower() == key:
            return name
    # Unique substring match (e.g. "data anal" -> "Data Analyst").
    all_names = list(dict.fromkeys([*PROFESSIONS, *(extra_names or ())]))
    substring = [name for name in all_names if key in name.lower()]
    if len(substring) == 1:
        return substring[0]
    candidates = difflib.get_close_matches(key, list(_LOOKUP.keys()), n=4, cutoff=0.5)
    suggestions = list(dict.fromkeys(_LOOKUP[c] for c in candidates))[:3]
    if not suggestions and substring:
        suggestions = substring[:3]
    raise ProfessionNotFoundError(cleaned, suggestions)


def normalize_place(raw: str | None) -> str | None:
    """Accept country, kz, kazakhstan, remote (case-insensitive) and normalize to API values."""
    if raw is None or not raw.strip():
        return None
    key = raw.strip().lower()
    if key in {'country', 'kz', 'kazakhstan', 'казахстан', 'қазақстан'}:
        return 'country'
    if key in {'remote', 'удалённо', 'удаленно', 'қашықтан'}:
        return 'remote'
    raise ValueError(f"Unknown place '{raw}'. Use: kz (or country) | remote.")
