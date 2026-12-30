"""The learning plan as one path ordered by vacancies opened per hour of study."""
from application.learning_path import learning_path
from application.recommendations import RecommendationService
from application.runtime import Runtime
from application.skill_hours import COURSE_HOURS_CAP, estimated_hours, step_hours
from infrastructure import content_store, market_store
from test_progress_impact import VACANCY_ROWS, _CourseStub, _FixedMarket, _LLMStub


def jobs(*skill_sets):
    return [{'skills': list(skills)} for skills in skill_sets]


def test_steps_that_open_vacancies_come_first_per_hour_of_study():
    rows = jobs(['sql', 'excel', 'powerbi'], ['sql', 'excel', 'powerbi'], ['sql', 'tableau', 'statistics'],
                ['sql', 'statistics', 'python'], ['sql', 'statistics', 'airflow'])
    steps = [('analyst_tools', 'tableau'), ('libraries', 'statistics'), ('analyst_tools', 'excel'),
             ('analyst_tools', 'powerbi')]
    path = learning_path(rows, ['SQL'], steps)
    assert path['total'] == 5 and path['ready_before'] == 0
    order = [step['skill'] for step in path['steps']]
    # Excel (10 h) makes both Power BI postings one skill away; Statistics (30 h) opens three but costs three times as much.
    assert order[0] == 'excel'
    first = path['steps'][0]
    assert (first['gain'], first['ready_after'], first['hours'], first['hours_estimated']) == (2, 2, 10, True)
    assert path['steps'][-1]['ready_after'] == 5
    assert [step['ready_after'] for step in path['steps']] == sorted(step['ready_after'] for step in path['steps'])
    assert {step['category'] for step in path['steps']} == {'analyst_tools', 'libraries'}


def test_without_any_gain_the_skill_asked_for_most_per_hour_comes_first():
    rows = jobs(['a1', 'a2', 'a3', 'docker'], ['b1', 'b2', 'b3', 'docker'], ['c1', 'c2', 'c3', 'kubernetes'])
    path = learning_path(rows, [], [('devops', 'kubernetes'), ('devops', 'docker')])
    assert [step['skill'] for step in path['steps']] == ['docker', 'kubernetes']
    assert path['steps'][0]['share'] == 0.667 and path['steps'][0]['gain'] == 0


def test_a_beginner_starts_with_the_skill_asked_for_most():
    # Agile (6 h) opens a vacancy per fewer hours than Python (40 h), but somebody with no skills needs the basics first.
    rows = jobs(['python', 'agile'], ['python', 'sql'], ['python', 'sql', 'git'], ['python', 'docker', 'sql'], ['agile', 'jira'])
    steps = [('management', 'agile'), ('programming', 'python'), ('programming', 'sql')]
    assert learning_path(rows, [], steps)['steps'][0]['skill'] == 'python'
    # A skill the profession does not use is no start either.
    assert learning_path(rows, ['Figma'], steps)['steps'][0]['skill'] == 'python'
    # With something to build on, the fastest step still goes first.
    assert learning_path(rows, ['SQL'], [('management', 'agile'), ('programming', 'python')])['steps'][0]['skill'] == 'agile'


def test_a_skill_waits_for_its_prerequisites_in_the_same_path():
    rows = jobs(['sql', 'pandas'], ['sql', 'pandas'], ['sql', 'pandas'], ['sql', 'python', 'excel'])
    order = [step['skill'] for step in learning_path(rows, ['sql'], [('libraries', 'pandas'), ('programming', 'python')])['steps']]
    assert order == ['python', 'pandas']
    # Already known prerequisites do not hold a step back.
    assert [step['skill'] for step in learning_path(rows, ['sql', 'python'], [('libraries', 'pandas')])['steps']] == ['pandas']


def test_only_gap_counts_postings_where_the_step_is_the_last_missing_skill():
    rows = jobs(['sql', 'powerbi'], ['sql', 'powerbi', 'excel'])
    step = learning_path(rows, ['sql'], [('analyst_tools', 'powerbi')])['steps'][0]
    assert step['unlocks'] == 1


def test_hours_come_from_the_main_course_when_it_states_a_sensible_length():
    assert step_hours('powerbi', {'hours': 6}) == (6, False)
    assert step_hours('powerbi', {'hours': COURSE_HOURS_CAP + 40}) == (estimated_hours('powerbi'), True)
    assert step_hours('powerbi', None) == (15, True)
    assert estimated_hours('some unknown skill') == 15
    assert estimated_hours('kubernetes') == 25
    path = learning_path(jobs(['sql', 'powerbi']), ['sql'], [('analyst_tools', 'powerbi')],
                         main_course=lambda skill: {'hours': 4})
    assert path['steps'][0]['hours'] == 4 and path['steps'][0]['hours_estimated'] is False


def test_endpoint_orders_the_plan_of_the_profession(client, monkeypatch):
    runtime = Runtime()
    runtime.instances = {'market': _FixedMarket(), 'llm': _LLMStub(), 'course_finder': _CourseStub()}
    service = RecommendationService(runtime)
    from api.dependencies import get_recommendation_service
    client.app.dependency_overrides[get_recommendation_service] = lambda: service
    monkeypatch.setattr(market_store, 'list_recent_vacancies', lambda profession, country, since: VACANCY_ROWS)
    monkeypatch.setattr(content_store, 'get_skill_courses', lambda skills, lang: {
        'powerbi': [{'title': 'paid', 'price_type': 'paid', 'hours': 2},
                    {'title': 'price not known', 'price_type': 'unknown', 'hours': 5}, {'title': 'free', 'price_type': 'free', 'hours': 7}]})
    try:
        response = client.post('/recommendation/learning-path', json={'profession': 'Data Analyst', 'skills': ['Python', 'SQL'], 'lang': 'ru'})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body['profession'] == 'Data Analyst' and body['total'] == 3 and body['ready_before'] == 1
        assert {step['skill'] for step in body['steps']} == {'powerbi', 'excel'}
        powerbi = next(step for step in body['steps'] if step['skill'] == 'powerbi')
        assert powerbi['hours'] == 7 and powerbi['hours_estimated'] is False  # the page shows the free course first
        unknown = client.post('/recommendation/learning-path', json={'profession': 'Astronaut', 'skills': []}).json()
        assert unknown['steps'] == []
        assert client.post('/recommendation/learning-path', json={'profession': 'Data Analyst', 'lang': 'de'}).status_code == 422
    finally:
        client.app.dependency_overrides.pop(get_recommendation_service, None)


def test_the_result_page_shows_the_same_prerequisites():
    import re
    from pathlib import Path

    from application.learning_path import PREREQUISITES
    source = (Path(__file__).parents[2] / 'frontend/src/data/prerequisites.js').read_text(encoding='utf-8')
    table = {skill: tuple(re.findall(r"'([^']+)'", needed)) for skill, needed in re.findall(r"^  '([^']+)': \[(.*)\],$", source, re.MULTILINE)}
    assert table == PREREQUISITES
