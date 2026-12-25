"""What saving a recommendation writes, and state/progress integrity for save_recommendation_session."""
from uuid import uuid4

import sqlalchemy as sa

from api import auth
from application.market_profiles import build_profiles
from infrastructure import account_store, content_store, database, tables
import main
from scripts.bench_recommend import synthetic_vacancy_rows


def test_signed_in_live_recommendation_preserves_history_state_and_progress_updates(client, isolated_db, monkeypatch):
    user_id = str(uuid4())
    monkeypatch.setattr(auth, 'verify_access_token', lambda _token: {'id': user_id, 'display_name': 'Live User'})

    profiles = build_profiles(synthetic_vacancy_rows())

    class _Market:
        def get(self):
            return profiles

    all_skills = sorted({skill for item in profiles.values() for skill in item.shares})
    content_store.upsert_skill_courses([
        (skill, 'en', [{'title': f'{skill} 101', 'platform': 'Coursera', 'rating': 4.8,
                        'reviews': 100, 'course_url': f'https://example.com/{skill}'}])
        for skill in all_skills
    ])
    monkeypatch.setitem(main.app.state.runtime.instances, 'market', _Market())

    insert_statements = 0

    def count_inserts(_conn, _cursor, statement, _params, _context, _executemany):
        nonlocal insert_statements
        if statement.lstrip().upper().startswith('INSERT') and 'usage_events' not in statement:  # usage events are written on their own thread
            insert_statements += 1

    # Ensure user exists first so only POST /recommend inserts are counted.
    account_store.ensure_user({'id': user_id, 'display_name': 'Live User'})
    sa.event.listen(isolated_db, 'before_cursor_execute', count_inserts)
    try:
        headers = {'Authorization': 'Bearer signed-in-user'}
        resp = client.post('/recommend', json={'skills': ['Python', 'SQL'], 'lang': 'en'}, headers=headers)
    finally:
        sa.event.remove(isolated_db, 'before_cursor_execute', count_inserts)

    assert resp.status_code == 200, resp.text
    assert insert_statements == 1  # the result itself; a known user is not written again

    result = resp.json()
    session_id = result['session_id']
    headers = {'Authorization': 'Bearer signed-in-user'}

    history = client.get('/recommendation/history', headers=headers).json()['items']
    assert len(history) == 1
    assert history[0]['id'] == session_id
    assert history[0]['top_profession'] == result['top_profession']
    # A list of results carries what it shows, not the results themselves.
    light = history[0]['results']
    assert light['final_scores'] == result['final_scores'] and light['_formData']['skills'] == ['Python', 'SQL']
    assert set(light) == {'session_id', 'top_profession', 'final_scores', '_formData'}

    state = client.get(f'/recommendation/{session_id}/state', headers=headers).json()
    assert state == {'results': result, 'progress': {}, 'filters': {}}

    categories = list(result['roadmap_with_courses'])
    first_cat = categories[0]
    first_skill = next(iter(result['roadmap_with_courses'][first_cat]))
    reversed_cats = list(reversed(categories))
    skill_order = list(reversed(result['roadmap_with_courses'][first_cat]))
    progress_payload = {
        'doneSkills': [f'{first_cat}::{first_skill}'],
        'categoryOrder': reversed_cats,
        'skillOrders': {first_cat: skill_order},
        'selectedProfession': result['alternative_profession'],
    }
    prog_resp = client.put(f'/recommendation/{session_id}/progress', json=progress_payload, headers=headers)
    assert prog_resp.status_code == 200

    updated_state = client.get(f'/recommendation/{session_id}/state', headers=headers).json()
    assert updated_state['progress'] == {**progress_payload, 'priority': [], 'weeklyHours': None, 'remindWeekly': False}


def test_a_result_is_one_row_and_old_results_go(isolated_db, monkeypatch):
    monkeypatch.setattr(account_store, 'MAX_RECOMMENDATIONS', 3)
    owner, other = str(uuid4()), str(uuid4())
    for user_id in (owner, other):
        account_store.ensure_user({'id': user_id, 'display_name': 'Someone'})
    saved = []
    for user_id in (other, *[owner] * 5):
        saved.append(str(uuid4()))
        account_store.save_recommendation_session(session_id=saved[-1], user_id=user_id, profile={'skills': ['sql']},
                                             result_payload={'top_profession': 'Data Analyst', 'final_scores': {'Data Analyst': 1.0}})
    assert [item['id'] for item in account_store.list_recommendation_history(owner, limit=100)] == saved[:2:-1]
    assert [item['id'] for item in account_store.list_recommendation_history(other)] == saved[:1]
    with database.get_connection() as conn:
        for table in (tables.scores, tables.gaps, tables.roadmap, tables.course_progress):
            assert conn.scalar(sa.select(sa.func.count()).select_from(table)) == 0


def test_progress_has_limits_a_person_never_reaches(client):
    def put(**progress):
        return client.put(f'/recommendation/{uuid4()}/progress', json=progress).status_code
    assert put(doneSkills=['a::b'] * 500, categoryOrder=['a'] * 50) != 422
    assert put(doneSkills=['a::b'] * 501) == put(categoryOrder=['a'] * 51) == put(doneSkills=['x' * 321]) == 422
    assert put(skillOrders={str(n): [] for n in range(51)}) == put(skillOrders={'a': ['b'] * 501}) == 422
