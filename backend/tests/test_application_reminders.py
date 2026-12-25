"""Telegram reminders about applications: linking a chat to an account, when to ask, and answering by button."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from pydantic import SecretStr

from api import auth
from api.routes import telegram as route
from application.application_reminders import PER_RUN, due
from application.telegram_bot import Store, handle_update, link_code_hash, reminder_message, webhook_secret
from infrastructure import application_store, database, telegram_store
from ingestion import telegram_digest, telegram_reminders
from test_public_beta import A, B

TOKEN = '123:test-token'
NOW = datetime(2026, 12, 21, 6, tzinfo=timezone.utc)
HOOK = {'X-Telegram-Bot-Api-Secret-Token': webhook_secret(TOKEN)}


@pytest.fixture(autouse=True)
def answered(monkeypatch):
    """Pressed buttons are answered by a request to Telegram: the tests must not send it."""
    calls = []
    monkeypatch.setattr(route, 'answer_callback', lambda token, callback_id: calls.append((token, callback_id)))
    return calls


def application(id='a1', status='applied', days=8, reminded=None, history=None):
    at = (NOW - timedelta(days=days)).isoformat()
    return {'id': id, 'title': 'Data Analyst', 'company': 'Kaspi', 'status': status, 'applied_at': at,
            'history': history if history is not None else [{'status': status, 'at': at}], 'reminded_at': reminded}


def test_a_week_without_an_update_is_asked_about_once_per_status():
    assert [item['id'] for item in due([application(days=8)], NOW)] == ['a1']
    assert due([application(days=6)], NOW) == []
    assert due([application(status='rejected', days=30), application(status='offer', days=30)], NOW) == []
    assert due([application(days=8, reminded=NOW - timedelta(hours=1))], NOW) == []
    # An interview after the reminder starts a new week.
    interview = application(status='interview', reminded=NOW - timedelta(days=20), history=[
        {'status': 'applied', 'at': (NOW - timedelta(days=21)).isoformat()},
        {'status': 'interview', 'at': (NOW - timedelta(days=9)).isoformat()}])
    assert [item['id'] for item in due([interview], NOW)] == ['a1']
    many = [application(id=str(index), days=8 + index) for index in range(PER_RUN + 2)]
    assert [item['id'] for item in due(many, NOW)] == [str(index) for index in range(PER_RUN + 1, 1, -1)][:PER_RUN]


def test_reminder_offers_the_next_statuses_and_escapes_the_title():
    message = reminder_message(42, {**application(), 'title': '<Lead>'}, 'en')
    assert '&lt;Lead&gt;' in message['text'] and message['parse_mode'] == 'HTML'
    assert [row[0]['callback_data'] for row in message['reply_markup']['inline_keyboard']] == [
        'app:a1:interview', 'app:a1:rejected', 'app:a1:no_response', 'app:a1:wait']
    interview = reminder_message(42, application(status='interview'), 'ru')
    assert [row[0]['callback_data'].rsplit(':', 1)[1] for row in interview['reply_markup']['inline_keyboard']] == ['offer', 'rejected', 'wait']


def bot_store():
    calls = []
    def answer(chat, application_id, status):
        calls.append(('application', chat, application_id, status))
        return {'id': application_id, 'title': 'Data <Analyst>'} if application_id == 'mine' else None
    store = Store(save=lambda *args: None, delete=lambda chat: False,
                  link=lambda code_hash, chat, lang: calls.append(('link', code_hash, chat, lang)) or code_hash == link_code_hash('good'),
                  unlink=lambda chat: calls.append(('unlink', chat)) or True, application=answer, origin='https://site')
    return calls, store


def press(data, chat_type='private'):
    return {'callback_query': {'id': '1', 'data': data, 'from': {'language_code': 'en'},
                               'message': {'message_id': 9, 'chat': {'id': 42, 'type': chat_type}}}}


def text(command):
    return {'message': {'chat': {'id': 42, 'type': 'private'}, 'from': {'language_code': 'en'}, 'text': command}}


def test_bot_links_with_a_code_and_unlinks():
    calls, store = bot_store()
    assert 'Account linked' in handle_update(text('/start link-good'), store)['text']
    assert 'expired' in handle_update(text('/start link-bad'), store)['text']
    assert calls[0] == ('link', link_code_hash('good'), 42, 'en')  # only the hash leaves the bot
    assert 'off' in handle_update(text('/unlink'), store)['text'] and calls[-1] == ('unlink', 42)


def test_a_reminder_button_changes_only_the_linked_accounts_application():
    calls, store = bot_store()
    reply = handle_update(press('app:mine:rejected'), store)
    assert reply['method'] == 'editMessageText' and reply['message_id'] == 9
    assert 'Data &lt;Analyst&gt;' in reply['text'] and 'https://site/#applications' in reply['text']
    assert calls[-1] == ('application', 42, 'mine', 'rejected')
    handle_update(press('app:mine:wait'), store)
    assert calls[-1] == ('application', 42, 'mine', None)  # "still waiting" changes nothing
    assert 'no longer' in handle_update(press('app:theirs:offer'), store)['text']
    count = len(calls)
    assert handle_update(press('app:mine:deleted'), store) is None
    assert handle_update(press('app:mine:offer', chat_type='group'), store) is None
    assert len(calls) == count


@pytest.fixture
def identities(monkeypatch):
    def verify(token):
        if token not in {A, B}:
            raise HTTPException(401, 'Invalid or expired access token.')
        return {'id': token, 'display_name': 'Test user'}
    monkeypatch.setattr(auth, 'verify_access_token', verify)
    monkeypatch.setattr(route, 'get_settings', lambda: SimpleNamespace(
        telegram_bot_token=SecretStr(TOKEN), telegram_bot_username='@careerflow_bot', canonical_origin='https://site'))
    return {'Authorization': f'Bearer {A}'}, {'Authorization': f'Bearer {B}'}


def test_linking_a_chat_and_answering_a_reminder_through_the_api(client, identities):
    a, b = identities
    assert client.get('/telegram/link').status_code == 401
    assert client.get('/telegram/link', headers=a).json() == {'linked': False, 'available': True}
    url = client.post('/telegram/link', headers=a).json()['url']
    assert url.startswith('https://t.me/careerflow_bot?start=link-')
    code = url.split('start=')[1]
    reply = client.post('/telegram/webhook', json=text(f'/start {code}'), headers=HOOK).json()
    assert 'Account linked' in reply['text']
    assert client.get('/telegram/link', headers=a).json()['linked'] is True
    assert 'expired' in client.post('/telegram/webhook', json=text(f'/start {code}'), headers=HOOK).json()['text']  # one-time

    mine = client.post('/applications', json={'title': 'Data Analyst'}, headers=a).json()
    theirs = client.post('/applications', json={'title': 'QA'}, headers=b).json()
    assert 'no longer' in client.post('/telegram/webhook', json=press(f"app:{theirs['id']}:rejected"), headers=HOOK).json()['text']
    assert client.get('/applications', headers=b).json()['items'][0]['status'] == 'applied'
    client.post('/telegram/webhook', json=press(f"app:{mine['id']}:interview"), headers=HOOK)
    item = client.get('/applications', headers=a).json()['items'][0]
    assert item['status'] == 'interview' and 'reminded_at' not in item

    # Linking the chat to another account moves it; deleting the link stops reminders.
    code_b = client.post('/telegram/link', headers=b).json()['url'].split('start=')[1]
    client.post('/telegram/webhook', json=text(f'/start {code_b}'), headers=HOOK)
    assert client.get('/telegram/link', headers=a).json()['linked'] is False
    assert client.delete('/telegram/link', headers=b).status_code == 204
    assert telegram_store.list_telegram_links() == []


def test_an_expired_code_links_nothing(client, identities):
    a, _ = identities
    code = client.post('/telegram/link', headers=a).json()['url'].split('start=link-')[1]
    telegram_store.create_telegram_link_code(A, link_code_hash(code), database.now() - timedelta(seconds=1))
    assert telegram_store.redeem_telegram_link_code(link_code_hash(code), 42, 'en') is None
    assert telegram_store.list_telegram_links() == []


def test_linking_needs_a_configured_bot(client, identities, monkeypatch):
    a, _ = identities
    monkeypatch.setattr(route, 'get_settings', lambda: SimpleNamespace(telegram_bot_token=SecretStr(''), telegram_bot_username=''))
    assert client.post('/telegram/link', headers=a).status_code == 404
    assert client.get('/telegram/link', headers=a).json()['available'] is False


def test_send_reminders_marks_what_was_sent_and_unlinks_blocked_chats():
    sent, marked, unlinked = [], [], []

    def handler(request):
        chat = int(request.read().decode().split('"chat_id":')[1].split(',')[0])
        sent.append(chat)
        return httpx.Response({1: 200, 2: 403, 3: 500}[chat], json={})

    telegram = telegram_digest.Telegram(TOKEN, httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda _: None)
    links = [{'user_id': 'u1', 'chat_id': 1, 'lang': 'ru'}, {'user_id': 'u2', 'chat_id': 2, 'lang': 'en'},
             {'user_id': 'u3', 'chat_id': 3, 'lang': 'kk'}]
    items = {'u1': [application('x1'), application('x2', days=3)], 'u2': [application('y1'), application('y2')], 'u3': [application('z1')]}
    counts = telegram_reminders.send_reminders(telegram, links, items.__getitem__, lambda id, at: marked.append(id),
                                               unlinked.append, NOW, sleep=lambda _: None)
    assert counts == {'sent': 1, 'chats': 1, 'unlinked': 1, 'failed': 1}
    assert marked == ['x1'] and unlinked == [2] and sent == [1, 2, 3]  # a blocked chat gets no second message


def test_reminders_job_does_nothing_without_a_token(monkeypatch, capsys):
    import core.settings
    monkeypatch.setattr(core.settings, 'get_settings', lambda: SimpleNamespace(telegram_bot_token=SecretStr('')))
    assert telegram_reminders.main() == 0
    assert 'nothing to do' in capsys.readouterr().out


def test_reminder_bookkeeping_in_the_database(client, identities):
    a, _ = identities
    item = client.post('/applications', json={'title': 'Data Analyst'}, headers=a).json()
    assert application_store.list_applications_for_reminders(A)[0]['reminded_at'] is None
    application_store.mark_application_reminded(item['id'], NOW)
    assert application_store.list_applications_for_reminders(A)[0]['reminded_at'] == NOW


def test_a_reminder_names_the_day_and_never_a_posting_of_hh():
    old = reminder_message(1, application(days=90), 'ru')['text']
    assert old == 'Отклик от 22.09: <b>Data Analyst</b> · Kaspi. Ответили?'
    message = reminder_message(1, {**application(), 'source': 'hh'}, 'ru', 'https://site')
    assert message['text'] == 'Отклик от 13.12: <b>вакансия с hh</b>. Ответили?'
    assert message['reply_markup']['inline_keyboard'][-1][0]['url'] == 'https://site/ru#applications'
    store = Store(save=lambda *args: None, delete=lambda chat: False, link=lambda *args: False, unlink=lambda chat: True,
                  application=lambda *args: {'id': 'a1', 'title': 'Data Analyst', 'source': 'hh'}, origin='https://site')
    assert 'Data Analyst' not in handle_update(press('app:a1:interview'), store)['text']


def test_one_unreadable_account_does_not_stop_the_reminders_of_the_next():
    def applications(user):
        if user == 'broken':
            raise RuntimeError('unreadable')
        return [application()]

    telegram = telegram_digest.Telegram(TOKEN, httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json={}))))
    links = [{'user_id': 'broken', 'chat_id': 1, 'lang': 'ru'}, {'user_id': 'u', 'chat_id': 2, 'lang': 'ru'}]
    counts = telegram_reminders.send_reminders(telegram, links, applications, lambda *_: None, lambda chat: None, NOW, sleep=lambda _: None)
    assert counts['sent'] == 1 and counts['failed'] == 1
