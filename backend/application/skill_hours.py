"""Rough hours to learn a skill well enough for an entry-level vacancy, for skills whose courses state no length.

The numbers are estimates for planning, shown with "≈": a learner with the profession's basics, an hour of
course plus practice. They only order a plan and give it a pace; nothing is scored by them.
"""
from application.market_profiles import CATEGORY_OF

CATEGORY_HOURS: dict[str, int] = {
    'programming': 40, 'webframeworks': 30, 'libraries': 25, 'databases': 15, 'analyst_tools': 15,
    'management': 10, 'cloud': 30, 'devops': 20, 'infrastructure': 20, 'design': 15, 'testing': 15, 'security': 20,
}
DEFAULT_HOURS = 15
SKILL_HOURS: dict[str, int] = {
    'python': 40, 'sql': 20, 'java': 60, 'javascript': 40, 'typescript': 15, 'go': 40, 'c#': 50, 'c++': 60,
    'bash': 10, 'vba': 15, '1c': 40, 'r': 30, 'kotlin': 40, 'swift': 40, 'php': 40,
    'html': 10, 'css': 15, 'react.js': 30, 'vue.js': 25, 'angular.js': 35, 'next.js': 15, 'node.js': 25,
    'django': 25, 'fastapi': 12, 'flask': 12, 'spring': 40, 'flutter': 35, 'android': 50, 'ios': 50,
    'pandas': 15, 'numpy': 8, 'scikit-learn': 20, 'statistics': 30, 'machine learning': 40, 'deep learning': 40,
    'pytorch': 25, 'tensorflow': 25, 'nlp': 30, 'computer vision': 30, 'llm': 15, 'rag': 10, 'mlops': 25,
    'spark': 20, 'airflow': 10, 'kafka': 12, 'dbt': 10, 'etl': 15, 'data modeling': 15, 'databricks': 15,
    'postgresql': 15, 'mongodb': 10, 'redis': 6, 'clickhouse': 10, 'no-sql': 10,
    'excel': 10, 'powerbi': 15, 'tableau': 15, 'looker': 10, 'a/b testing': 10, 'product analytics': 15,
    'agile': 6, 'jira': 4, 'confluence': 3, 'bpmn': 8, 'uml': 8, 'requirements': 12, 'stakeholder management': 6,
    'product management': 20, 'risk management': 10, 'pmp': 35, 'ms project': 6,
    'aws': 30, 'azure': 30, 'gcp': 30,
    'docker': 10, 'kubernetes': 25, 'terraform': 15, 'ansible': 12, 'jenkins': 10, 'ci/cd': 10, 'helm': 6,
    'monitoring': 10, 'linux': 20, 'networking': 25, 'windows server': 20, 'active directory': 12,
    'figma': 10, 'ux research': 15, 'prototyping': 10, 'design systems': 12,
    'manual testing': 15, 'test automation': 25, 'selenium': 15, 'playwright': 12, 'cypress': 12, 'postman': 5,
    'jmeter': 8, 'git': 6, 'rest api': 8,
    'mysql': 12, 'ms sql server': 15, 'greenplum': 12, 'dwh': 20, 'superset': 8, 'datalens': 8, 'qlik': 12, 'gradient boosting': 12,
    'swagger': 4, 'symfony': 30, 'nestjs': 15, 'hibernate': 15, 'entity framework': 12, 'redux': 8, 'webpack': 6, 'qt': 30,
    'unity': 50, 'unreal engine': 60, 'bitrix': 25, 'test design': 12, 'pytest': 8, 'nginx': 6, 'yandex cloud': 20, 'backup': 6,
    'voip': 12, 'pc hardware': 15, 'antivirus': 4, 'dlp': 10, 'cryptography': 20, 'fstec': 15, 'plc': 40, 'microcontrollers': 40,
    'fpga': 60,
}
# A course longer than this is a programme; its length says little about one step of a plan.
COURSE_HOURS_CAP = 60


def estimated_hours(skill: str) -> int:
    return SKILL_HOURS.get(skill) or CATEGORY_HOURS.get(CATEGORY_OF.get(skill, ''), DEFAULT_HOURS)


def step_hours(skill: str, main_course: dict | None) -> tuple[int, bool]:
    """Hours for a plan step and whether they are an estimate: the main course's stated length when it has a
    sensible one, otherwise the estimate for the skill."""
    hours = (main_course or {}).get('hours')
    if isinstance(hours, (int, float)) and 0 < hours <= COURSE_HOURS_CAP:
        return max(1, round(hours)), False
    return estimated_hours(skill), True
