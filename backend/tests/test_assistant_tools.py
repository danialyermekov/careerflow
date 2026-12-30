"""Assistant tools: live data for the model, and actions that only become proposals for the user."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

from application.assistant_tools import AssistantTools, declarations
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


def job(number, **fields):
    return {'title': 'Data Analyst', 'company': 'A', 'source': 'freehire', 'source_id': str(number), 'profession': 'Data Analyst',
            'skills': ['sql', 'excel', 'power bi'], 'location_country': 'KZ', 'location_city': 'astana'} | fields


def market(rows):
    return AssistantTools(RESULT, build_profiles(ROWS), None, 'ru', list_vacancies=lambda profession: [
        row for row in rows if profession in (None, row['profession'])])


def test_find_vacancies_filters_by_level_and_never_drops_unknown_levels_silently():
    assistant = market([job(1, seniority='Entry-level', salary_min=300000, salary_max=400000, salary_currency='KZT', salary_period='month'),
                        job(2, seniority='Mid-level'), job(3)])
    found = run(assistant, 'find_vacancies', profession='Data Analyst', city='astana', level='junior')
    assert [(item['source_id'], item['salary']) for item in found['closest']] == [('1', '300000-400000 KZT/mo')]
    assert found['open_vacancies'] == 1 and found['vacancies_by_level'] == {'junior': 1, 'middle': 1, 'not stated': 1}
    assert found['tell_the_user'][0].startswith('1 more vacancies do not state a level')
    assert run(assistant, 'find_vacancies', profession='Data Analyst')['closest'][1]['salary'] is None
    assert run(assistant, 'find_vacancies', profession='Data Analyst', level='guru')['levels']


def test_restricted_vacancies_are_counted_but_never_listed():
    found = run(market([job(1, source='hh', title='Secret title')]), 'find_vacancies', profession='Data Analyst')
    assert found['closest'] == [] and found['open_vacancies'] == 1 and '1 vacancies close to their skills' in found['tell_the_user'][0]
    assert 'Secret' not in json.dumps(found)
    far = market([job(1, source='hh', skills=['sql', 'a', 'b', 'c', 'd']), job(2, skills=['sql', 'a', 'b', 'c', 'd'])])
    further = run(far, 'find_vacancies', profession='Data Analyst')['further_from_the_user_skills']
    assert [(item['source_id'], item['missing_skills']) for item in further] == [('2', ['a', 'b', 'c', 'd'])]


def test_salary_stats_need_five_salaries():
    paid = [job(n, salary_min=100000 * n, salary_max=100000 * n, salary_currency='KZT', salary_period='month') for n in range(1, 6)]
    stats = run(market(paid), 'salary_stats', profession='Data Analyst', city='astana')
    assert stats['monthly_pay'][0]['median'] == 300000 and stats['city'] == 'astana' and 'note' not in stats
    few = run(market(paid[:4]), 'salary_stats', profession='Data Analyst')
    assert few['monthly_pay'] == [] and few['vacancies_with_salary'] == 4 and few['note'].startswith('Too little data')
    assert run(market(paid), 'salary_stats')['error']


def test_vacancies_by_city_compares_cities_and_describes_one():
    assistant = market([job(1), job(2), job(3, location_city='almaty'), job(4, location_city=None, is_remote=True),
                        job(6, location_city='moscow', location_country='RU'),
                        job(5, profession='Data Engineer')])
    cities = run(assistant, 'vacancies_by_city', profession='Data Analyst')
    assert [(item['city'], item['open_vacancies']) for item in cities['cities']] == [('astana', 2), ('almaty', 1)]
    assert cities['remote_abroad_or_no_city'] == 2
    city = run(assistant, 'vacancies_by_city', city='Астана')
    assert city['open_vacancies'] == 3 and city['by_profession'][0] == {'profession': 'Data Analyst', 'open_vacancies': 2}


def test_a_city_counts_developers_apart_from_the_rest_of_it():
    assistant = market([job(1, profession='QA Engineer', seniority='Entry-level'), job(2, profession='Backend Developer', seniority='Entry-level'),
                        job(3, profession='Frontend Developer', seniority='Entry-level'), job(4, profession='Backend Developer')])
    city = run(assistant, 'vacancies_by_city', city='astana', level='junior')
    assert city['open_vacancies'] == 3 and 'For programmers use developers' in city['note']
    assert city['developers'] == {'open_vacancies': 2, 'by_profession': {'Backend Developer': 1, 'Frontend Developer': 1}}
    assert 'developers' not in run(assistant, 'vacancies_by_city', city='astana', profession='QA Engineer')


def test_developers_are_professions_the_site_counts():
    from application.assistant_tools import DEVELOPERS
    from application.profession_names import PROFESSIONS
    assert set(DEVELOPERS) <= set(PROFESSIONS)


def test_a_profession_with_few_vacancies_has_openings_and_pay_but_no_skill_shares():
    paid = [job(n, profession='Mobile Developer', skills=['sql', 'dart'], is_remote=True, salary_min=500000, salary_max=500000,
                salary_currency='KZT', salary_period='month') for n in range(1, 6)]
    assistant = market(paid)
    found = run(assistant, 'find_vacancies', profession='Mobile Developer')
    assert found['open_vacancies'] == 5 and found['closest'][0]['work_format'] == 'remote'
    assert run(assistant, 'salary_stats', profession='Mobile Developer')['monthly_pay'][0]['median'] == 500000
    overview = run(assistant, 'profession_overview', profession='Mobile Developer')
    assert 'required_skills' not in overview and 'Too few vacancies' in overview['note']
    assert 'Mobile Developer' in run(assistant, 'market_overview')['too_few_vacancies_for_skill_shares']
    offered = {item['name']: item['parameters']['properties'].get('profession', {}).get('enum', []) for item in assistant.declarations()}
    assert 'Mobile Developer' in offered['find_vacancies'] and 'Mobile Developer' in offered['profession_overview']
    assert run(assistant, 'find_vacancies', profession='Astronaut')['error']
    assert AssistantTools(RESULT, None, None, 'ru').thin == []  # no live data: not the same as few vacancies


def test_work_formats_are_counted_for_a_profession_and_for_each_city():
    assistant = market([job(1, work_format='office'), job(2, work_format='remote', seniority='Entry-level'), job(3),
                        job(4, location_city='almaty', work_format='hybrid'), job(5, location_city=None, is_remote=True)])
    found = run(assistant, 'find_vacancies', profession='Data Analyst')
    assert found['vacancies_by_work_format'] == {'office': 1, 'hybrid': 1, 'remote': 2, 'not stated': 1}
    junior = run(assistant, 'find_vacancies', profession='Data Analyst', city='astana', level='junior')
    assert junior['vacancies_by_work_format'] == {'remote': 1}  # of the vacancies counted in open_vacancies
    compared = run(assistant, 'vacancies_by_city', profession='Data Analyst')['cities']
    assert {item['city']: item['vacancies_by_work_format'] for item in compared} == {
        'astana': {'office': 1, 'remote': 1, 'not stated': 1}, 'almaty': {'hybrid': 1}}
    assert run(assistant, 'vacancies_by_city', city='almaty')['vacancies_by_work_format'] == {'hybrid': 1}


def test_a_city_without_vacancies_also_tells_the_country_total():
    assistant = market([job(1, location_city='almaty', work_format='remote', seniority='Entry-level'), job(2, location_city='almaty')])
    for name in ('find_vacancies', 'vacancies_by_city', 'salary_stats'):
        empty = run(assistant, name, profession='Data Analyst', city='astana')
        assert empty['open_vacancies'] == 0
        assert empty['whole_country'] == {'open_vacancies': 2, 'vacancies_by_work_format': {'remote': 1, 'not stated': 1}}
    junior = run(assistant, 'find_vacancies', profession='Data Analyst', city='astana', level='junior')
    assert junior['whole_country'] == {'open_vacancies': 1, 'vacancies_by_work_format': {'remote': 1}}
    assert 'whole_country' not in run(assistant, 'find_vacancies', profession='Data Analyst', city='almaty')


def test_the_country_given_as_a_city_means_no_city():
    found = run(market([job(1), job(2, location_city=None, is_remote=True)]), 'find_vacancies', profession='Data Analyst', city='Kazakhstan')
    assert found['country'] == 'Kazakhstan' and found['open_vacancies'] == 2 and 'city' not in found


def test_the_city_argument_names_no_city_the_model_could_copy():
    for country in ('KZ', 'RU'):
        cities = [item['parameters']['properties']['city']['description'].lower() for item in declarations(['Data Analyst'], country=country)
                  if 'city' in item['parameters']['properties']]
        assert len(cities) == 3 and not any(name in text for text in cities for name in ('astana', 'almaty', 'moscow', 'kazan"'))


def test_the_model_is_told_it_has_no_history():
    from infrastructure.llm import LLMService
    assert 'no figures for earlier periods' in LLMService().system_prompt


def test_a_posting_with_a_city_and_no_country_counts_in_its_city():
    rows = [job(n, location_city='almaty', location_country=None if n < 3 else 'KZ', salary_min=100000 * n, salary_max=100000 * n,
                salary_currency='KZT', salary_period='month') for n in range(1, 6)]
    assistant = market([*rows, job(9, location_city='moscow', location_country=None)])
    compared = run(assistant, 'vacancies_by_city', profession='Data Analyst')
    assert [(item['city'], item['open_vacancies']) for item in compared['cities']] == [('almaty', 5)]
    assert compared['cities'][0]['monthly_pay'] == run(assistant, 'salary_stats', profession='Data Analyst', city='almaty')['monthly_pay'] != []
    assert compared['remote_abroad_or_no_city'] == 1


def test_shares_reach_the_model_as_whole_percent():
    profiles = build_profiles([{'profession': 'Data Analyst', 'skills': ['sql', *(['python'] if n < 37 else [])]} for n in range(60)])
    assistant = AssistantTools(RESULT, profiles, None, 'ru')
    overview = run(assistant, 'profession_overview', profession='Data Analyst')
    assert {item['skill']: item['percent_of_vacancies'] for item in overview['required_skills']} == {'sql': 100, 'python': 62}
    assert run(assistant, 'skill_demand', skill='python')['required_by'][0]['percent_of_vacancies'] == 62
    assert isinstance(overview['skill_fit_percent'], int)


def test_an_unrecognized_city_is_an_error_not_zero_vacancies():
    for name in ('find_vacancies', 'salary_stats', 'vacancies_by_city'):
        assert 'not recognized' in run(market([job(1)]), name, profession='Data Analyst', city='Экибастузе')['error']
    known = run(market([job(1)]), 'find_vacancies', profession='Data Analyst', city='Экибастуз')
    assert known['open_vacancies'] == 0 and known['city'] == 'ekibastuz'


def test_market_overview_puts_the_largest_profession_first():
    profiles = build_profiles([*ROWS, {'profession': 'Data Engineer', 'skills': ['sql']}])
    overview = run(AssistantTools(RESULT, profiles, None, 'ru'), 'market_overview')
    assert [item['profession'] for item in overview['professions']] == ['Data Engineer', 'Data Analyst']


def test_every_declared_tool_and_argument_is_accepted():
    from application import assistant_tools
    declared = {item['name']: set(item['parameters']['properties']) for item in tools(tracker=FakeTracker()).declarations()}
    assert declared == assistant_tools._PARAMETERS


class StubbornRounds:
    """A provider that sends calls even with tools off, as Gemini did in the evaluation (CF-073)."""

    def __init__(self, script):
        self.script, self.allowed, self.results, self.calls = script, [], [], []

    def round(self, allow_tools):
        self.allowed.append(allow_tools)
        text, wants_tool = self.script.pop(0)
        self.calls = [llm_agent.Call('1', 'skill_demand', {'skill': 'sql'})] if wants_tool else []
        if text:
            yield {'type': 'text', 'content': text}

    def add_results(self, calls, results):
        self.results.append(results)


def test_a_call_sent_while_tools_are_off_never_runs():
    rounds = StubbornRounds([('', True), ('', True), ('Answer', False)])
    events = list(llm_agent.run(rounds, tools(), 1))
    assert [event['type'] for event in events] == ['tool', 'text']  # one tool ran, the refused one did not
    assert rounds.allowed == [True, False, False] and 'answer now' in rounds.results[1][0]


def test_a_model_that_keeps_calling_is_stopped():
    rounds = StubbornRounds([('', True)] * 9)
    assert [event['type'] for event in llm_agent.run(rounds, tools(), 1)] == ['tool']
    assert len(rounds.allowed) == 3


def test_text_sent_with_a_refused_call_is_the_answer():
    rounds = StubbornRounds([('', True), ('Answer', True)])
    assert [event['type'] for event in llm_agent.run(rounds, tools(), 1)] == ['tool', 'text']
    assert len(rounds.allowed) == 2
