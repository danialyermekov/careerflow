"""Learning plans: ordered topics per skill, free materials and practical tasks checked in the browser.

A plan lives in `data/learning/<skill>.json`, written and reviewed by hand (see scripts/learning_sources.py for
finding Stepik lessons). SQL tasks run in the visitor's browser on a small SQLite database (sql.js), and Python
tasks run in a Web Worker via Pyodide, so the server never executes visitor code. The page gets each task's
expected outputs, computed here by running the reference solution once; the solution itself is not sent.
"""
import copy
import json
import math
import sqlite3
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any

from core.config import DATA_DIR

PLANS_DIR = DATA_DIR / 'learning'
LANGS = ('en', 'ru', 'kk')
# Materials in the reader's language first; Kazakh readers get Russian before English.
MATERIAL_ORDER = {'en': ('en', 'ru', 'kk'), 'ru': ('ru', 'en', 'kk'), 'kk': ('kk', 'ru', 'en')}


def available_skills(directory: Path = PLANS_DIR) -> list[str]:
    return sorted(path.stem for path in directory.glob('*.json'))


def normalize_python_value(value: Any) -> Any:
    """Convert Python/pandas/numpy return values into a canonical JSON-compatible structure."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if hasattr(value, 'to_dict') and hasattr(value, 'columns'):
        return normalize_python_value(value.to_dict(orient='records'))
    if hasattr(value, 'item') and hasattr(value, 'ndim') and getattr(value, 'ndim', 1) == 0:
        return normalize_python_value(value.item())
    if hasattr(value, 'tolist') and not isinstance(value, (bytes, bytearray)):
        return normalize_python_value(value.tolist())
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return str(value)
        return round(value, 4)
    if isinstance(value, (list, tuple)):
        return [normalize_python_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): normalize_python_value(item) for key, item in value.items()}
    return value


def python_matches(expected: Any, actual: Any) -> bool:
    """Whether a candidate Python return value matches the reference output."""
    norm_exp = normalize_python_value(expected)
    norm_act = normalize_python_value(actual)
    return _values_equal(norm_exp, norm_act)


def _values_equal(want: Any, got: Any) -> bool:
    if isinstance(want, bool) or isinstance(got, bool):
        return isinstance(want, bool) and isinstance(got, bool) and want is got
    if isinstance(want, (int, float)) and isinstance(got, (int, float)):
        if isinstance(want, int) and isinstance(got, int):
            return want == got
        return math.isclose(float(want), float(got), rel_tol=1e-6, abs_tol=1e-3)
    if isinstance(want, list) and isinstance(got, list):
        return len(want) == len(got) and all(_values_equal(a, b) for a, b in zip(want, got))
    if isinstance(want, dict) and isinstance(got, dict):
        return set(want) == set(got) and all(_values_equal(want[k], got[k]) for k in want)
    return want == got


def run_python_solution(solution: str, task: dict[str, Any], dataset_files: dict[str, str] | None = None) -> list[Any]:
    """Execute a Python reference or candidate solution against `task['cases']` in a temporary directory."""
    files_map = {**(dataset_files or {}), **(task.get('files') or {})}
    namespace: dict[str, Any] = {'__name__': '__practice__'}
    exec(compile(solution, f"<plan:{task['id']}>", 'exec'), namespace)
    target = namespace[task['function']]
    outputs: list[Any] = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for filename, content in files_map.items():
            file_path = tmp_dir / filename
            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_path.write_text(content, encoding='utf-8')

        def resolve_arg(arg: Any) -> Any:
            if isinstance(arg, str) and arg in files_map:
                return str(tmp_dir / arg)
            return copy.deepcopy(arg)

        for case in task['cases']:
            args = [resolve_arg(arg) for arg in case.get('args', ())]
            kwargs = {key: resolve_arg(val) for key, val in (case.get('kwargs') or {}).items()}
            if 'methods' in case:
                instance = target(*args, **kwargs)
                raw = [getattr(instance, name)(*[resolve_arg(a) for a in m_args]) for name, m_args in case['methods']]
            else:
                raw = target(*args, **kwargs)
            outputs.append(normalize_python_value(raw))
    return outputs


@lru_cache(maxsize=16)
def load_plan(skill: str, directory: Path = PLANS_DIR) -> dict | None:
    """The plan with each task's expected result, or None when the skill has no plan."""
    if skill not in available_skills(directory):
        return None
    plan = json.loads((directory / f'{skill}.json').read_text(encoding='utf-8'))
    if 'schema' in plan['dataset']:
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
    else:
        dataset_files = plan['dataset'].get('files') or {}
        for topic in plan['topics']:
            for task in topic['tasks']:
                expected_values = run_python_solution(task['solution'], task, dataset_files)
                task['expected_cases'] = [
                    {**case, 'expected': expected}
                    for case, expected in zip(task['cases'], expected_values)
                ]
    return plan


def localized_plan(skill: str, lang: str) -> dict | None:
    """The plan in `lang` for the page: no reference solutions."""
    plan = load_plan(skill)
    if plan is None:
        return None
    order = MATERIAL_ORDER[lang]
    is_sql = 'schema' in plan['dataset']
    dataset = (
        {'description': plan['dataset']['description'][lang], 'schema': plan['dataset']['schema']}
        if is_sql
        else {'description': plan['dataset']['description'][lang], 'files': plan['dataset'].get('files') or {}}
    )
    return {
        'skill': plan['skill'],
        'title': plan['title'][lang],
        'intro': plan['intro'][lang],
        'dataset': dataset,
        'topics': [{
            'id': topic['id'],
            'title': topic['title'][lang],
            'summary': topic['summary'][lang],
            'materials': sorted(topic['materials'], key=lambda item: order.index(item['lang'])),
            'tasks': [
                {
                    'id': task['id'],
                    'prompt': task['prompt'][lang],
                    'ordered': task['ordered'],
                    'expected': task['expected'],
                    **({'hint': task['hint'][lang]} if task.get('hint') else {}),
                }
                if is_sql else {
                    'id': task['id'],
                    'prompt': task['prompt'][lang],
                    'function': task['function'],
                    'starter': task['starter'],
                    'cases': task['expected_cases'],
                    **({'hint': task['hint'][lang]} if task.get('hint') else {}),
                    **({'files': task['files']} if task.get('files') else {}),
                    **({'packages': task['packages']} if task.get('packages') else {}),
                }
                for task in topic['tasks']
            ],
        } for topic in plan['topics']],
    }


def task_solution(skill: str, task_id: str) -> str | None:
    """Reference solution for a single task, returned only on explicit request after an attempt."""
    plan = load_plan(skill)
    if plan is None:
        return None
    for topic in plan['topics']:
        for task in topic['tasks']:
            if task['id'] == task_id:
                return task['solution']
    return None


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
