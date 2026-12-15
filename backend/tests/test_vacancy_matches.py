"""Vacancies matched against a user's skills: the matching rules and the /vacancies/matches endpoint."""
from datetime import timedelta

import sqlalchemy as sa

from application.vacancy_matches import canonical_skills, match_vacancies
from infrastructure import database


def job(title, skills, **extra):
    return {'title': title, 'company': 'Acme', 'url': f'https://example.com/{title}', 'source': 'himalayas',
            'skills': skills, 'worldwide': True, **extra}


def test_form_skills_map_to_vacancy_skill_names():
    assert canonical_skills(['Python', 'Power BI', 'React', 'Go', 'R', 'PostgreSQL', 'K8s', 'Leadership']) == {
        'python', 'powerbi', 'react.js', 'go', 'r', 'postgresql', 'kubernetes'}


def test_ready_almost_and_skipped_vacancies():
    rows = [
        job('ready', ['python', 'sql', 'airflow']),             # missing airflow only
        job('almost', ['python', 'spark', 'kafka', 'dbt']),     # missing three
        job('far', ['java', 'spark', 'kafka', 'dbt', 'aws']),   # missing five
        job('vague', ['python']),                                # too few recognised skills
    ]
    result = match_vacancies(rows, ['Python', 'SQL'])
    assert result['total'] == 4
    assert [(item['title'], item['missing_skills']) for item in result['ready']] == [('ready', ['airflow'])]
    assert [(item['title'], item['missing_skills']) for item in result['almost']] == [('almost', ['spark', 'kafka', 'dbt'])]
    assert result['ready'][0]['matched_skills'] == ['python', 'sql']


def test_fewer_missing_then_junior_first():
    rows = [job('senior', ['python', 'sql'], seniority='Senior'), job('entry', ['python', 'sql'], seniority='Entry-level'),
            job('gap', ['python', 'docker'], seniority='Entry-level')]
    assert [item['title'] for item in match_vacancies(rows, ['python', 'sql'])['ready']] == ['entry', 'senior', 'gap']


def add_vacancy(engine, source_id, profession='Data Engineer', seen_days_ago=1, **extra):
    now = database.now()
    row = {'source': 'himalayas', 'source_id': source_id, 'title': f'Data Engineer {source_id}', 'company': 'Acme',
           'url': f'https://himalayas.app/{source_id}', 'profession': profession, 'skills': ['python', 'sql', 'airflow'],
           'is_remote': True, 'worldwide': False, 'eligible_countries': ['KZ'], 'published_at': now,
           'first_seen_at': now, 'last_seen_at': now - timedelta(days=seen_days_ago), **extra}
    with engine.begin() as connection:
        connection.execute(sa.insert(database.vacancies), row)


def test_endpoint_returns_recent_vacancies_open_to_kazakhstan(client, isolated_db):
    add_vacancy(isolated_db, 'kz')
    add_vacancy(isolated_db, 'worldwide', eligible_countries=[], worldwide=True)
    add_vacancy(isolated_db, 'us-only', eligible_countries=['US'])
    add_vacancy(isolated_db, 'stale', seen_days_ago=45)
    add_vacancy(isolated_db, 'other-role', profession='Data Analyst')
    response = client.post('/vacancies/matches', json={'profession': 'Data Engineer', 'skills': ['Python', 'SQL']})
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body['profession'], body['total'], body['days']) == ('Data Engineer', 2, 30)
    assert sorted(item['url'].rsplit('/', 1)[1] for item in body['ready']) == ['kz', 'worldwide']
    assert body['ready'][0]['missing_skills'] == ['airflow'] and body['almost'] == []


def test_endpoint_reports_unavailable_database(client, monkeypatch):
    def fail(*args):
        raise sa.exc.OperationalError('select', {}, Exception('down'))
    monkeypatch.setattr(database, 'list_recent_vacancies', fail)
    response = client.post('/vacancies/matches', json={'profession': 'Data Engineer', 'skills': ['Python']})
    assert response.status_code == 503


def test_endpoint_validates_input(client):
    assert client.post('/vacancies/matches', json={'profession': '', 'skills': []}).status_code == 422
    assert client.post('/vacancies/matches', json={'profession': 'Data Engineer', 'skills': [], 'country': 'US'}).status_code == 422
