"""The account's weekly summary: new vacancies of the week that fit the user's latest result."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import sqlalchemy as sa

from api import auth
from api.routes import vacancies as vacancy_routes
from application.weekly_summary import weekly_summary
from infrastructure import account_store, database, tables

LATEST = datetime(2026, 12, 18, 2, 30, tzinfo=timezone.utc)


def posting(name, skills, first_seen_days_ago, **extra):
    return {'title': name, 'company': 'Acme', 'url': f'https://example.com/{name}', 'source': 'hh', 'source_id': name,
            'skills': skills, 'worldwide': False, 'is_remote': False, 'location_country': 'KZ', 'last_seen_at': LATEST,
            'first_seen_at': LATEST - timedelta(days=first_seen_days_ago), **extra}


def test_counts_only_vacancies_first_seen_this_week():
    rows = [
        posting('ready-kz', ['python', 'sql'], 1),
        posting('ready-remote', ['python', 'sql', 'airflow'], 3, location_country=None, worldwide=True),
        posting('almost', ['python', 'airflow', 'spark', 'dbt'], 6),
        posting('far', ['java', 'spark', 'kafka', 'dbt', 'aws'], 2),
        posting('old', ['python', 'sql'], 8),
    ]
    summary = weekly_summary(rows, 'Data Engineer', ['Python', 'SQL'])
    assert (summary['new'], summary['ready'], summary['almost']) == (4, 2, 1)
    assert (summary['in_country'], summary['remote']) == (2, 1)
    assert summary['since'] == '2026-12-11'
    assert [item['title'] for item in summary['vacancies']] == ['ready-kz', 'ready-remote', 'almost']
    # airflow is the only missing skill of one new vacancy: learning it makes that one ready.
    assert summary['learn'] == {'skill': 'airflow', 'unlocks': 1}


def test_nothing_collected_gives_an_empty_week():
    summary = weekly_summary([], 'Data Engineer', ['Python'])
    assert (summary['new'], summary['ready'], summary['vacancies'], summary['learn'], summary['since']) == (0, 0, [], None, None)


def sign_in(monkeypatch):
    user_id = str(uuid4())
    monkeypatch.setattr(auth, 'verify_access_token', lambda _token: {'id': user_id, 'display_name': 'Weekly User'})
    account_store.ensure_user({'id': user_id, 'display_name': 'Weekly User'})
    return user_id, {'Authorization': 'Bearer weekly-user'}


def test_endpoint_uses_the_latest_result_and_done_skills(client, isolated_db, monkeypatch):
    user_id, headers = sign_in(monkeypatch)
    assert client.get('/account/weekly', headers=headers).json() == {'profile': False}
    now = database.now()
    for profession, skills, done, updated in (('Data Analyst', ['Excel'], [], now - timedelta(days=3)),
                                              ('Data Engineer', ['Python'], ['sql'], now)):
        with isolated_db.begin() as connection:
            connection.execute(sa.insert(tables.sessions), {
                'id': str(uuid4()), 'user_id': user_id, 'top_profession': profession, 'alternative_profession': None,
                'profile_json': {'skills': skills}, 'result_json': {}, 'context': '',
                'progress_json': {'doneSkills': done}, 'created_at': updated, 'updated_at': updated})
    monkeypatch.setattr(vacancy_routes.market_vacancies, 'load',
                        lambda profession: [posting('new', ['python', 'sql'], 1, profession=profession)])
    vacancy_routes.market_vacancies._cache.clear()
    body = client.get('/account/weekly', headers=headers).json()
    assert (body['profile'], body['profession'], body['new'], body['ready']) == (True, 'Data Engineer', 1, 1)
    assert body['vacancies'][0]['matched_skills'] == ['python', 'sql'] and body['vacancies'][0]['eligibility'] == 'kz'
    vacancy_routes.market_vacancies._cache.clear()


def test_endpoint_needs_sign_in(client):
    assert client.get('/account/weekly').status_code == 401
