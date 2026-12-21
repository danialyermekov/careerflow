"""Assistant tools: live data for the model, and actions that only become proposals for the user."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

from application.assistant_tools import AssistantTools
from application.market_profiles import build_profiles
from infrastructure import llm_agent

ROWS = ([{'profession': 'Data Analyst', 'skills': ['sql', 'excel', 'power bi']}] * 30
        + [{'profession': 'Data Engineer', 'skills': ['sql', 'python', 'airflow']}] * 30)
RESULT = {'user_skills_ranked': [{'skill': 'SQL'}, {'skill': 'Excel'}], 'final_scores': {'Data Analyst': 0.7}}
JOBS = [{'title': 'Junior Data Analyst ' + 'x' * 300, 'company': 'Kaspi', 'url': 'https://jobs/1', 'skills': ['sql', 'excel', 'power bi']}]


def tools(**kwargs):
    finder = Mock()
    finder.find_courses.return_value = [{'title': f'SQL {n}', 'platform': 'Stepik', 'course_url': 'https://c', 'rating': 4.8,
                                         'description': 'long'} for n in range(5)]
    return AssistantTools(RESULT, build_profiles(ROWS), finder, 'ru', list_vacancies=lambda profession: JOBS, **kwargs)


def run(assistant, name, **arguments):
    return json.loads(assistant.run(name, arguments))


def test_read_tools_return_live_data_about_the_user():
    assistant = tools()
    overview = run(assistant, 'profession_overview', profession='Data Analyst')
    assert overview['open_vacancies_30_days'] == 30
    assert {item['skill']: item['user_has'] for item in overview['required_skills']} == {'sql': True, 'excel': True, 'power bi': False}
    demand = run(assistant, 'skill_demand', skill='SQL')
    assert demand['user_has'] and {row['profession'] for row in demand['required_by']} == {'Data Analyst', 'Data Engineer'}
    jobs = run(assistant, 'find_vacancies', profession='Data Analyst')
    assert jobs['closest'][0]['missing_skills'] == ['power bi'] and len(jobs['closest'][0]['title']) == 120
    courses = run(assistant, 'find_courses', skill='sql')
    assert len(courses['courses']) == 3 and 'description' not in courses['courses'][0]
    assert assistant.take_actions() == []


def test_unknown_input_becomes_a_readable_error_not_an_exception():
    assistant = tools()
    assert 'professions' in run(assistant, 'find_vacancies', profession='Astronaut')
    assert run(assistant, 'drop_database')['error']
    assistant.course_finder.find_courses.side_effect = RuntimeError('boom')
    assert 'failed' in run(assistant, 'find_courses', skill='sql')['error']


def test_actions_are_validated_proposals_and_never_run():
    assistant = tools()
    assert run(assistant, 'propose_action', action='delete_account')['error']
    assert run(assistant, 'propose_action', action='open_profession')['error']
    assert run(assistant, 'propose_action', action='mark_skills_done', skills=[])['error']
    assert run(assistant, 'propose_action', action='open_profession', profession='Data Engineer')['status'].startswith('not done yet')
    assert run(assistant, 'propose_action', action='mark_skills_done', skills=['Power BI', 'power bi'])['status'].startswith('not done yet')
    assert assistant.take_actions() == [{'action': 'open_profession', 'profession': 'Data Engineer'},
                                        {'action': 'mark_skills_done', 'skills': ['powerbi']}]
    assert assistant.take_actions() == []


class FakeRounds:
    def __init__(self, plan):
        self.plan, self.allowed, self.results = list(plan), [], []
        self.calls: list = []

    def round(self, allow_tools):
        self.allowed.append(allow_tools)
        self.calls = self.plan.pop(0) if allow_tools and self.plan else []
        yield {'type': 'text', 'content': 'answer' if not self.calls else ''}

    def add_results(self, calls, results):
        self.results.append(results)


def test_loop_runs_tools_reports_them_and_caps_rounds():
    call = llm_agent.Call('1', 'propose_action', {'action': 'compare_professions'})
    rounds = FakeRounds([[call]] * 5)
    events = list(llm_agent.run(rounds, tools(), max_steps=2))
    assert rounds.allowed == [True, True, False]
    assert [event['type'] for event in events if event['type'] != 'text'] == ['tool', 'action', 'tool']
    assert json.loads(rounds.results[1][0]) == {'status': 'already proposed'}


def test_user_key_has_no_step_cap_but_a_loop_guard():
    rounds = FakeRounds([[llm_agent.Call('1', 'skill_demand', {'skill': 'sql'})]] * 50)
    list(llm_agent.run(rounds, tools(), max_steps=None))
    assert rounds.allowed.count(True) == llm_agent.GUARD_STEPS and rounds.allowed[-1] is False


def test_claude_rounds_send_tool_results_back():
    block = SimpleNamespace(type='tool_use', id='t1', name='skill_demand', input={'skill': 'sql'})
    finals = [SimpleNamespace(content=[block]), SimpleNamespace(content=[SimpleNamespace(type='text', text='SQL')])]
    streams = []

    def stream(**request):
        streams.append({**request, 'messages': list(request['messages'])})
        events = [SimpleNamespace(type='content_block_delta', delta=SimpleNamespace(type='text_delta', text='SQL'))]
        context = Mock()
        context.__enter__ = Mock(return_value=SimpleNamespace(__iter__=None, get_final_message=lambda: finals[len(streams) - 1]))
        context.__enter__.return_value = Mock(__iter__=Mock(return_value=iter(events)), get_final_message=Mock(return_value=finals[len(streams) - 1]))
        context.__exit__ = Mock(return_value=False)
        return context

    client = SimpleNamespace(messages=SimpleNamespace(stream=stream))
    rounds = llm_agent.ClaudeRounds(client, {'model': 'm', 'messages': [{'role': 'user', 'content': 'q'}]}, tools())
    text, actions = llm_agent.collect(llm_agent.run(rounds, tools(), max_steps=None))
    assert text == 'SQLSQL' and actions == []
    assert streams[0]['tool_choice'] == {'type': 'auto'} and streams[0]['tools'][0]['input_schema']['type'] == 'object'
    assert streams[1]['messages'][-1]['content'][0]['tool_use_id'] == 't1'


class FakeTracker:
    def __init__(self):
        self.items = [
            {'id': 'a1', 'source': 'himalayas', 'source_id': 'v1', 'title': 'Data Analyst', 'company': 'Kaspi',
             'skills': ['sql', 'tableau'], 'status': 'rejected', 'reason': 'skills', 'note': 'private note',
             'applied_at': '2026-12-10T09:00:00+00:00', 'history': [{'status': 'applied'}, {'status': 'rejected'}]},
            {'id': 'a2', 'source': None, 'source_id': None, 'title': 'BI Analyst', 'company': 'Halyk', 'skills': [],
             'status': 'applied', 'reason': None, 'applied_at': '2026-12-12T09:00:00+00:00', 'history': [{'status': 'applied'}]},
        ]
        self.vacancies = {('himalayas', 'v2'): {'title': 'Junior Analyst', 'company': 'Acme'},
                          ('himalayas', 'v1'): {'title': 'Data Analyst', 'company': 'Kaspi'}}

    def applications(self):
        return self.items

    def profile_skills(self):
        return ['SQL', 'Excel']

    def vacancy(self, source, source_id):
        return self.vacancies.get((source, source_id))


def test_tracker_tools_exist_only_for_a_signed_in_user():
    guest, user = tools(), tools(tracker=FakeTracker())
    guest_names = {item['name'] for item in guest.declarations()}
    assert 'my_applications' not in guest_names
    assert run(guest, 'my_applications')['error']
    assert 'track_application' not in next(item for item in guest.declarations() if item['name'] == 'propose_action')['parameters']['properties']['action']['enum']
    assert run(guest, 'propose_action', action='track_application', source='himalayas', source_id='v2')['error']
    assert 'my_applications' in {item['name'] for item in user.declarations()}


def test_my_applications_reads_the_tracker_without_notes():
    data = run(tools(tracker=FakeTracker()), 'my_applications')
    assert data['summary']['total'] == 2 and data['summary']['by_status']['rejected'] == 1
    assert data['summary']['missing_in_rejections'] == [{'skill': 'tableau', 'rejections': 1}]
    assert data['applications'][0] == {'id': 'a1', 'title': 'Data Analyst', 'company': 'Kaspi', 'status': 'rejected',
                                       'reason': 'skills', 'applied': '2026-12-10'}
    assert 'private note' not in json.dumps(data)


def test_tracker_actions_are_checked_against_the_users_data():
    assistant = tools(tracker=FakeTracker())
    assert run(assistant, 'propose_action', action='track_application', source='himalayas')['error']
    assert run(assistant, 'propose_action', action='track_application', source='himalayas', source_id='gone')['error']
    assert run(assistant, 'propose_action', action='track_application', source='himalayas', source_id='v1')['status'].startswith('already in')
    assert run(assistant, 'propose_action', action='update_application', application_id='someone-elses', status='offer')['error']
    assert run(assistant, 'propose_action', action='update_application', application_id='a2', status='hired')['error']
    assert run(assistant, 'propose_action', action='update_application', application_id='a2', reason='skills')['error']
    assert run(assistant, 'propose_action', action='update_application', application_id='a2')['error']
    assert run(assistant, 'propose_action', action='track_application', source='himalayas', source_id='v2')['status'].startswith('not done yet')
    assert run(assistant, 'propose_action', action='update_application', application_id='a2', status='rejected',
               reason='experience', note='asked for 3 years')['status'].startswith('not done yet')
    assert run(assistant, 'propose_action', action='update_application', application_id='a1', note='follow up next week')['status'].startswith('not done yet')
    assert assistant.take_actions() == [
        {'action': 'track_application', 'source': 'himalayas', 'source_id': 'v2', 'title': 'Junior Analyst', 'company': 'Acme'},
        {'action': 'update_application', 'application_id': 'a2', 'title': 'BI Analyst', 'company': 'Halyk',
         'status': 'rejected', 'reason': 'experience', 'note': 'asked for 3 years'},
        {'action': 'update_application', 'application_id': 'a1', 'title': 'Data Analyst', 'company': 'Kaspi',
         'note': 'follow up next week'}]


def test_plan_actions_are_validated():
    assistant = tools()
    assert run(assistant, 'propose_action', action='prioritize_skills')['error']
    assert run(assistant, 'propose_action', action='set_course_filters')['error']
    assert run(assistant, 'propose_action', action='set_course_filters', price='cheap')['allowed'] == {'price': ['all', 'free', 'paid']}
    assert run(assistant, 'propose_action', action='add_skills', skills=['SQL'])['error'] == 'the user already has these skills'
    for arguments in ({'action': 'prioritize_skills', 'skills': ['Tableau']},
                      {'action': 'set_course_filters', 'price': 'free', 'language': 'RU'},
                      {'action': 'add_skills', 'skills': ['Docker', 'sql']}):
        assert run(assistant, 'propose_action', **arguments)['status'].startswith('not done yet')
    assert assistant.take_actions() == [{'action': 'prioritize_skills', 'skills': ['tableau']},
                                        {'action': 'set_course_filters', 'filters': {'price': 'free', 'language': 'ru'}},
                                        {'action': 'add_skills', 'skills': ['docker']}]


def test_vacancies_carry_their_id_for_the_tracker():
    rows = [{**JOBS[0], 'source': 'himalayas', 'source_id': 'v9'}]
    assistant = AssistantTools(RESULT, build_profiles(ROWS), None, 'en', list_vacancies=lambda profession: rows)
    job = run(assistant, 'find_vacancies', profession='Data Analyst')['closest'][0]
    assert (job['source'], job['source_id']) == ('himalayas', 'v9')


def test_find_vacancies_filters_by_city_and_returns_location():
    rows = [
        {**JOBS[0], 'title': 'Astana Analyst', 'source': 'freehire', 'source_id': '1', 'location_city': 'astana', 'work_format': 'office'},
        {**JOBS[0], 'title': 'Almaty Analyst', 'source': 'freehire', 'source_id': '2', 'location_city': 'almaty', 'work_format': 'hybrid'},
    ]
    assistant = AssistantTools(RESULT, build_profiles(ROWS), None, 'ru', list_vacancies=lambda profession: rows)
    astana = run(assistant, 'find_vacancies', profession='Data Analyst', city='Астана')
    assert astana['city'] == 'astana'
    assert astana['open_vacancies'] == 1
    assert len(astana['closest']) == 1
    assert astana['closest'][0]['title'] == 'Astana Analyst'
    assert astana['closest'][0]['city'] == 'astana'
    assert astana['closest'][0]['work_format'] == 'office'
    empty = run(assistant, 'find_vacancies', profession='Data Analyst', city='Shymkent')
    assert empty['city'] == 'shymkent' and empty['open_vacancies'] == 0 and empty['closest'] == []
