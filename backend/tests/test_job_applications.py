from datetime import datetime, timezone

import sqlalchemy as sa

from application.job_applications import summary
from conftest import TEST_PROFILE
from infrastructure import account_store, database, tables
import pytest
from fastapi import HTTPException

from api import auth
from test_public_beta import A, B


@pytest.fixture
def identities(monkeypatch):
    def verify(token):
        if token not in {A, B}:
            raise HTTPException(401, 'Invalid or expired access token.')
        return {'id': token, 'display_name': 'Test user'}
    monkeypatch.setattr(auth, 'verify_access_token', verify)
    return {'Authorization': f'Bearer {A}'}, {'Authorization': f'Bearer {B}'}

AT = datetime(2026, 12, 17, tzinfo=timezone.utc)


def store_vacancy(source='hh', source_id='101', title='Data Analyst', skills=('sql', 'python', 'tableau'),
                  description=None):
    with database.get_connection() as conn:
        conn.execute(tables.vacancies.insert().values(
            source=source, source_id=source_id, title=title, company='Kaspi.kz', url=f'https://hh.kz/vacancy/{source_id}',
            profession='Data Analyst', skills=list(skills), nice_skills=[], location_country='KZ', is_remote=False,
            worldwide=False, eligible_countries=['KZ'], description=description, first_seen_at=AT, last_seen_at=AT))


def test_signed_out_visitors_have_no_tracker(client):
    assert client.get('/applications').status_code == 401
    assert client.post('/applications', json={'title': 'Data Analyst'}).status_code == 401


def test_tracking_a_collected_vacancy_copies_it_and_records_each_status(client, identities):
    a, b = identities
    store_vacancy()
    created = client.post('/applications', json={'source': 'hh', 'source_id': '101'}, headers=a)
    assert created.status_code == 201
    item = created.json()
    assert (item['title'], item['company'], item['url'], item['status']) == ('Data Analyst', 'Kaspi.kz', 'https://hh.kz/vacancy/101', 'applied')
    assert item['skills'] == ['sql', 'python', 'tableau'] and item['profession'] == 'Data Analyst'
    again = client.post('/applications', json={'source': 'hh', 'source_id': '101'}, headers=a)
    assert again.status_code == 200 and again.json()['id'] == item['id']

    # The posting closes and leaves the vacancies table; the user's copy stays.
    with database.get_connection() as conn:
        conn.execute(sa.delete(tables.vacancies))
    moved = client.patch(f"/applications/{item['id']}", json={'status': 'interview'}, headers=a).json()
    assert [event['status'] for event in moved['history']] == ['applied', 'interview']
    rejected = client.patch(f"/applications/{item['id']}", json={'status': 'rejected', 'reason': 'skills', 'note': ' SQL test '},
                            headers=a).json()
    assert (rejected['status'], rejected['reason'], rejected['note']) == ('rejected', 'skills', 'SQL test')
    reopened = client.patch(f"/applications/{item['id']}", json={'status': 'offer'}, headers=a).json()
    assert reopened['reason'] is None
    assert client.get('/applications', headers=a).json()['items'][0]['title'] == 'Data Analyst'

    # Another user can neither see nor change it.
    assert client.get('/applications', headers=b).json()['items'] == []
    assert client.patch(f"/applications/{item['id']}", json={'status': 'rejected'}, headers=b).status_code == 404
    assert client.delete(f"/applications/{item['id']}", headers=b).status_code == 404
    assert client.patch('/applications/not-a-uuid', json={'status': 'offer'}, headers=a).status_code == 404
    assert client.delete(f"/applications/{item['id']}", headers=a).json()['deleted'] is True
    assert client.get('/applications', headers=a).json()['items'] == []
    with database.get_connection() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(tables.job_application_events)) == 0


def test_a_note_changed_elsewhere_is_not_replaced_unseen(client, identities):
    a, _ = identities
    path = f"/applications/{client.post('/applications', json={'title': 'QA', 'note': 'First'}, headers=a).json()['id']}"
    assert client.patch(path, json={'note': 'Second', 'note_was': ' First '}, headers=a).json()['note'] == 'Second'
    # Another tab still shows the first note.
    assert client.patch(path, json={'note': 'Third', 'note_was': 'First'}, headers=a).status_code == 409
    assert client.get('/applications', headers=a).json()['items'][0]['note'] == 'Second'
    # The same text twice, a status with an old note beside it, and a client that does not send the old note.
    assert client.patch(path, json={'note': 'Second', 'note_was': 'First'}, headers=a).status_code == 200
    assert client.patch(path, json={'status': 'interview', 'note_was': 'First'}, headers=a).json()['status'] == 'interview'
    assert client.patch(path, json={'note': ''}, headers=a).json()['note'] is None
    assert client.patch(path, json={'note': 'Again', 'note_was': ''}, headers=a).json()['note'] == 'Again'


def test_a_typed_in_vacancy_and_invalid_input(client, identities):
    a, _ = identities
    manual = client.post('/applications', json={'title': 'Python-разработчик (Django)', 'company': 'Kolesa',
                                                'url': 'https://www.linkedin.com/jobs/view/1'}, headers=a).json()
    assert manual['source'] is None and manual['profession'] == 'Backend Developer'
    assert 'python' in manual['skills'] and 'django' in manual['skills']
    assert client.post('/applications', json={'source': 'hh', 'source_id': 'gone'}, headers=a).status_code == 404
    assert client.post('/applications', json={'source': 'hh'}, headers=a).status_code == 422
    assert client.post('/applications', json={}, headers=a).status_code == 422
    assert client.post('/applications', json={'title': 'QA', 'url': 'javascript:alert(1)'}, headers=a).status_code == 422
    assert client.post('/applications', json={'title': 'QA', 'status': 'hired'}, headers=a).status_code == 422
    assert client.patch(f"/applications/{manual['id']}", json={'reason': 'luck'}, headers=a).status_code == 422


def test_deleting_the_account_deletes_the_applications(client, identities):
    a, _ = identities
    client.post('/applications', json={'title': 'Data Analyst'}, headers=a)
    user_id = a['Authorization'].split()[1]
    account_store.delete_application_user(user_id)
    with database.get_connection() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(tables.job_applications)) == 0


def test_summary_counts_the_funnel_and_the_skills_rejections_asked_for(client, identities):
    a, _ = identities
    assert client.post('/recommend', json={**TEST_PROFILE, 'skills': ['Python', 'SQL']}, headers=a).status_code == 200
    for source_id, skills in [('1', ('sql', 'tableau', 'power bi')), ('2', ('python', 'tableau')), ('3', ('excel',))]:
        store_vacancy(source_id=source_id, skills=skills)
    ids = [client.post('/applications', json={'source': 'hh', 'source_id': key}, headers=a).json()['id'] for key in '123']
    client.patch(f'/applications/{ids[0]}', json={'status': 'rejected'}, headers=a)
    client.patch(f'/applications/{ids[1]}', json={'status': 'interview'}, headers=a)
    client.patch(f'/applications/{ids[1]}', json={'status': 'rejected', 'reason': 'skills'}, headers=a)
    client.patch(f'/applications/{ids[2]}', json={'status': 'rejected', 'reason': 'english'}, headers=a)
    data = client.get('/applications', headers=a).json()['summary']
    assert data['total'] == 3 and data['by_status']['rejected'] == 3
    assert data['reached'] == {'interview': 1, 'offer': 0} and data['answer_rate'] == 1.0
    assert data['rejections_compared'] == 2  # the English rejection is left out
    assert data['missing_in_rejections'][0] == {'skill': 'tableau', 'rejections': 2}
    assert {item['skill'] for item in data['missing_in_rejections']} == {'tableau', 'power bi'}


def test_summary_without_profile_skills_or_applications():
    assert summary([], [])['answer_rate'] is None
    data = summary([{'status': 'rejected', 'skills': ['sql'], 'history': []}], [])
    assert data['has_profile_skills'] is False and data['missing_in_rejections'] == []
    offer = summary([{'status': 'offer', 'skills': [], 'history': [{'status': 'applied'}, {'status': 'interview'}, {'status': 'offer'}]},
                     {'status': 'applied', 'skills': [], 'history': [{'status': 'applied'}]}], ['sql'])
    assert offer['reached'] == {'interview': 1, 'offer': 1} and offer['answer_rate'] == 0.5


def test_tracking_from_results_copies_stored_vacancy_description_without_external_fetch(client, identities, monkeypatch):
    from api.routes import applications as routes
    a, _ = identities
    store_vacancy(source_id='202', description='Build SQL dashboards and Python ETL pipelines.')
    called = []
    monkeypatch.setattr(routes, 'hh_vacancy', lambda vacancy_id: called.append(vacancy_id) or None)
    created = client.post('/applications', json={'source': 'hh', 'source_id': '202'}, headers=a)
    assert created.status_code == 201
    assert created.json()['description'] == 'Build SQL dashboards and Python ETL pipelines.'
    assert called == []


def test_tracking_from_results_falls_back_to_server_hh_when_stored_description_missing(client, identities, monkeypatch):
    from api.routes import applications as routes
    a, _ = identities
    store_vacancy(source_id='203', description=None)
    monkeypatch.setattr(routes, 'hh_vacancy', lambda vacancy_id: {
        'name': 'Data Analyst', 'description': '<p>SQL &amp; Power BI</p>', 'key_skills': [],
    } if vacancy_id == '203' else None)
    created = client.post('/applications', json={'source': 'hh', 'source_id': '203'}, headers=a)
    assert created.status_code == 201
    assert created.json()['description'] == 'SQL & Power BI'


def test_a_change_answers_with_the_new_summary(client, identities):
    a, _ = identities
    added = client.post('/applications', headers=a, json={'title': 'Data Analyst SQL', 'skills': ['sql'], 'description': 'long text'}).json()
    assert added['summary']['total'] == 1 and added['title'] == 'Data Analyst SQL'
    path = f"/applications/{added['id']}"
    client.patch(path, headers=a, json={'status': 'interview'})
    rejected = client.patch(path, headers=a, json={'status': 'rejected'}).json()
    listed = client.get('/applications', headers=a).json()
    assert rejected['summary'] == listed['summary'] and listed['summary']['reached']['interview'] == 1
    assert 'summary' not in listed['items'][0]
    assert client.delete(path, headers=a).json()['summary']['total'] == 0


def test_manual_application_deduplicated_within_minute(client, identities):
    a, _ = identities
    payload = {'title': 'Data Analyst', 'company': 'Kaspi', 'url': 'https://example.com/1'}
    first = client.post('/applications', headers=a, json=payload)
    second = client.post('/applications', headers=a, json=payload)
    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json()['id'] == second.json()['id']
    assert len(client.get('/applications', headers=a).json()['items']) == 1

