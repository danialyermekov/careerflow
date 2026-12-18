from datetime import datetime, timedelta, timezone

import pytest

from api.auth import require_user
from api.routes import vacancies as vacancy_routes
from ingestion.telegram_reminders import send_saved_search_alerts
from infrastructure import database
import main

NOW = datetime(2026, 12, 18, 8, 0, tzinfo=timezone.utc)
USER_A = {'id': '11111111-1111-4111-8111-111111111111', 'display_name': 'Alice'}
USER_B = {'id': '22222222-2222-4222-8222-222222222222', 'display_name': 'Bob'}


def _posting(title, first_seen_offset_hours=0, **extra):
    seen = NOW - timedelta(hours=first_seen_offset_hours)
    return {
        'source': 'hh',
        'source_id': title.lower().replace(' ', '-'),
        'title': title,
        'company': 'Kaspi.kz',
        'url': f'https://hh.kz/vacancy/{title.lower().replace(" ", "-")}',
        'profession': 'Data Analyst',
        'skills': ['sql', 'python'],
        'location_country': 'KZ',
        'location_city': 'almaty',
        'work_format': 'office',
        'seniority': None,
        'published_at': seen,
        'first_seen_at': seen,
        'last_seen_at': NOW,
        'is_remote': False,
        'worldwide': False,
        **extra,
    }


@pytest.fixture
def isolated_searches(client, monkeypatch):
    database.ensure_user(USER_A)
    database.ensure_user(USER_B)
    postings = [
        _posting('Old Almaty Analyst', first_seen_offset_hours=48),
        _posting('Fresh Almaty Analyst', first_seen_offset_hours=1),
        _posting('Fresh Astana Analyst', first_seen_offset_hours=1, location_city='astana'),
    ]
    monkeypatch.setattr(vacancy_routes.market_vacancies, 'load', lambda profession: postings)
    monkeypatch.setattr(vacancy_routes.market_vacancies, '_cache', {})
    monkeypatch.setattr(vacancy_routes.market_vacancies, 'now', lambda: NOW)
    return postings


def test_saved_searches_require_auth(client):
    assert client.get('/account/searches').status_code == 401
    assert client.post('/account/searches', json={'name': 'DA'}).status_code == 401
    assert client.patch('/account/searches/11111111-1111-4111-8111-111111111111', json={'name': 'X'}).status_code == 401
    assert client.delete('/account/searches/11111111-1111-4111-8111-111111111111').status_code == 401
    assert client.post('/account/searches/11111111-1111-4111-8111-111111111111/seen').status_code == 401


def test_saved_searches_crud_ownership_new_count_seen_and_limit_10(client, isolated_searches, monkeypatch):
    current_user = USER_A
    main.app.dependency_overrides[require_user] = lambda: current_user
    monkeypatch.setattr(database, 'now', lambda: NOW - timedelta(hours=12))
    try:
        # Create search at NOW - 12h: 'Fresh Almaty Analyst' (NOW - 1h) counts as new, 'Old' (NOW - 48h) does not.
        created = client.post('/account/searches', json={
            'name': 'Data Analyst · Almaty',
            'filters': {'profession': 'Data Analyst', 'city': 'almaty', 'work_format': 'office'},
            'notify_telegram': True,
        })
        assert created.status_code == 201
        body = created.json()
        assert body['name'] == 'Data Analyst · Almaty'
        assert body['open'] == 2
        assert body['new'] == 1
        assert body['notify_telegram'] is True
        search_id = body['id']

        # Listing returns live counts without extra queries per search.
        listed = client.get('/account/searches').json()
        assert listed['limit'] == 10
        assert len(listed['items']) == 1 and listed['items'][0]['new'] == 1

        # Foreign user gets 404 on PATCH, DELETE and POST /seen.
        current_user = USER_B
        assert client.patch(f'/account/searches/{search_id}', json={'name': 'Stolen'}).status_code == 404
        assert client.delete(f'/account/searches/{search_id}').status_code == 404
        assert client.post(f'/account/searches/{search_id}/seen').status_code == 404
        assert client.get('/account/searches').json()['items'] == []

        # Owner marks seen at NOW -> new counter drops to 0.
        current_user = USER_A
        monkeypatch.setattr(database, 'now', lambda: NOW)
        seen = client.post(f'/account/searches/{search_id}/seen')
        assert seen.status_code == 200
        assert seen.json()['new'] == 0 and seen.json()['open'] == 2

        # Owner renames and toggles notify_telegram.
        updated = client.patch(f'/account/searches/{search_id}', json={'name': 'Almaty Office DA', 'notify_telegram': False})
        assert updated.status_code == 200
        assert updated.json()['name'] == 'Almaty Office DA' and updated.json()['notify_telegram'] is False

        # Duplicate name returns 409.
        assert client.post('/account/searches', json={'name': 'Almaty Office DA'}).status_code == 409

        # Limit 10 per user -> 11th returns 409.
        for idx in range(2, 11):
            r = client.post('/account/searches', json={'name': f'Search {idx}'})
            assert r.status_code == 201
        assert client.post('/account/searches', json={'name': 'Search 11'}).status_code == 409

        # Delete works and frees a slot.
        assert client.delete(f'/account/searches/{search_id}').status_code == 200
        assert client.delete(f'/account/searches/{search_id}').status_code == 404
    finally:
        main.app.dependency_overrides.pop(require_user, None)


def test_new_since_marks_is_new_in_vacancies_and_match(client, isolated_searches):
    cutoff = (NOW - timedelta(hours=12)).isoformat()
    res = client.get('/market/vacancies', params={'city': 'almaty', 'new_since': cutoff}).json()
    by_title = {item['title']: item['is_new'] for item in res['items']}
    assert by_title == {'Fresh Almaty Analyst': True, 'Old Almaty Analyst': False}

    matched = client.post('/market/vacancies/match', json={
        'skills': ['sql', 'python'], 'city': 'almaty', 'new_since': cutoff,
    }).json()
    assert {item['title']: item['is_new'] for item in matched['items']} == by_title


def test_telegram_saved_search_alerts_send_count_and_link_only_without_hh_titles():
    class FakeResponse:
        def __init__(self, status_code=200):
            self.status_code = status_code

    class FakeTelegram:
        def __init__(self):
            self.calls = []

        def call(self, method, payload):
            self.calls.append((method, payload))
            return FakeResponse(200)

    tg = FakeTelegram()
    notified: list[tuple[str, datetime]] = []
    unlinked: list[int] = []
    links = [{'user_id': USER_A['id'], 'chat_id': 9001, 'lang': 'ru'}]
    searches = [
        {
            'id': 's1', 'user_id': USER_A['id'], 'name': 'Data Analyst · Алматы',
            'filters': {'profession': 'Data Analyst', 'city': 'almaty'},
            'last_seen_at': NOW - timedelta(days=2),
            'last_notified_at': NOW - timedelta(days=1),
        },
        {
            'id': 's2', 'user_id': USER_A['id'], 'name': 'Zero New',
            'filters': {'city': 'shymkent'},
            'last_seen_at': NOW - timedelta(days=1),
            'last_notified_at': None,
        },
    ]

    seen_since: list[datetime] = []

    def count_new(filters, since):
        seen_since.append(since)
        return 5 if filters.get('city') == 'almaty' else 0

    counts = send_saved_search_alerts(
        tg,
        links,
        lambda user_ids: searches,
        count_new,
        lambda sid, at: notified.append((sid, at)),
        lambda chat_id: unlinked.append(chat_id),
        NOW,
        'https://careerflow.live',
        sleep=lambda _: None,
    )

    assert counts == {'sent': 1, 'unlinked': 0, 'failed': 0}
    # Uses max(last_notified_at, last_seen_at) for s1.
    assert seen_since[0] == NOW - timedelta(days=1)
    assert notified == [('s1', NOW)]
    assert len(tg.calls) == 1
    method, payload = tg.calls[0]
    assert method == 'sendMessage' and payload['chat_id'] == 9001
    text = payload['text']
    assert 'Data Analyst · Алматы' in text
    assert '5' in text
    assert 'https://careerflow.live/ru/market?' in text
    assert 'search_id=s1' in text
    # Strict hh rule: never includes individual hh vacancy titles or descriptions.
    assert 'Fresh Almaty Analyst' not in text
    assert 'Old Almaty Analyst' not in text
