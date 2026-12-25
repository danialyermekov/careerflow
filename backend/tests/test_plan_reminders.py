from datetime import datetime, timedelta, timezone

import httpx

from application import plan_reminders
from application.telegram_bot import plan_reminder_message
from infrastructure import account_store
from ingestion import telegram_digest, telegram_reminders
from conftest import TEST_PROFILE
from test_public_beta import A, identities  # noqa: F401  (fixture)

MONDAY = datetime(2026, 12, 21, 6, 41, tzinfo=timezone.utc)  # 11:41 in Almaty
TUESDAY = MONDAY + timedelta(days=1)
ROWS = [{'skills': ['sql', 'excel', 'tableau', 'python']}] * 3 + [{'skills': ['sql', 'python', 'pandas', 'numpy']}]


def plan(**changes):
    base = {'user_id': 'u1', 'session_id': 's1', 'profession': 'Data Analyst', 'country': 'KZ', 'skills': ['SQL', 'Excel'],
            'steps': [{'category': 'programming', 'skill': 'python', 'is_done': False},
                      {'category': 'analyst_tools', 'skill': 'tableau', 'is_done': False},
                      {'category': 'analyst_tools', 'skill': 'powerbi', 'is_done': True}],
            'priority': [], 'weekly_hours': 5, 'reminded_at': None}
    return {**base, **changes}


def test_plans_are_due_on_mondays_once_a_week_while_a_step_is_open():
    assert plan_reminders.due(plan(), MONDAY)
    assert not plan_reminders.due(plan(), TUESDAY)
    assert not plan_reminders.due(plan(reminded_at=MONDAY.isoformat()), MONDAY + timedelta(hours=2))
    assert plan_reminders.due(plan(reminded_at=(MONDAY - timedelta(days=7)).isoformat()), MONDAY)
    done = [{**step, 'is_done': True} for step in plan()['steps']]
    assert not plan_reminders.due(plan(steps=done), MONDAY)


def test_the_next_step_follows_the_path_unless_a_skill_was_asked_first():
    progress = plan_reminders.next_step(plan(), ROWS)
    assert progress['step']['skill'] == 'tableau' and progress['step']['gain'] == 3
    assert (progress['done'], progress['total']) == (1, 3)
    assert plan_reminders.next_step(plan(priority=['Python']), ROWS)['step']['skill'] == 'python'


def test_the_message_names_the_step_its_hours_and_the_pace_in_the_reader_language():
    progress = plan_reminders.next_step(plan(), ROWS)
    message = plan_reminder_message(7, plan(), progress, 'ru', 'https://careerflow.live')
    assert 'Аналитик данных' in message['text'] and 'Tableau' in message['text'] and 'больше на 3' in message['text']
    assert '1 из 3' in message['text'] and 'При 5 ч в неделю' in message['text']
    assert message['reply_markup']['inline_keyboard'][0][0]['url'] == 'https://careerflow.live/ru#results/s1'
    assert 'в неделю' not in plan_reminder_message(7, plan(), {**progress, 'weekly_hours': None}, 'ru', '')['text']


def test_send_plan_reminders_marks_what_was_sent_and_unlinks_blocked_chats():
    sent, marked, unlinked, asked = [], [], [], []

    def handler(request):
        chat = int(request.read().decode().split('"chat_id":')[1].split(',')[0])
        sent.append(chat)
        return httpx.Response({1: 200, 2: 403}[chat], json={})

    telegram = telegram_digest.Telegram('t', httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda _: None)
    links = [{'user_id': 'u1', 'chat_id': 1, 'lang': 'en'}, {'user_id': 'u2', 'chat_id': 2, 'lang': 'kk'},
             {'user_id': 'u3', 'chat_id': 3, 'lang': 'ru'}]
    plans = [plan(), plan(user_id='u2', session_id='s2'), plan(user_id='u3', session_id='s3', reminded_at=MONDAY.isoformat())]

    def vacancies(profession, country):
        asked.append((profession, country))
        return ROWS
    counts = telegram_reminders.send_plan_reminders(telegram, links, lambda users: plans, vacancies,
                                                    lambda session, at: marked.append(session), unlinked.append,
                                                    MONDAY, 'https://careerflow.live', sleep=lambda _: None)
    assert counts == {'sent': 1, 'unlinked': 1, 'failed': 0}
    assert sent == [1, 2] and marked == ['s1'] and unlinked == [2] and asked == [('Data Analyst', 'KZ')]
    nothing = telegram_reminders.send_plan_reminders(telegram, links, lambda users: plans, vacancies, marked.append,
                                                     unlinked.append, TUESDAY, '', sleep=lambda _: None)
    assert nothing['sent'] == 0 and sent == [1, 2]


def test_weekly_plans_come_from_the_latest_analysis_that_asks_for_them(client, identities):  # noqa: F811
    a, _ = identities
    session = client.post("/recommend", json=TEST_PROFILE, headers=a).json()
    profession = session['top_profession']
    progress = {'doneSkills': [], 'categoryOrder': [], 'skillOrders': {}, 'selectedProfession': profession}
    assert client.put(f"/recommendation/{session['session_id']}/progress", json=progress, headers=a).status_code == 200
    assert account_store.list_weekly_plans([A]) == []
    response = client.put(f"/recommendation/{session['session_id']}/progress",
                          json={**progress, 'weeklyHours': 5, 'remindWeekly': True, 'priority': ['sql']}, headers=a)
    assert response.json()['progress']['remindWeekly'] is True
    [found] = account_store.list_weekly_plans([A])
    assert found['session_id'] == session['session_id'] and found['profession'] == profession
    assert found['weekly_hours'] == 5 and found['priority'] == ['sql'] and found['steps']
    account_store.mark_plan_reminded(session['session_id'], MONDAY)
    # Saving progress from the page keeps the time of the last reminder.
    client.put(f"/recommendation/{session['session_id']}/progress",
               json={**progress, 'weeklyHours': 3, 'remindWeekly': True}, headers=a)
    [found] = account_store.list_weekly_plans([A])
    assert found['reminded_at'] == MONDAY.isoformat() and found['weekly_hours'] == 3


def test_weekly_plan_follows_the_picked_profession_its_order_and_what_is_done():
    plan = {'databases': {'sql': {}, 'postgresql': {}}, 'libraries': {'pandas': {}}, 'cloud': {'aws': {}}}
    result = {'top_profession': 'Data Analyst', 'roadmap_with_courses': {'cloud': {'gcp': {}}},
              'roadmaps_by_profession': {'Data Engineer': {'roadmap_with_courses': plan}}}
    progress = {'doneSkills': ['libraries::pandas'], 'categoryOrder': ['libraries', 'databases', 'cloud'],
                'skillOrders': {'databases': ['postgresql', 'sql']}}
    steps = account_store._plan_steps(result, 'Data Engineer', progress)
    assert [(step['skill'], step['is_done']) for step in steps] == [('pandas', True), ('postgresql', False), ('sql', False), ('aws', False)]
    assert [step['skill'] for step in account_store._plan_steps(result, 'Data Analyst', {})] == ['gcp']
    assert account_store._plan_steps(result, 'QA Engineer', {}) == []


def test_a_client_that_omits_plan_settings_keeps_them(client, identities):  # noqa: F811
    a, _ = identities
    session = client.post("/recommend", json=TEST_PROFILE, headers=a).json()['session_id']
    url = f'/recommendation/{session}/progress'
    base = {'doneSkills': [], 'categoryOrder': [], 'skillOrders': {}}
    client.put(url, json={**base, 'weeklyHours': 5, 'remindWeekly': True, 'priority': ['sql']}, headers=a)
    # The CLI sends only the steps it knows about.
    saved = client.put(url, json={**base, 'doneSkills': ['programming::python']}, headers=a).json()['progress']
    assert (saved['weeklyHours'], saved['remindWeekly'], saved['priority']) == (5, True, ['sql'])
    assert saved['doneSkills'] == ['programming::python']
    # The page sends every field, so it can still clear them.
    cleared = client.put(url, json={**base, 'weeklyHours': None, 'remindWeekly': False, 'priority': []}, headers=a).json()['progress']
    assert (cleared['weeklyHours'], cleared['remindWeekly'], cleared['priority']) == (None, False, [])


def test_a_reminder_turned_off_does_not_come_back_with_an_older_plan(client, identities):  # noqa: F811
    a, _ = identities
    older, newer = (client.post('/recommend', json=TEST_PROFILE, headers=a).json()['session_id'] for _ in range(2))
    progress = {'doneSkills': [], 'categoryOrder': [], 'skillOrders': {}}
    for session in (older, newer):
        client.put(f'/recommendation/{session}/progress', json={**progress, 'remindWeekly': True}, headers=a)
    assert [plan['session_id'] for plan in account_store.list_weekly_plans([A])] == [newer]
    client.put(f'/recommendation/{newer}/progress', json={**progress, 'remindWeekly': False}, headers=a)
    assert account_store.list_weekly_plans([A]) == []
    # Progress in a plan that never asked for a reminder says nothing about the others.
    client.put(f'/recommendation/{older}/progress', json={**progress, 'remindWeekly': True}, headers=a)
    client.put(f'/recommendation/{newer}/progress', json={**progress, 'doneSkills': ['databases::sql'], 'remindWeekly': False}, headers=a)
    assert [plan['session_id'] for plan in account_store.list_weekly_plans([A])] == [older]
