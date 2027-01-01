"""The professions CareerFlow counts, and the other ways people and clients write them."""
from application.profession_pages import PAGES_BY_SLUG
from domain.languages import LANGUAGES
from ingestion.classify import PROFESSION_RULES

PROFESSIONS: tuple[str, ...] = tuple(name for name, _ in PROFESSION_RULES)

PROFESSION_ALIASES: dict[str, str] = {
    'da': 'Data Analyst',
    'ds': 'Data Scientist',
    'de': 'Data Engineer',
    'ba': 'Business Analyst',
    'sa': 'System Analyst',
    'systems analyst': 'System Analyst',
    'системный аналитик': 'System Analyst',
    'embedded': 'Embedded Engineer',
    'firmware': 'Embedded Engineer',
    'fpga': 'Embedded Engineer',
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
    'cloud': 'Cloud Engineer',
    'devops': 'Cloud Engineer',
    'devops engineer': 'Cloud Engineer',
    'sec': 'Security Engineer',
    'security': 'Security Engineer',
    'cybersecurity': 'Security Engineer',
    'sysadmin': 'System Administrator',
    'support': 'IT Support Specialist',
    'helpdesk': 'IT Support Specialist',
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
    'ml engineer': 'Machine Learning Engineer',
    'ai': 'AI Engineer',
    'llm engineer': 'AI Engineer',
    'prompt engineer': 'AI Engineer',
    'ai инженер': 'AI Engineer',
    'data science': 'Data Scientist',
    'bi': 'Data Analyst',
    'product': 'Product Manager',
    'project': 'Project Manager',
    'ui/ux': 'UI/UX Designer',
    'designer': 'UI/UX Designer',
    'tester': 'QA Engineer',
    'android': 'Mobile Developer',
    'ios': 'Mobile Developer',
    'full stack': 'Full-stack Developer',
    'sre': 'Cloud Engineer',
    'infosec': 'Security Engineer',
    'иб': 'Security Engineer',
    'сисадмин': 'System Administrator',
    'техподдержка': 'IT Support Specialist',
    'dev': 'Software Engineer',
    'developer': 'Software Engineer',
    'разработчик': 'Software Engineer',
    # Names an earlier version of SERVER_INSTRUCTIONS gave; clients that remember them still send them.
    'devops / cloud engineer': 'Cloud Engineer',
    'cybersecurity engineer': 'Security Engineer',
    'it support / helpdesk': 'IT Support Specialist',
}

# Developers of one language (domain.languages) are asked for in the same places as professions.
LANGUAGE_ALIASES: dict[str, str] = {
    'java': 'Java Developer',
    'python': 'Python Developer',
    'django': 'Python Developer',
    'go': 'Go Developer',
    'golang': 'Go Developer',
    'c#': 'C# Developer',
    'csharp': 'C# Developer',
    '.net': 'C# Developer',
    'dotnet': 'C# Developer',
    'php': 'PHP Developer',
    'c++': 'C++ Developer',
    'cpp': 'C++ Developer',
}


def resolve_profession(raw: object) -> str | None:
    """The canonical name for a name, slug or alias in any letter case; None for an empty value. Raises ValueError with
    the list of professions for anything else, so a typo does not read as "no vacancies"."""
    text = ' '.join(str(raw or '').split())
    if not text:
        return None
    low = text.lower()
    if low in PROFESSION_ALIASES:
        return PROFESSION_ALIASES[low]
    if low in LANGUAGE_ALIASES:
        return LANGUAGE_ALIASES[low]
    if low in PAGES_BY_SLUG:
        return PAGES_BY_SLUG[low]
    for name in PROFESSIONS + LANGUAGES:
        if name.lower() == low:
            return name
    raise ValueError(f'Unknown profession "{text}". Valid professions: {", ".join(PROFESSIONS + LANGUAGES)}.')
