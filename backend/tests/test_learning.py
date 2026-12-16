"""Learning plans: content is complete in three languages, solutions run, the page gets no solutions."""
import json
import sqlite3

import pytest

from application import learning

PLANS = learning.available_skills()


def raw(skill):
    return json.loads((learning.PLANS_DIR / f'{skill}.json').read_text(encoding='utf-8'))


def test_sql_plan_exists():
    assert 'sql' in PLANS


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
        assert topic['materials'], topic['id']
        for item in topic['materials']:
            assert item['url'].startswith('https://') and item['lang'] in learning.LANGS
            assert item['title'] and item['source'] and item['kind'] in {'lesson', 'course', 'docs', 'interactive', 'video'}
            assert isinstance(item.get('signup', False), bool)
        for task in topic['tasks']:
            assert set(task['prompt']) == set(learning.LANGS) and all(task['prompt'].values())


@pytest.mark.parametrize('skill', PLANS)
def test_every_solution_runs_and_matches_its_own_result(skill):
    plan = learning.load_plan(skill)
    assert plan is not None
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


def test_matching_rules():
    expected = {'columns': 2, 'rows': [['Almaty', 4], ['Astana', 3]]}
    assert learning.matches(expected, [['Almaty', 4.0], ['Astana', 3]], ordered=True)
    assert learning.matches(expected, [['Astana', 3], ['Almaty', 4]], ordered=False)
    assert not learning.matches(expected, [['Astana', 3], ['Almaty', 4]], ordered=True)
    assert not learning.matches(expected, [['Almaty', 4]], ordered=False)
    assert not learning.matches(expected, [['Almaty', 4, 1], ['Astana', 3, 1]], ordered=False)
    assert learning.matches({'columns': 1, 'rows': [[96500.0]]}, [[96500.004]], ordered=False)
    assert not learning.matches({'columns': 1, 'rows': [[96500.0]]}, [[96501]], ordered=False)


def test_api_serves_localized_plan_without_solutions(client):
    assert client.get('/learning-plans').json() == {'skills': PLANS}
    body = client.get('/learning-plans/sql', params={'lang': 'kk'}).json()
    assert 'solution' not in json.dumps(body)
    topic = body['topics'][0]
    assert topic['title'] == 'SELECT, сұрыптау және LIMIT'
    # Kazakh readers get Russian materials before English ones.
    langs = [item['lang'] for item in topic['materials']]
    assert langs == sorted(langs, key=('kk', 'ru', 'en').index)
    task = topic['tasks'][0]
    assert task['expected']['columns'] == 2 and task['expected']['rows'][0] == ['Aigerim', 'Almaty']
    assert client.get('/learning-plans/cobol').status_code == 404
    assert client.get('/learning-plans/sql', params={'lang': 'de'}).status_code == 422
