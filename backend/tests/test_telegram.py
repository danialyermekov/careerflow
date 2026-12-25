from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

from conftest import store_daily
import httpx
from pydantic import SecretStr

from api.routes import telegram as route
from application.market_history import build
from application.telegram_bot import (JUNIORS, LOCAL_NAMES, PAGES_BY_SLUG, PROFESSIONS_BY_SLUG, Store, digest_text, handle_update,
                                      keyboard, webhook_secret)
from infrastructure import database, tables, telegram_store
from ingestion import digest_card, telegram_digest
from ingestion.classify import PROFESSION_RULES

TOKEN = '123:test-token'
NOW = datetime(2026, 12, 21, 5, tzinfo=timezone.utc)


def memory_store():
    chats: dict[int, tuple[str, str]] = {}
    return chats, Store(save=lambda chat, profession, lang: chats.__setitem__(chat, (profession, lang)),
                        delete=lambda chat: chats.pop(chat, None) is not None)


def message(text, chat_type='private', lang='ru'):
    return {'message': {'chat': {'id': 42, 'type': chat_type}, 'from': {'language_code': lang}, 'text': text}}


def test_every_profession_has_a_slug_and_local_names():
    assert set(PROFESSIONS_BY_SLUG.values()) == {name for name, _ in PROFESSION_RULES}
    assert PROFESSIONS_BY_SLUG['ui-ux-designer'] == 'UI/UX Designer'
    for lang, names in LOCAL_NAMES.items():
        assert set(names) - {JUNIORS} == (set(PAGES_BY_SLUG.values()) if lang != 'en' else set())
        assert JUNIORS in names
    rows = keyboard('ru')['inline_keyboard']
    assert [button['callback_data'] for button in rows[0]] == ['market:KZ', 'market:RU']
    assert rows[1] == [{'text': 'Вакансии для джуниоров', 'callback_data': 'follow:juniors'}]
    buttons = [button for row in rows[2:] for button in row]
    assert len(buttons) == len(PAGES_BY_SLUG) and all(len(button['callback_data'].encode()) <= 64 for button in buttons)


def test_start_with_a_profession_follows_it_and_stop_unfollows():
    chats, store = memory_store()
    handle_update(message('/start ru-cpp-developer'), store)
    assert chats == {42: ('RU:C++ Developer', 'ru')}
    reply = handle_update(message('/start data-analyst'), store)
    assert chats == {42: ('Data Analyst', 'ru')}
    assert reply is not None and reply['method'] == 'sendMessage' and reply['text'].startswith('Аналитик данных')
    handle_update(message('/start qa-engineer', lang='kk'), store)
    assert chats == {42: ('QA Engineer', 'kk')}  # another profession replaces the first
    stop = handle_update(message('/stop', lang='en'), store)
    assert chats == {} and stop is not None and stop['text'].startswith('Unfollowed')
    again = handle_update(message('/stop', lang='en'), store)
    assert again is not None and 'do not follow' in again['text']


def test_start_without_a_profession_offers_the_keyboard_and_a_button_follows():
    chats, store = memory_store()
    reply = handle_update(message('/start'), store)
    assert reply is not None and 'reply_markup' in reply and chats == {}
    unknown = handle_update(message('/start no-such-role'), store)
    assert unknown is not None and 'reply_markup' in unknown
    callback = {'callback_query': {'data': 'follow:cloud-engineer', 'from': {'language_code': 'en'},
                                   'message': {'message_id': 7, 'chat': {'id': 42, 'type': 'private'}}}}
    edited = handle_update(callback, store)
    assert chats == {42: ('Cloud Engineer', 'en')}
    assert edited is not None and edited['method'] == 'editMessageText' and edited['message_id'] == 7


def test_groups_are_ignored_and_unknown_text_gets_the_help():
    chats, store = memory_store()
    assert handle_update(message('/start data-analyst', chat_type='group'), store) is None
    assert handle_update(message('java', chat_type='group'), store) is None
    assert '/now' in handle_update(message('hello'), store)['text']
    assert '/now' in handle_update(message('x' * 5000), store)['text']
    assert handle_update({'message': {'chat': {'id': 42, 'type': 'private'}, 'sticker': {}}}, store) is None
    assert handle_update({'edited_message': {}}, store) is None
    assert chats == {}
    help_reply = handle_update(message('/help@careerflow_bot'), store)
    assert help_reply is not None and '/stop' in help_reply['text']


# A week before RULES_SINCE: a week across it shows no change.
def week():
    totals = [{'day': date(2026, 12, 8), 'profession': 'Data Analyst', 'open_vacancies': 100, 'new_vacancies': 5, 'reconstructed': False},
              {'day': date(2026, 12, 14), 'profession': 'Data Analyst', 'open_vacancies': 112, 'new_vacancies': 4, 'reconstructed': False}]
    skills = [{'day': date(2026, 12, 8), 'skill': 'sql', 'open_vacancies': 70}, {'day': date(2026, 12, 14), 'skill': 'sql', 'open_vacancies': 84},
              {'day': date(2026, 12, 14), 'skill': 'power bi', 'open_vacancies': 30}]
    market = build(totals, skills, {'open': 112, 'country': 20, 'remote': 92, 'sources': {}}, 7)
    postings = [{'title': 'BI <Analyst>', 'company': 'Kaspi & Co', 'url': 'https://example.org/1?a=1&b=2'},
                {'title': 'Junior Analyst', 'company': '', 'url': 'javascript:alert(1)'}]
    return market, postings


def test_digest_text_is_escaped_and_complete():
    market, postings = week()
    text = digest_text('Data Analyst', 'ru', market, postings, 'https://careerflow.live')
    assert text.startswith('<b>Аналитик данных</b>')
    assert 'Открыто сейчас: 112 (+12 за 7 дней)' in text
    assert 'Новых за неделю и ещё открыты: 2' in text
    assert 'SQL 75%, Power BI 27%' in text
    assert '<a href="https://example.org/1?a=1&amp;b=2">BI &lt;Analyst&gt;</a> · Kaspi &amp; Co' in text
    assert '• Junior Analyst' in text and 'javascript:' not in text
    assert 'В Казахстане: 20 · удалённо: 92' in text
    assert 'https://careerflow.live/ru/professions/data-analyst' in text and text.endswith('/stop')
    empty = digest_text('Data Analyst', 'en', build([], [], {'open': 0}, 7), [], 'https://careerflow.live')
    assert 'No open vacancies' in empty and 'https://careerflow.live/professions/data-analyst' in empty


def test_send_digests_computes_each_profession_once_and_drops_blocked_chats():
    sent, removed, marked, weeks = [], [], [], []

    def handler(request: httpx.Request) -> httpx.Response:
        body = __import__('json').loads(request.content)
        sent.append(body['chat_id'])
        return httpx.Response(403 if body['chat_id'] == 2 else 200, json={'ok': True})

    telegram = telegram_digest.Telegram(TOKEN, httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda _: None)
    subscriptions = [{'chat_id': 1, 'profession': 'Data Analyst', 'lang': 'ru'},
                     {'chat_id': 2, 'profession': 'Data Analyst', 'lang': 'en'},
                     {'chat_id': 3, 'profession': 'QA Engineer', 'lang': 'kk'}]
    counts = telegram_digest.send_digests(telegram, subscriptions, lambda profession: weeks.append(profession) or week(),
                                          'https://careerflow.live', removed.append, marked.append, sleep=lambda _: None)
    assert counts == {'sent': 2, 'unsubscribed': 1, 'failed': 0, 'skipped': 0}
    assert sent == [1, 2, 3] and removed == [2] and marked == [1, 3] and weeks == ['Data Analyst', 'QA Engineer']


def test_a_rerun_skips_chats_sent_this_week_and_a_network_error_fails_one_chat():
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        chat = __import__('json').loads(request.content)['chat_id']
        if chat == 2:
            raise httpx.ConnectError('down', request=request)
        sent.append(chat)
        return httpx.Response(200, json={'ok': True})

    telegram = telegram_digest.Telegram(TOKEN, httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda _: None)
    subscriptions = [{'chat_id': 1, 'profession': 'Data Analyst', 'lang': 'ru', 'last_sent_at': NOW - timedelta(hours=2)},
                     {'chat_id': 2, 'profession': 'Data Analyst', 'lang': 'ru', 'last_sent_at': None},
                     {'chat_id': 3, 'profession': 'Data Analyst', 'lang': 'ru', 'last_sent_at': NOW - timedelta(days=4)}]
    marked = []
    counts = telegram_digest.send_digests(telegram, subscriptions, lambda profession: week(), 'https://careerflow.live',
                                          lambda chat: None, marked.append, sleep=lambda _: None, now=NOW)
    assert counts == {'sent': 1, 'unsubscribed': 0, 'failed': 1, 'skipped': 1}
    assert sent == [3] and marked == [3]


def test_rate_limit_is_waited_out_once():
    calls, waits = [], []

    def handler(request):
        calls.append(1)
        return httpx.Response(429, json={'parameters': {'retry_after': 3}}) if len(calls) == 1 else httpx.Response(200, json={})

    telegram = telegram_digest.Telegram(TOKEN, httpx.Client(transport=httpx.MockTransport(handler)), sleep=waits.append)
    assert telegram.call('sendMessage', {}).status_code == 200 and waits == [3.0]


def test_job_does_nothing_without_a_token(monkeypatch, capsys):
    import core.settings
    monkeypatch.setattr(core.settings, 'get_settings', lambda: SimpleNamespace(telegram_bot_token=SecretStr('')))
    assert telegram_digest.main([]) == 0
    assert 'nothing to do' in capsys.readouterr().out


def configure(monkeypatch, token='', username=''):
    monkeypatch.setattr(route, 'get_settings', lambda: SimpleNamespace(telegram_bot_token=SecretStr(token), telegram_bot_username=username))


def test_webhook_is_off_without_a_token_and_checks_the_secret(client, monkeypatch):
    configure(monkeypatch)
    assert client.post('/telegram/webhook', json=message('/start')).status_code == 404
    assert client.get('/telegram/bot').json() == {'username': None}
    configure(monkeypatch, TOKEN, '@careerflow_bot')
    assert client.get('/telegram/bot').json() == {'username': 'careerflow_bot'}
    assert client.post('/telegram/webhook', json=message('/start')).status_code == 403
    assert client.post('/telegram/webhook', json=message('/start'), headers={'X-Telegram-Bot-Api-Secret-Token': 'wrong'}).status_code == 403
    assert client.post('/telegram/webhook', json=message('/start'), headers={b'X-Telegram-Bot-Api-Secret-Token': b'\xe9'}).status_code == 403


def test_webhook_saves_the_subscription_and_replies_in_the_response(client, monkeypatch):
    configure(monkeypatch, TOKEN)
    headers = {'X-Telegram-Bot-Api-Secret-Token': webhook_secret(TOKEN)}
    response = client.post('/telegram/webhook', json=message('/start backend-developer', lang='en'), headers=headers)
    assert response.status_code == 200 and response.json()['method'] == 'sendMessage'
    assert telegram_store.get_telegram_subscription(42)['profession'] == 'Backend Developer'
    telegram_store.mark_telegram_sent(42, NOW)
    assert [row['chat_id'] for row in telegram_store.list_telegram_subscriptions()] == [42]
    group = client.post('/telegram/webhook', json=message('hello', chat_type='group'), headers=headers)
    assert group.status_code == 200 and group.content == b''
    client.post('/telegram/webhook', json=message('/stop'), headers=headers)
    assert telegram_store.get_telegram_subscription(42) is None


def test_a_pressed_button_is_answered_so_its_spinner_stops(client, monkeypatch):
    configure(monkeypatch, TOKEN)
    answered = []
    monkeypatch.setattr(route, 'answer_callback', lambda token, callback_id: answered.append((token, callback_id)))
    callback = {'callback_query': {'id': '777', 'data': 'follow:qa-engineer', 'from': {'language_code': 'en'},
                                   'message': {'message_id': 5, 'chat': {'id': 43, 'type': 'private'}}}}
    response = client.post('/telegram/webhook', json=callback, headers={'X-Telegram-Bot-Api-Secret-Token': webhook_secret(TOKEN)})
    assert response.json()['method'] == 'editMessageText' and answered == [(TOKEN, '777')]
    assert telegram_store.get_telegram_subscription(43)['profession'] == 'QA Engineer'


def test_webhook_is_not_limited_like_a_public_form(client, monkeypatch):
    configure(monkeypatch, TOKEN)
    headers = {'X-Telegram-Bot-Api-Secret-Token': webhook_secret(TOKEN)}
    statuses = {client.post('/telegram/webhook', json=message('hello'), headers=headers).status_code for _ in range(40)}
    assert statuses == {200}


def test_digest_shows_salary_juniors_rising_skills_and_where_each_posting_is():
    market, _ = week()
    market['skills'] = [{'skill': 'sql', 'share': 0.75, 'change': 0.05}, {'skill': 'dbt', 'share': 0.1, 'change': 0.03},
                        {'skill': 'excel', 'share': 0.4, 'change': -0.02}]
    postings = [{'title': 'Analyst', 'company': 'Kaspi', 'url': 'https://example.org/a', 'location_country': 'KZ',
                 'salary_min': 500000, 'salary_max': 700000, 'salary_currency': 'kzt', 'salary_period': 'month'}]
    junior = {'title': 'Junior BI Analyst', 'company': 'Halyk', 'url': 'https://example.org/j', 'location_country': 'PL'}
    market.update(junior_open=4, junior_postings=[postings[0], junior],
                  salary={'groups': [{'currency': 'USD', 'count': 12, 'median': 3000, 'p25': 2000, 'p75': 4500}]})
    text = digest_text('Data Analyst', 'ru', market, postings, 'https://careerflow.live')
    assert 'Открыты джуниорам: 4' in text
    assert '<b>Зарплата</b>: медиана 3\u202f000 USD в месяц, средняя половина 2\u202f000–4\u202f500 (по 12 вакансиям)' in text
    assert '<b>Растут за неделю</b>: SQL +5 п.п., dbt +3 п.п.' in text and 'Excel +' not in text
    assert '<a href="https://example.org/a">Analyst</a> · Kaspi · Казахстан · 500\u202f000–700\u202f000 KZT/мес' in text
    juniors = text.split('<b>Для джуниоров</b>')[1]
    assert '<a href="https://example.org/j">Junior BI Analyst</a> · Halyk · удалённо' in juniors and 'example.org/a' not in juniors
    english = digest_text('Data Analyst', 'en', {**market, 'salary': {'groups': []}, 'junior_open': 0}, postings, 'https://careerflow.live')
    assert 'Salary' not in english and 'Open to juniors:' not in english and 'Kazakhstan · 500' in english


def test_summarise_counts_juniors_and_salaries_of_postings_open_now():
    def row(title, last_day, first_day, **extra):
        return {'title': title, 'seniority': None, 'profession': 'Data Analyst', 'company': title, 'url': f'https://e.org/{title}',
                'last_seen_at': datetime(2026, 12, last_day, 4, tzinfo=timezone.utc), 'published_at': None,
                'first_seen_at': datetime(2026, 12, first_day, 4, tzinfo=timezone.utc), **extra}

    salary = {'salary_min': 3000, 'salary_max': 3000, 'salary_currency': 'USD', 'salary_period': 'month'}
    rows = [row('Junior Analyst', 21, 20), row('Senior Analyst', 21, 1, **salary), row('Junior old', 10, 2),
            row('Closed new', 19, 18), row('Old but collected now', 21, 20, published_at=datetime(2026, 12, 1, tzinfo=timezone.utc)),
            *(row(f'Analyst {n}', 21, 3, **salary) for n in range(4))]
    extras, new_postings = telegram_digest.summarise(rows, NOW - timedelta(days=7))
    assert extras['junior_open'] == 1 and [p['title'] for p in extras['junior_postings']] == ['Junior Analyst']
    assert extras['salary']['groups'][0]['count'] == 5
    assert [p['title'] for p in new_postings] == ['Junior Analyst']


def test_picture_goes_first_and_a_failed_one_does_not_hold_the_text_back():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit('/', 1)[1]
        body = request.content
        chat = int(__import__('re').search(rb'name="chat_id"\r\n\r\n(\d+)', body).group(1)) if method == 'sendPhoto' \
            else __import__('json').loads(body)['chat_id']
        calls.append((method, chat))
        if method == 'sendPhoto' and chat == 2:
            return httpx.Response(403, json={'ok': False})
        if method == 'sendPhoto' and chat == 3:
            return httpx.Response(400, json={'ok': False})
        return httpx.Response(200, json={'ok': True})

    telegram = telegram_digest.Telegram(TOKEN, httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda _: None)
    subscriptions = [{'chat_id': chat, 'profession': 'Data Analyst', 'lang': 'ru'} for chat in (1, 2, 3)]
    drawn, removed = [], []
    counts = telegram_digest.send_digests(telegram, subscriptions, lambda profession: week(), 'https://careerflow.live',
                                          removed.append, lambda chat: None, sleep=lambda _: None,
                                          picture=lambda profession, lang, market, new: drawn.append(lang) or b'png')
    assert calls == [('sendPhoto', 1), ('sendMessage', 1), ('sendPhoto', 2), ('sendPhoto', 3), ('sendMessage', 3)]
    assert counts == {'sent': 2, 'unsubscribed': 1, 'failed': 0, 'skipped': 0} and removed == [2] and drawn == ['ru']


def card_market(days=21):
    market, _ = week()
    market['skills'] = [{'skill': 'sql', 'share': 0.75, 'change': 0.05}, {'skill': 'excel', 'share': 0.4, 'change': -0.02},
                        {'skill': '<script>', 'share': 0.1, 'change': 0}]
    market.update(junior_open=4, salary={'groups': [{'currency': 'USD', 'count': 12, 'median': 3000, 'p25': 2000, 'p75': 4500}]},
                  month=[{'day': date(2026, 12, day), 'open': 100 + day, 'reconstructed': day < 3} for day in range(1, days + 1)])
    return market


def test_card_shows_the_week_in_the_subscribers_language_and_escapes_text():
    from ingestion import digest_card
    page = digest_card.card_html('Data Analyst', 'ru', card_market(), 7)
    assert '<h1>Аналитик данных</h1>' in page and 'Неделя до 14 дек' in page
    for figure in ('>112<', '>20<', '>92<', '>4<', '+12 за 7 дней', '3\u202f000 USD', '2\u202f000–4\u202f500', '>7<'):
        assert figure in page, figure
    assert '+5 п.п.' in page and '\u22122 п.п.' in page and '<svg' in page
    assert '<script>' not in page and '&lt;script&gt;' in page
    short = digest_card.card_html('Data Analyst', 'kk', {**card_market(4), 'salary': {'groups': []}}, 0)
    assert '<svg' not in short and 'тым аз' in short


def test_card_renders_to_png_when_a_chromium_is_available():
    import pytest
    from ingestion import digest_card
    try:
        picture = digest_card.render('Data Analyst', 'en', card_market(), 7)
    except Exception as error:  # no Playwright browser and no Chrome or Edge on this machine
        pytest.skip(f'no Chromium: {error}')
    assert picture.startswith(b'\x89PNG') and len(picture) > 20000
    assert telegram_digest.card('Data Analyst', 'en', card_market(), []) is not None


def test_profile_fits_telegram_limits_and_is_set_in_every_language():
    from application.telegram_bot import PROFILE
    assert set(PROFILE) == {None, 'en', 'kk'}
    for profile in PROFILE.values():
        assert len(profile['description']) <= 512 and len(profile['short']) <= 120
        assert set(profile['commands']) == {'start', 'now', 'stop'} and all(len(hint) <= 256 for hint in profile['commands'].values())
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = __import__('json').loads(request.content)
        calls.append((request.url.path.rsplit('/', 1)[1], body.get('language_code')))
        return httpx.Response(500 if body.get('language_code') == 'kk' and 'commands' in body else 200, json={})

    telegram = telegram_digest.Telegram(TOKEN, httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda _: None)
    assert telegram_digest.set_profile(telegram) == ['setMyCommands(kk)']
    assert ('setMyDescription', None) in calls and ('setMyShortDescription', 'en') in calls and len(calls) == 9


def test_juniors_can_be_followed_from_start_and_the_keyboard():
    chats, store = memory_store()
    reply = handle_update(message('/start juniors'), store)
    assert chats == {42: (JUNIORS, 'ru')}
    assert reply is not None and reply['text'].startswith('Вакансии для джуниоров: подписка оформлена')
    callback = {'callback_query': {'data': 'follow:juniors', 'from': {'language_code': 'kk'},
                                   'message': {'message_id': 7, 'chat': {'id': 42, 'type': 'private'}}}}
    handle_update(callback, store)
    assert chats == {42: (JUNIORS, 'kk')}


def test_juniors_digest_links_to_the_junior_page_and_has_no_junior_tile():
    market, postings = week()
    text = digest_text(JUNIORS, 'en', market, postings, 'https://careerflow.live')
    assert text.startswith('<b>IT vacancies for juniors</b>') and 'https://careerflow.live/juniors' in text
    page = digest_card.card_html(JUNIORS, 'ru', {k: v for k, v in card_market().items() if k != 'junior_open'}, 3)
    assert 'Вакансии для джуниоров' in page and 'Для джуниоров' not in page and 'repeat(3, 1fr)' in page
    assert 'repeat(4, 1fr)' in digest_card.card_html('Data Analyst', 'ru', card_market(), 3)


def test_juniors_subscribers_get_the_junior_week():
    asked = []
    subscriptions = [{'chat_id': 1, 'profession': JUNIORS, 'lang': 'ru', 'last_sent_at': None}]

    def week_of(followed):
        asked.append(followed)
        return week()

    class Sent:
        status_code = 200

    telegram = SimpleNamespace(call=lambda method, payload, files=None: Sent())
    counts = telegram_digest.send_digests(telegram, subscriptions, week_of, 'https://careerflow.live',  # type: ignore[arg-type]
                                          lambda chat: None, lambda chat: None, sleep=lambda seconds: None)
    assert counts['sent'] == 1 and asked == [JUNIORS]


def test_new_sources_detection_is_generic_and_expires_next_week():
    series = [{'day': date(2026, 12, 15)}, {'day': date(2026, 12, 21)}]
    first_seen = {
        'freehire': datetime(2026, 12, 15, 17, tzinfo=timezone.utc),  # 22:00 in Kazakhstan, still the 15th
        'himalayas': datetime(2026, 12, 15, 18, tzinfo=timezone.utc),
        'hh': datetime(2026, 12, 17, 15, tzinfo=timezone.utc),
        'superjob': datetime(2026, 12, 19, 8, tzinfo=timezone.utc),
    }
    assert telegram_digest.new_sources(first_seen, series, date(2026, 12, 15), date(2026, 12, 21)) == ['hh', 'superjob']
    next_series = [{'day': date(2026, 12, 22)}, {'day': date(2026, 12, 28)}]
    assert telegram_digest.new_sources(first_seen, next_series, date(2026, 12, 22), date(2026, 12, 28)) == []


def test_new_source_hides_weekly_deltas_in_text_and_card_in_all_languages():
    market = {**card_market(), 'new_sources': ['hh']}
    _, postings = week()
    expected = {
        'ru': ('Открыто сейчас: 112', 'С этой недели учитываем hh.kz', '+12 за 7 дней', 'Растут за неделю', 'п.п.'),
        'en': ('Open now: 112', 'Starting this week we include hh.kz', '+12 in 7 days', 'Rising this week', 'pp'),
        'kk': ('Қазір ашық: 112', 'Осы аптадан бастап hh.kz есепке алынады', '7 күнде +12', 'Осы аптада өсуде', 'п.п.'),
    }
    for lang, (open_line, note, delta_label, rising_label, points_label) in expected.items():
        text = digest_text('Data Analyst', lang, market, postings, 'https://careerflow.live')
        assert open_line in text and note in text
        assert delta_label not in text and rising_label not in text
        card = digest_card.card_html('Data Analyst', lang, market, 7)
        assert note in card and 'skills no-change' in card
        assert delta_label not in card and f' {points_label}' not in card and '<small ' not in card
    junior_text = digest_text(JUNIORS, 'ru', {k: v for k, v in market.items() if k != 'junior_open'}, postings, 'https://careerflow.live')
    assert 'С этой недели учитываем hh.kz' in junior_text and 'за 7 дней' not in junior_text and 'Растут за неделю' not in junior_text
    generic = digest_text('Data Analyst', 'en', {**market, 'new_sources': ['hh', 'customboard']}, postings, 'https://careerflow.live')
    assert 'Starting this week we include hh.kz, customboard' in generic


def test_market_week_and_junior_week_flag_a_new_source_in_the_db(isolated_db, monkeypatch):
    import sqlalchemy as sa

    monkeypatch.setattr(database, 'now', lambda: NOW)
    with isolated_db.begin() as conn:
        conn.execute(sa.insert(tables.vacancies), [
            {'source': 'freehire', 'source_id': '1', 'profession': 'Data Analyst', 'title': 'Junior Data Analyst',
             'company': 'Acme', 'skills': ['sql', 'python'], 'seniority': 'Entry-level', 'experience': None,
             'location_country': 'KZ', 'is_remote': False, 'worldwide': False, 'eligible_countries': ['KZ'],
             'url': 'https://freehire.me/jobs/1', 'published_at': datetime(2026, 12, 14, 10, tzinfo=timezone.utc),
             'first_seen_at': datetime(2026, 12, 15, 6, tzinfo=timezone.utc),
             'last_seen_at': datetime(2026, 12, 21, 4, tzinfo=timezone.utc)},
            {'source': 'hh', 'source_id': '2', 'profession': 'Data Analyst', 'title': 'Аналитик данных',
             'company': 'Kaspi', 'skills': ['sql'], 'seniority': 'Entry-level', 'experience': 'none',
             'location_country': 'KZ', 'is_remote': False, 'worldwide': False, 'eligible_countries': ['KZ'],
             'url': 'https://hh.kz/vacancy/2', 'published_at': datetime(2026, 12, 17, 10, tzinfo=timezone.utc),
             'first_seen_at': datetime(2026, 12, 17, 15, tzinfo=timezone.utc),
             'last_seen_at': datetime(2026, 12, 21, 4, tzinfo=timezone.utc)},
        ])
        store_daily(conn, [
            {'day': date(2026, 12, 15), 'country': 'KZ', 'profession': 'Data Analyst', 'skill': '',
             'open_vacancies': 1, 'new_vacancies': 1, 'reconstructed': False},
            {'day': date(2026, 12, 21), 'country': 'KZ', 'profession': 'Data Analyst', 'skill': '',
             'open_vacancies': 2, 'new_vacancies': 0, 'reconstructed': False},
            {'day': date(2026, 12, 15), 'country': 'KZ', 'profession': 'Data Analyst', 'skill': 'sql',
             'open_vacancies': 1, 'new_vacancies': 0, 'reconstructed': False},
            {'day': date(2026, 12, 21), 'country': 'KZ', 'profession': 'Data Analyst', 'skill': 'sql',
             'open_vacancies': 2, 'new_vacancies': 0, 'reconstructed': False},
        ])
    prof_market, prof_postings = telegram_digest.market_week('Data Analyst', NOW)
    assert prof_market['new_sources'] == ['hh']
    prof_text = digest_text('Data Analyst', 'ru', prof_market, prof_postings, 'https://careerflow.live')
    assert 'С этой недели учитываем hh.kz' in prof_text and 'за 7 дней' not in prof_text and 'hh.kz/vacancy/2' not in prof_text

    junior_market, junior_postings = telegram_digest.junior_week(NOW)
    assert junior_market['new_sources'] == ['hh']
    junior_text = digest_text(JUNIORS, 'ru', junior_market, junior_postings, 'https://careerflow.live')
    assert 'С этой недели учитываем hh.kz' in junior_text and 'за 7 дней' not in junior_text and 'hh.kz/vacancy/2' not in junior_text

    later = NOW + timedelta(days=7)
    monkeypatch.setattr(database, 'now', lambda: later)
    with isolated_db.begin() as conn:
        conn.execute(sa.update(tables.vacancies).values(last_seen_at=later))
        store_daily(conn, [
            {'day': date(2026, 12, 22), 'country': 'KZ', 'profession': 'Data Analyst', 'skill': '',
             'open_vacancies': 2, 'new_vacancies': 0, 'reconstructed': False},
            {'day': date(2026, 12, 28), 'country': 'KZ', 'profession': 'Data Analyst', 'skill': '',
             'open_vacancies': 3, 'new_vacancies': 1, 'reconstructed': False},
        ])
    next_prof, _ = telegram_digest.market_week('Data Analyst', later)
    next_junior, _ = telegram_digest.junior_week(later)
    assert next_prof['new_sources'] == [] and next_junior['new_sources'] == []


def test_the_russian_market_can_be_chosen_and_followed():
    chats, store = memory_store()
    def press(data):
        return handle_update({'callback_query': {'data': data, 'from': {'language_code': 'ru'},
                                                 'message': {'message_id': 7, 'chat': {'id': 42, 'type': 'private'}}}}, store)
    reply = press('market:RU')
    assert reply['method'] == 'editMessageText' and 'России' in reply['text'] and chats == {}
    rows = reply['reply_markup']['inline_keyboard']
    assert rows[0][1]['text'] == '✓ Россия' and rows[1][0]['callback_data'] == 'follow:ru-juniors'
    assert press('follow:ru-data-analyst')['text'].startswith('Аналитик данных (Россия)')
    assert chats == {42: ('RU:Data Analyst', 'ru')}
    assert press('market:KZ')['reply_markup']['inline_keyboard'][1][0]['callback_data'] == 'follow:juniors'
    handle_update(message('/start ru-juniors'), store)
    assert chats == {42: (f'RU:{JUNIORS}', 'ru')}


def test_the_russian_digest_names_its_market_and_links_to_it(monkeypatch):
    market = card_market()
    postings = [{'title': 'Аналитик', 'url': 'https://freehire.me/1', 'source': 'freehire', 'location_country': 'RU'}]
    text = digest_text('RU:Data Analyst', 'ru', {**market, 'new_sources': ['hh']}, postings, 'https://careerflow.live')
    assert 'Аналитик данных (Россия)' in text and 'В России:' in text and '· Россия' in text and 'hh.ru' in text
    assert 'https://careerflow.live/ru/professions/data-analyst?country=ru' in text and 'Казахстан' not in text
    page = digest_card.card_html('RU:Data Analyst', 'ru', market, 7)
    assert 'рынок России' in page and 'Казахстан' not in page
    asked = []
    monkeypatch.setattr(telegram_digest, 'market_week', lambda profession, today, country: asked.append((profession, country)))
    monkeypatch.setattr(telegram_digest, 'junior_week', lambda today, country: asked.append((JUNIORS, country)))
    for followed in ('Data Analyst', 'RU:Data Analyst', JUNIORS, f'RU:{JUNIORS}'):
        telegram_digest.followed_week(followed, NOW)
    assert asked == [('Data Analyst', 'KZ'), ('Data Analyst', 'RU'), (JUNIORS, 'KZ'), (JUNIORS, 'RU')]


def test_now_shows_the_market_of_the_followed_profession_and_of_any_named_one():
    chats, store = memory_store()
    asked = []
    store = replace(store, origin='https://careerflow.live', followed=lambda chat: chats.get(chat, (None,))[0],
                    week=lambda followed: asked.append(followed) or week())

    def press(data):
        return handle_update({'callback_query': {'data': data, 'from': {'language_code': 'ru'},
                                                 'message': {'message_id': 7, 'chat': {'id': 42, 'type': 'private'}}}}, store)

    assert 'keyboard' in str(handle_update(message('/now'), store)) and asked == []  # follows nothing yet: the choice of professions
    offered = handle_update(message(' Аналитик  данных '), store)
    assert offered['text'].startswith('<b>Аналитик данных</b>') and '/stop' not in offered['text'] and chats == {}
    follow = offered['reply_markup']['inline_keyboard'][0][0]
    assert follow == {'text': 'Присылать по понедельникам', 'callback_data': 'add:data-analyst'}
    added = press(follow['callback_data'])
    assert added['method'] == 'sendMessage' and chats == {42: ('Data Analyst', 'ru')}  # the digest above stays
    assert added['reply_markup']['inline_keyboard'][0][0]['callback_data'] == 'now'
    mine = press('now')
    assert mine['method'] == 'sendMessage' and 'reply_markup' not in mine and mine['text'].endswith('/stop')
    chats[42] = ('RU:Data Analyst', 'ru')  # a named profession is looked up in the market the chat follows
    asked.clear()
    for text in ('java', 'QA Engineer', 'деректер аналитигі', 'джуниор'):
        handle_update(message(text), store)
    assert asked == ['RU:Java Developer', 'RU:QA Engineer', 'RU:Data Analyst', f'RU:{JUNIORS}']


def test_a_change_over_fewer_days_is_not_called_a_weeks():
    market, postings = week()
    market = {**market, 'series': [{**market['series'][0], 'day': date(2026, 12, 8)}, {**market['series'][0], 'day': date(2026, 12, 11)},
                                   market['series'][-1]], 'compared_from': date(2026, 12, 11), 'skills_compared_from': date(2026, 12, 11)}
    text = digest_text('Data Analyst', 'ru', market, postings, '')
    assert 'с 11.12)' in text and 'за 7 дней' not in text and '<b>Растут с 11.12</b>' in text and 'Растут за неделю' not in text
    assert ' с 11.12</small>' in digest_card.card_html('Data Analyst', 'ru', market, 2)


def test_the_web_service_answers_now_from_its_own_data(client, isolated_db, monkeypatch):
    configure(monkeypatch, TOKEN)
    headers = {'X-Telegram-Bot-Api-Secret-Token': webhook_secret(TOKEN)}
    for text in ('/start ru-juniors', '/start java-developer', '/start data-analyst'):
        client.post('/telegram/webhook', json=message(text), headers=headers)
        reply = client.post('/telegram/webhook', json=message('/now'), headers=headers)
        assert reply.status_code == 200 and reply.json()['parse_mode'] == 'HTML' and '/stop' in reply.json()['text']


def answering(statuses: list[int], calls: list):
    def handler(request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit('/', 1)[1]
        calls.append(method)
        return httpx.Response(statuses.pop(0) if statuses and method == 'sendMessage' else 200, json={})
    return telegram_digest.Telegram(TOKEN, httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda _: None)


def test_a_profession_that_cannot_be_read_leaves_the_other_chats_their_digest():
    def week_of(profession):
        if profession == 'QA Engineer':
            raise RuntimeError('unreadable')
        return week()

    calls, marked = [], []
    chats = [{'chat_id': index, 'profession': name, 'lang': 'ru'}
             for index, name in enumerate(['Data Analyst', 'QA Engineer', 'QA Engineer', 'Data Engineer'])]
    counts = telegram_digest.send_digests(answering([], calls), chats, week_of, '', lambda chat: None, marked.append, sleep=lambda _: None)
    assert counts['sent'] == 2 and counts['failed'] == 2 and marked == [0, 3]


def test_a_text_telegram_failed_on_is_tried_again_without_a_second_picture():
    calls, marked = [], []
    counts = telegram_digest.send_digests(answering([502], calls), [{'chat_id': 1, 'profession': 'Data Analyst', 'lang': 'ru'}],
                                          lambda profession: week(), '', lambda chat: None, marked.append, sleep=lambda _: None,
                                          picture=lambda *_: b'png')
    assert calls == ['sendPhoto', 'sendMessage', 'sendMessage'] and marked == [1] and counts['sent'] == 1


def test_a_collection_that_crosses_midnight_utc_is_one_day():
    def posting(at):
        return {'source': 'freehire', 'title': 'Junior Analyst', 'seniority': 'junior', 'published_at': None, 'first_seen_at': at, 'last_seen_at': at}
    late, early = datetime(2026, 12, 20, 23, 30, tzinfo=timezone.utc), datetime(2026, 12, 21, 1, tzinfo=timezone.utc)
    market, new = telegram_digest.summarise([posting(late), posting(late), posting(early)], late - timedelta(days=7))
    assert market['junior_open'] == 3 and len(new) == 3
