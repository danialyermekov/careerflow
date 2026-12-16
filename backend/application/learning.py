"""Learning plans: ordered topics per skill, free materials and practical tasks checked in the browser.

A plan lives in `data/learning/<skill>.json`, written and reviewed by hand (see scripts/learning_sources.py for
finding Stepik lessons). SQL tasks run in the visitor's browser on a small SQLite database (sql.js), so the
server never executes visitor code. The page gets each task's expected result, computed here by running the
reference solution on the same database; the solution itself is not sent.

A result matches when it has the same rows (in the same order for `ordered` tasks), with numbers compared to
two decimal places and column names ignored.
"""
import json
import sqlite3
from functools import lru_cache
from pathlib import Path

from core.config import DATA_DIR

PLANS_DIR = DATA_DIR / 'learning'
LANGS = ('en', 'ru', 'kk')
# Materials in the reader's language first; Kazakh readers get Russian before English.
MATERIAL_ORDER = {'en': ('en', 'ru', 'kk'), 'ru': ('ru', 'en', 'kk'), 'kk': ('kk', 'ru', 'en')}


def available_skills(directory: Path = PLANS_DIR) -> list[str]:
    return sorted(path.stem for path in directory.glob('*.json'))


@lru_cache(maxsize=16)
def load_plan(skill: str, directory: Path = PLANS_DIR) -> dict | None:
    """The plan with each task's expected result, or None when the skill has no plan."""
    if skill not in available_skills(directory):
        return None
    plan = json.loads((directory / f'{skill}.json').read_text(encoding='utf-8'))
    database = sqlite3.connect(':memory:')
    try:
        for statement in plan['dataset']['schema']:
            database.execute(statement)
        for topic in plan['topics']:
            for task in topic['tasks']:
                cursor = database.execute(task['solution'])
                task['expected'] = {'columns': len(cursor.description), 'rows': [list(row) for row in cursor.fetchall()]}
    finally:
        database.close()
    return plan


def localized_plan(skill: str, lang: str) -> dict | None:
    """The plan in `lang` for the page: no reference solutions."""
    plan = load_plan(skill)
    if plan is None:
        return None
    order = MATERIAL_ORDER[lang]
    return {
        'skill': plan['skill'],
        'title': plan['title'][lang],
        'intro': plan['intro'][lang],
        'dataset': {'description': plan['dataset']['description'][lang], 'schema': plan['dataset']['schema']},
        'topics': [{
            'id': topic['id'],
            'title': topic['title'][lang],
            'summary': topic['summary'][lang],
            'materials': sorted(topic['materials'], key=lambda item: order.index(item['lang'])),
            'tasks': [{'id': task['id'], 'prompt': task['prompt'][lang], 'ordered': task['ordered'],
                       'expected': task['expected']} for task in topic['tasks']],
        } for topic in plan['topics']],
    }


def matches(expected: dict, rows: list[list], ordered: bool) -> bool:
    """Whether `rows` from the visitor's query equal the expected result; the rule the page applies too."""
    if any(len(row) != expected['columns'] for row in rows):
        return False
    want = [_normal(row) for row in expected['rows']]
    got = [_normal(row) for row in rows]
    if ordered:
        return got == want
    return sorted(got, key=repr) == sorted(want, key=repr)


def _normal(row: list) -> tuple:
    return tuple(round(float(value), 2) if isinstance(value, (int, float)) and not isinstance(value, bool)
                 else value.strip() if isinstance(value, str) else value for value in row)
