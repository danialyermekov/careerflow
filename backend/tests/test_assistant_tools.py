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
