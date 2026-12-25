"""Vacancies matched against a user's skills: the matching rules and the /vacancies/matches endpoint."""
from datetime import timedelta

import sqlalchemy as sa

from application.vacancy_matches import canonical_skills, match_vacancies
from infrastructure import database, market_store, tables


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


def test_returns_all_matching_vacancies_without_truncating_at_six():
    rows = ([job(f'ready-{i}', ['python', 'sql']) for i in range(14)]
            + [job(f'almost-{i}', ['python', 'airflow', 'spark']) for i in range(11)])
    result = match_vacancies(rows, ['python', 'sql'])
    assert result['total'] == 25
    assert len(result['ready']) == 14
    assert len(result['almost']) == 11
    assert result['market']['sample'] == 25


def add_vacancy(engine, source_id, profession='Data Engineer', seen_days_ago=1, **extra):
    now = database.now()
    row = {'source': 'himalayas', 'source_id': source_id, 'title': f'Data Engineer {source_id}', 'company': 'Acme',
           'url': f'https://himalayas.app/{source_id}', 'profession': profession, 'skills': ['python', 'sql', 'airflow'],
           'is_remote': True, 'worldwide': False, 'eligible_countries': ['KZ'], 'published_at': now,
           'first_seen_at': now, 'last_seen_at': now - timedelta(days=seen_days_ago), **extra}
    with engine.begin() as connection:
        connection.execute(sa.insert(tables.vacancies), row)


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
    # The posting's id comes back so a card can add it to the application tracker.
    assert sorted(item['source_id'] for item in body['ready']) == ['kz', 'worldwide']


def test_endpoint_reports_unavailable_database(client, monkeypatch):
    def fail(*args):
        raise sa.exc.OperationalError('select', {}, Exception('down'))
    monkeypatch.setattr(market_store, 'list_recent_vacancies', fail)
    response = client.post('/vacancies/matches', json={'profession': 'Data Engineer', 'skills': ['Python']})
    assert response.status_code == 503


def test_endpoint_validates_input(client):
    assert client.post('/vacancies/matches', json={'profession': '', 'skills': []}).status_code == 422
    assert client.post('/vacancies/matches', json={'profession': 'Data Engineer', 'skills': [], 'country': 'US'}).status_code == 422


def test_market_profile_weights_coverage_by_how_often_skills_are_asked():
    rows = [job(f'j{i}', skills) for i, skills in enumerate(
        [['python', 'sql']] * 6 + [['python', 'airflow']] * 3 + [['sql', 'kafka']] + [['rust', 'sql']] * 0)]
    market = match_vacancies(rows, ['Python'])['market']
    assert market['sample'] == 10 and market['reliable'] is False
    assert market['skills'] == [
        {'skill': 'python', 'share': 0.9, 'known': True, 'vacancies': 9, 'unlocks': 0},
        {'skill': 'sql', 'share': 0.7, 'known': False, 'vacancies': 7, 'unlocks': 6},
        {'skill': 'airflow', 'share': 0.3, 'known': False, 'vacancies': 3, 'unlocks': 3},
        {'skill': 'kafka', 'share': 0.1, 'known': False, 'vacancies': 1, 'unlocks': 0}]
    assert market['coverage'] == round(0.9 / 2.0, 3)


def test_market_profile_drops_rare_skills_and_handles_no_data():
    rows = [job(f'j{i}', ['python', 'sql']) for i in range(30)] + [job('rare', ['python', 'rust'])]
    market = match_vacancies(rows, ['Python', 'SQL'])['market']
    assert market['reliable'] is True and market['coverage'] == 1.0
    assert [item['skill'] for item in market['skills']] == ['python', 'sql']
    assert match_vacancies([], ['Python'])['market'] == {'sample': 0, 'reliable': False, 'coverage': None, 'skills': []}


def test_unlocks_count_only_vacancies_where_the_skill_is_the_single_gap():
    rows = [job('a', ['python', 'tableau']), job('b', ['python', 'tableau', 'etl']), job('c', ['sql', 'tableau']),
            job('d', ['tableau'])]  # too few recognised skills to count
    skills = {item['skill']: item for item in match_vacancies(rows, ['Python', 'SQL'])['market']['skills']}
    assert (skills['tableau']['vacancies'], skills['tableau']['unlocks']) == (4, 2)
    assert (skills['etl']['vacancies'], skills['etl']['unlocks']) == (1, 0)


def test_breakdown_by_seniority_place_and_source():
    rows = [job('a', ['python', 'sql'], seniority='Entry-level', location_country='KZ'),
            job('b', ['python', 'sql'], seniority='Intern'), job('c', ['python', 'sql'], seniority='Senior', source='freehire'),
            job('d', ['python', 'sql'], seniority='Director'), job('e', ['python', 'sql'])]
    assert match_vacancies(rows, ['Python'])['breakdown'] == {
        'seniority': {'junior': 2, 'senior': 1, 'lead': 1, 'unknown': 1},
        'place': {'country': 1, 'remote': 4},
        'sources': {'himalayas': 4, 'freehire': 1}}


def test_endpoint_names_every_city_of_a_job(client, isolated_db):
    for city in ('almaty', 'astana'):
        add_vacancy(isolated_db, city, company='Acme', title='Data Engineer', location_country='KZ', location_city=city, is_remote=False, work_format='office')
    item, = client.post('/vacancies/matches', json={'profession': 'Data Engineer', 'skills': ['Python', 'SQL', 'Airflow']}).json()['ready']
    assert {item['location_city'], *item['other_cities']} == {'almaty', 'astana'} and len(item['other_cities']) == 1
    assert item['work_format'] == 'office'


def test_endpoint_returns_breakdown(client, isolated_db):
    add_vacancy(isolated_db, 'kz', location_country='KZ', seniority='Mid-level', is_remote=False)
    add_vacancy(isolated_db, 'remote', worldwide=True)
    body = client.post('/vacancies/matches', json={'profession': 'Data Engineer', 'skills': ['Python']}).json()
    assert body['breakdown']['place'] == {'country': 1, 'remote': 1}
    assert body['breakdown']['seniority'] == {'middle': 1, 'unknown': 1}
    assert {item['skill']: item['unlocks'] for item in body['market']['skills']} == {'python': 0, 'sql': 0, 'airflow': 0}



def test_what_a_person_types_is_read_as_a_person_means_it():
    from application.vacancy_matches import known_skills, unrecognized_skills
    assert known_skills(['React']) == {'react.js', 'javascript', 'html', 'css'}
    assert known_skills(['Django', 'MySQL']) == {'django', 'python', 'mysql', 'sql'}
    assert known_skills(['mysql 8']) == known_skills(['MySQL'])
    assert canonical_skills(['React']) == {'react.js'}  # a vacancy or a search means what it names
    for typed, skills in {'тестирование': {'manual testing'}, 'QA': {'manual testing'}, 'сети': {'networking'}, 'вёрстка': {'html', 'css'},
                          'базы данных': {'sql'}, 'illustrator': {'adobe illustrator'}, 'elk': {'elasticsearch'}, 'swiftui': {'swift'},
                          'кафка': {'kafka'}, 'постман': {'postman'}, 'UI/UX': {'prototyping'}}.items():
        assert canonical_skills([typed]) == skills, typed
    wishes = ['не знаю python', 'хочу изучить Python', 'без опыта в SQL', "don't know Java", 'переговоры']
    assert canonical_skills(wishes) == set() and unrecognized_skills(wishes) == wishes
    assert canonical_skills(['Python, SQL, хочу выучить Go']) == {'python', 'sql'}
    assert canonical_skills(['научный Python', 'опыт работы с SQL']) == {'python', 'sql'}


def test_every_skill_name_in_the_tables_about_skills_is_a_known_one():
    from application.learning_path import PREREQUISITES
    from application.market_profiles import ALTERNATIVES, LANGUAGES
    from application.vacancy_matches import IMPLIED
    from domain.skill_synonyms import FIELD_SYNONYMS, SKILL_SYNONYMS
    from ingestion.classify import SKILL_PATTERNS
    named = {skill for table in (IMPLIED, PREREQUISITES) for skill, others in table.items() for skill in (skill, *others)}
    named |= {skill for group in (*ALTERNATIVES, LANGUAGES) for way in group for skill in way} | set(SKILL_SYNONYMS)
    named |= {skill for found in FIELD_SYNONYMS.values() for skill in ((found,) if isinstance(found, str) else found)}
    assert named <= set(SKILL_PATTERNS)

    def before(skill, seen=()):
        assert skill not in seen, seen  # a circle would leave the order to chance
        for needed in PREREQUISITES.get(skill, ()):
            before(needed, (*seen, skill))
    for skill in PREREQUISITES:
        before(skill)


def test_a_misspelled_skill_is_asked_about_and_not_replaced():
    from application.vacancy_matches import similar_skill
    assert {typed: similar_skill(typed) for typed in ('raect', 'pyhton', 'postgress', 'kuberntes', 'exel', 'переговоры', 'бухгалтерия', 'продажи', 'ab')} == {
        'raect': 'react.js', 'pyhton': 'python', 'postgress': 'postgresql', 'kuberntes': 'kubernetes', 'exel': 'excel',
        'переговоры': None, 'бухгалтерия': None, 'продажи': None, 'ab': None}
    assert canonical_skills(['raect']) == set()
