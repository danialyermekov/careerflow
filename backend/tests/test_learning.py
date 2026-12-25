"""Learning plans: content is complete in three languages, solutions run, the page gets no solutions."""
import json
import re
import sqlite3
from pathlib import Path

import pandas as pd
import pytest

from application import learning

PLANS = learning.available_skills()


def raw(skill):
    return json.loads((learning.PLANS_DIR / f'{skill}.json').read_text(encoding='utf-8'))


def test_sql_and_python_plans_exist():
    assert {'python', 'sql'} <= set(PLANS)
    py_plan = raw('python')
    assert 10 <= len(py_plan['topics']) <= 12
    py_tasks = [task for topic in py_plan['topics'] for task in topic['tasks']]
    assert 18 <= len(py_tasks) <= 24


@pytest.mark.parametrize('skill', PLANS)
def test_plan_is_complete_in_every_language(skill):
    plan = raw(skill)
    for field in (plan['title'], plan['intro'], plan['dataset']['description']):
        assert set(field) == set(learning.LANGS) and all(field.values())
    task_ids = [task['id'] for topic in plan['topics'] for task in topic['tasks']]
    assert len(task_ids) == len(set(task_ids))
    assert len({topic['id'] for topic in plan['topics']}) == len(plan['topics'])
    for topic in plan['topics']:
        for field in (topic['title'], topic['summary']):
            assert set(field) == set(learning.LANGS) and all(field.values())
        assert 2 <= len(topic['materials']) <= 6, topic['id']
        for item in topic['materials']:
            assert item['url'].startswith('https://') and item['lang'] in learning.LANGS
            assert item['title'] and item['source'] and item['kind'] in {'lesson', 'course', 'docs', 'interactive', 'video'}
            assert isinstance(item.get('signup', False), bool)
        for task in topic['tasks']:
            assert set(task['prompt']) == set(learning.LANGS) and all(task['prompt'].values())
            assert set(task['hint']) == set(learning.LANGS) and all(task['hint'].values())


@pytest.mark.parametrize('skill', PLANS)
def test_every_solution_runs_and_matches_its_own_result(skill):
    plan = learning.load_plan(skill)
    assert plan is not None
    if 'schema' in plan['dataset']:
        database = sqlite3.connect(':memory:')
        for statement in plan['dataset']['schema']:
            database.execute(statement)
        for topic in plan['topics']:
            for task in topic['tasks']:
                rows = [list(row) for row in database.execute(task['solution']).fetchall()]
                assert rows, task['id']
                assert learning.matches(task['expected'], rows, task['ordered'])
                # Rows in another order only pass when order does not matter.
                if len(rows) > 1 and rows != rows[::-1]:
                    assert learning.matches(task['expected'], rows[::-1], task['ordered']) is not task['ordered']
    else:
        dataset_files = plan['dataset'].get('files') or {}
        for topic in plan['topics']:
            for task in topic['tasks']:
                assert len(task['cases']) >= 2, task['id']
                outputs = learning.run_python_solution(task['solution'], task, dataset_files)
                assert len(outputs) == len(task['expected_cases'])
                for actual, expected_case in zip(outputs, task['expected_cases']):
                    assert learning.python_matches(expected_case['expected'], actual), task['id']
                    assert not learning.python_matches(expected_case['expected'], '__wrong_sentinel__'), task['id']


def test_the_plan_of_a_result_counts_as_many_tasks_as_there_are():
    # The site takes the number without loading the plans (frontend/src/utils/practiceProgress.js).
    source = (Path(__file__).parents[2] / 'frontend/src/utils/practiceProgress.js').read_text(encoding='utf-8')
    written = dict(re.findall(r'(\w+): (\d+)', source.split('PRACTICE_TASKS = {')[1].split('}')[0]))
    assert written == {skill: str(sum(len(topic['tasks']) for topic in raw(skill)['topics'])) for skill in PLANS}


def test_matching_rules():
    expected = {'columns': 2, 'rows': [['Almaty', 4], ['Astana', 3]]}
    assert learning.matches(expected, [['Almaty', 4.0], ['Astana', 3]], ordered=True)
    assert learning.matches(expected, [['Astana', 3], ['Almaty', 4]], ordered=False)
    assert not learning.matches(expected, [['Astana', 3], ['Almaty', 4]], ordered=True)
    assert not learning.matches(expected, [['Almaty', 4]], ordered=False)
    assert not learning.matches(expected, [['Almaty', 4, 1], ['Astana', 3, 1]], ordered=False)
    assert learning.matches({'columns': 1, 'rows': [[96500.0]]}, [[96500.004]], ordered=False)
    assert not learning.matches({'columns': 1, 'rows': [[96500.0]]}, [[96501]], ordered=False)


def test_python_matching_rules():
    assert learning.python_matches(True, True)
    assert not learning.python_matches(True, 1)
    assert not learning.python_matches(False, 0)
    assert learning.python_matches([1, 2.5], (1, 2.50001))
    df = pd.DataFrame([{'city': 'Almaty', 'revenue': 60000}])
    assert learning.python_matches([{'city': 'Almaty', 'revenue': 60000}], df)
    assert not learning.python_matches([{'city': 'Almaty', 'revenue': 60000}], [{'city': 'Astana', 'revenue': 60000}])


def test_api_serves_localized_plans_without_solutions(client):
    assert client.get('/learning-plans').json() == {'skills': PLANS}
    sql_body = client.get('/learning-plans/sql', params={'lang': 'kk'}).json()
    assert 'solution' not in json.dumps(sql_body)
    topic = sql_body['topics'][0]
    assert topic['title'] == 'SELECT, сұрыптау және LIMIT'
    langs = [item['lang'] for item in topic['materials']]
    assert langs == sorted(langs, key=('kk', 'ru', 'en').index)
    task = topic['tasks'][0]
    assert task['expected']['columns'] == 2 and task['expected']['rows'][0] == ['Aigerim', 'Almaty']
    assert task['hint']

    py_body = client.get('/learning-plans/python', params={'lang': 'kk'}).json()
    assert 'solution' not in json.dumps(py_body)
    assert py_body['skill'] == 'python'
    assert 'orders.csv' in py_body['dataset']['files']
    py_topic = py_body['topics'][0]
    py_langs = [item['lang'] for item in py_topic['materials']]
    assert py_langs == sorted(py_langs, key=('kk', 'ru', 'en').index)
    py_task = py_topic['tasks'][0]
    assert py_task['function'] == 'total_with_vat'
    assert py_task['starter'].startswith('def total_with_vat')
    assert py_task['cases'][0]['expected'] == 11200
    assert py_task['hint']

    sql_sol = client.get(f"/learning-plans/sql/tasks/{task['id']}/solution")
    assert sql_sol.status_code == 200 and 'SELECT' in sql_sol.json()['solution']
    py_sol = client.get(f"/learning-plans/python/tasks/{py_task['id']}/solution")
    assert py_sol.status_code == 200 and 'def total_with_vat' in py_sol.json()['solution']
    assert client.get('/learning-plans/sql/tasks/no-such-task/solution').status_code == 404
    assert client.get('/learning-plans/cobol/tasks/any/solution').status_code == 404

    assert client.get('/learning-plans/cobol').status_code == 404
    assert client.get('/learning-plans/python', params={'lang': 'de'}).status_code == 422
