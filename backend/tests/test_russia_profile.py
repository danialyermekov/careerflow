"""A result calculated for Russia's market: its profiles, vacancies, plan and assistant come from that market."""
from application import assistant_context
from application.assistant_tools import AssistantTools
from application.market_profiles import build_profiles
from application.runtime import Runtime
from infrastructure import account_store, market_store
from test_public_beta import A, identities  # noqa: F401

RU_ROWS = [{'profession': 'Backend Developer', 'skills': ['go', 'postgresql'], 'location_country': 'RU', 'location_city': 'moscow'}] * 30 \
    + [{'profession': 'Data Analyst', 'skills': ['sql', 'excel'], 'location_country': 'RU'}] * 25
KZ_ROWS = [{'profession': 'Backend Developer', 'skills': ['java', 'spring'], 'location_country': 'KZ'}] * 30 \
    + [{'profession': 'Data Analyst', 'skills': ['sql', 'excel'], 'location_country': 'KZ'}] * 25


def _rows(profession, country):
    rows = RU_ROWS if country == 'RU' else KZ_ROWS
    return [row for row in rows if profession in (None, row['profession'])]


def test_each_market_has_its_own_profiles_read_once():
    runtime, read = Runtime(), []

    def postings(profession, country):
        read.append(country)
        return _rows(profession, country)
    runtime.open_postings = postings
    assert 'go' in runtime.profiles('RU').get()['Backend Developer'].shares
    runtime.profiles('RU').get()
    assert read == ['RU'] and runtime.profiles('RU') is runtime.profiles('RU')
    assert runtime.instances.keys() == {'market:RU'}  # Kazakhstan's are not touched


def test_a_russian_profile_is_ranked_and_planned_by_russian_vacancies(client, mocked_services, monkeypatch):
    runtime = client.app.state.runtime
    monkeypatch.setattr(mocked_services, 'find_courses', lambda skill, lang: [], raising=False)
    monkeypatch.setattr(runtime, 'open_postings', _rows)
    answer = client.post('/recommend', json={'skills': ['Go'], 'country': 'ru'})
    assert answer.status_code == 200, answer.text
    result = answer.json()
    assert result['_formData']['country'] == 'RU' and result['top_profession'] == 'Backend Developer'
    assert 'postgresql' in str(result['roadmap_with_courses'])
    path = client.post('/recommendation/learning-path', json={'profession': 'Backend Developer', 'skills': ['Go'], 'country': 'RU'}).json()
    assert [step['skill'] for step in path['steps']] == ['postgresql']
    impact = client.post('/recommendation/progress-impact', json={'profession': 'Backend Developer', 'skills': ['Go'],
                                                                  'done_skills': ['PostgreSQL'], 'country': 'RU'}).json()
    assert impact['key_skills_after'] == 2 and impact['ready_vacancies_after'] == 30


def test_an_unknown_market_is_refused(client):
    assert client.post('/recommend', json={'skills': ['Go'], 'country': 'US'}).status_code == 422


def test_matches_of_the_russian_market_name_why_they_are_open(client, monkeypatch):
    from api.routes import vacancies
    job = {'title': 'Go', 'url': 'https://hh.ru/vacancy/1', 'source': 'hh', 'worldwide': False, 'is_remote': True, 'skills': ['go', 'sql']}
    rows = [{**job, 'location_country': 'RU'}, {**job, 'eligible_countries': ['RU']}]
    monkeypatch.setattr(vacancies, 'open_postings', lambda profession, country: rows if country == 'RU' else [])
    answer = client.post('/vacancies/matches', json={'profession': 'Backend Developer', 'skills': ['Go'], 'country': 'RU'})
    assert answer.status_code == 200, answer.text
    assert {item['eligibility'] for item in answer.json()['ready']} == {'ru', 'ru_listed'}
    assert answer.json()['breakdown']['place'] == {'country': 1, 'remote': 1}
    assert client.post('/vacancies/matches', json={'profession': 'Backend Developer', 'skills': ['Go']}).json()['total'] == 0


def test_the_assistant_looks_at_the_market_of_the_result(monkeypatch):
    asked = []
    monkeypatch.setattr(market_store, 'list_recent_vacancies', lambda profession, country, since: asked.append(country) or _rows(profession, country))
    result = {'top_profession': 'Backend Developer', '_formData': {'skills': ['Go'], 'country': 'RU'}}
    text = assistant_context.market_context(result)
    assert 'candidates in Russia' in text and 'hh.ru' in text and 'postgresql' in text
    tools = AssistantTools(result, build_profiles(RU_ROWS), None, 'ru')
    found = tools.find_vacancies('Backend Developer', city='Москва')
    assert found['open_vacancies'] == 30 and asked == ['RU', 'RU']
    assert 'Russia' in str(tools.declarations()) and 'Kazakhstan' not in str(tools.declarations())
    assert assistant_context.result_country({'_formData': {'skills': []}}) == 'KZ'


def test_the_saved_market_comes_back_with_the_latest_profile_and_the_weekly_plan(client, identities, mocked_services, monkeypatch):  # noqa: F811
    signed_in, _ = identities
    monkeypatch.setattr(client.app.state.runtime, 'open_postings', _rows)
    monkeypatch.setattr(mocked_services, 'find_courses', lambda skill, lang: [], raising=False)
    session = client.post('/recommend', json={'skills': ['Go'], 'country': 'RU'}, headers=signed_in).json()['session_id']
    assert account_store.latest_profile(A)['country'] == 'RU'
    client.put(f'/recommendation/{session}/progress', json={'remindWeekly': True}, headers=signed_in)
    [plan] = account_store.list_weekly_plans([A])
    assert plan['country'] == 'RU'
    assert client.get('/account/weekly', headers=signed_in).json()['country'] == 'RU'
