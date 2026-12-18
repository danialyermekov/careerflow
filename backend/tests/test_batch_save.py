"""Batch persistence parity, statement count, and state/progress integrity for save_recommendation_session."""
from uuid import uuid4

import sqlalchemy as sa

from api import auth
from application.market_profiles import build_profiles
from infrastructure import database
import main
from scripts.bench_recommend import synthetic_vacancy_rows


def _legacy_row_by_row_save(*, session_id, user_id, profile, result_payload, context, roadmaps_by_profession, roadmap_with_courses):
    """Reference single-row implementation used to verify 100% row and ordering parity."""
    with database.get_connection() as conn:
        conn.execute(database.sessions.insert().values(
            id=session_id, user_id=user_id, top_profession=result_payload['top_profession'],
            alternative_profession=result_payload.get('alternative_profession'), profile_json=profile,
            result_json=result_payload, context=context, progress_json={},
            created_at=database.now(), updated_at=database.now()))
        for profession, score in result_payload.get('final_scores', {}).items():
            demand = result_payload.get('demand_scores', {}).get(profession, {})
            conn.execute(database.scores.insert().values(
                session_id=session_id, profession=profession, final_score=score,
                skill_score=result_payload.get('skill_scores', {}).get(profession),
                trend_score=demand.get('trend_score'), market_share=demand.get('market_share'),
                predicted_vacancies=demand.get('vacancies', demand.get('predicted_vacancies'))))
        for profession, summary in roadmaps_by_profession.items():
            missing = {(category, skill) for category, skills in summary.get('gap', {}).items() for skill in skills}
            for category, skills in summary.get('full', {}).items():
                for skill in dict.fromkeys(skills):
                    conn.execute(database.gaps.insert().values(
                        session_id=session_id, profession=profession, category=category,
                        skill=skill, is_missing=(category, skill) in missing))
        for category_position, (category, skills) in enumerate(roadmap_with_courses.items()):
            for position, (skill, data) in enumerate(skills.items()):
                courses = data.get('courses', [])
                conn.execute(database.roadmap.insert().values(
                    session_id=session_id, profession=result_payload['top_profession'], category=category,
                    skill=skill, category_position=category_position, position=position,
                    is_done=False, courses_json=courses))
                seen = set()
                for course in courses:
                    key = (course.get('title', ''), course.get('platform') or '')
                    if key in seen:
                        continue
                    seen.add(key)
                    conn.execute(database.course_progress.insert().values(
                        session_id=session_id, category=category, skill=skill,
                        course_title=key[0], platform=key[1], course_url=course.get('course_url'),
                        is_started=False, is_completed=False))


def _snapshot_session_rows(conn: sa.Connection, session_id: str) -> dict[str, list[dict]]:
    def fetch(table):
        rows = conn.execute(sa.select(table).where(table.c.session_id == session_id).order_by(table.c.id)).mappings().all()
        return [{k: v for k, v in dict(row).items() if k not in {'id', 'session_id'}} for row in rows]

    return {
        'scores': fetch(database.scores),
        'gaps': fetch(database.gaps),
        'roadmap': fetch(database.roadmap),
        'course_progress': fetch(database.course_progress),
    }


def test_batch_save_matches_legacy_row_by_row_output_and_executes_at_most_five_inserts(isolated_db):
    user_id = str(uuid4())
    database.ensure_user({'id': user_id, 'display_name': 'Parity User'})

    dup_course = {'title': 'SQL Mastery', 'platform': 'Coursera', 'course_url': 'https://example.com/sql'}
    second_course = {'title': 'Practical SQL', 'platform': 'Stepik', 'course_url': 'https://example.com/sql-2'}
    roadmap_with_courses = {
        'programming': {
            'python': {'courses': [{'title': 'Python Pro', 'platform': 'Stepik', 'course_url': 'https://example.com/py'}]},
            'sql': {'courses': [dup_course, dup_course, second_course]},
        },
        'libraries': {
            'pandas': {'courses': []},
        },
    }
    roadmaps_by_profession = {
        'Data Scientist': {
            'full': {'programming': ['python', 'sql', 'python'], 'libraries': ['pandas', 'numpy']},
            'gap': {'programming': ['python', 'sql'], 'libraries': ['pandas']},
            'roadmap_with_courses': roadmap_with_courses,
        },
        'Data Engineer': {
            'full': {'programming': ['python', 'sql'], 'libraries': ['spark', 'airflow']},
            'gap': {'libraries': ['spark', 'airflow']},
            'roadmap_with_courses': {},
        },
    }
    payload = {
        'top_profession': 'Data Scientist',
        'alternative_profession': 'Data Engineer',
        'final_scores': {'Data Scientist': 0.91, 'Data Engineer': 0.74},
        'skill_scores': {'Data Scientist': 0.88, 'Data Engineer': 0.69},
        'demand_scores': {
            'Data Scientist': {'market_share': 0.35, 'vacancies': 42},
            'Data Engineer': {'market_share': 0.65, 'predicted_vacancies': 78, 'trend_score': 0.5},
        },
    }
    profile = {'skills': ['NumPy'], 'lang': 'en'}

    legacy_id = str(uuid4())
    batch_id = str(uuid4())
    _legacy_row_by_row_save(
        session_id=legacy_id, user_id=user_id, profile=profile, result_payload={**payload, 'session_id': legacy_id},
        context='ctx', roadmaps_by_profession=roadmaps_by_profession, roadmap_with_courses=roadmap_with_courses,
    )

    executed_inserts: list[str] = []

    def count_sql(_conn, _cursor, statement, _params, _context, _executemany):
        if statement.lstrip().upper().startswith('INSERT') and 'usage_events' not in statement:  # usage events are written on their own thread
            executed_inserts.append(statement)

    sa.event.listen(isolated_db, 'before_cursor_execute', count_sql)
    try:
        database.save_recommendation_session(
            session_id=batch_id, user_id=user_id, profile=profile, result_payload={**payload, 'session_id': batch_id},
            context='ctx', roadmaps_by_profession=roadmaps_by_profession, roadmap_with_courses=roadmap_with_courses,
        )
    finally:
        sa.event.remove(isolated_db, 'before_cursor_execute', count_sql)

    assert len(executed_inserts) == 5

    with database.get_connection() as conn:
        assert _snapshot_session_rows(conn, batch_id) == _snapshot_session_rows(conn, legacy_id)


def test_signed_in_live_recommendation_preserves_history_state_and_progress_updates(client, isolated_db, monkeypatch):
    user_id = str(uuid4())
    monkeypatch.setattr(auth, 'verify_access_token', lambda _token: {'id': user_id, 'display_name': 'Live User'})

    profiles = build_profiles(synthetic_vacancy_rows())

    class _Market:
        def get(self):
            return profiles

    all_skills = sorted({skill for item in profiles.values() for skill in item.shares})
    database.upsert_skill_courses([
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

    # Ensure user exists first so only POST /recommend inserts are counted (1 ensure_user upsert + <= 5 save inserts).
    database.ensure_user({'id': user_id, 'display_name': 'Live User'})
    sa.event.listen(isolated_db, 'before_cursor_execute', count_inserts)
    try:
        headers = {'Authorization': 'Bearer signed-in-user'}
        resp = client.post('/recommend', json={'skills': ['Python', 'SQL'], 'lang': 'en'}, headers=headers)
    finally:
        sa.event.remove(isolated_db, 'before_cursor_execute', count_inserts)

    assert resp.status_code == 200, resp.text
    # 1 ensure_user INSERT..ON CONFLICT + 5 batch INSERTs in save_recommendation_session (down from ~185).
    assert insert_statements == 6

    result = resp.json()
    session_id = result['session_id']
    headers = {'Authorization': 'Bearer signed-in-user'}

    history = client.get('/recommendation/history', headers=headers).json()['items']
    assert len(history) == 1
    assert history[0]['id'] == session_id
    assert history[0]['top_profession'] == result['top_profession']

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

    with database.get_connection() as conn:
        done_rows = conn.execute(
            sa.select(database.roadmap.c.category, database.roadmap.c.skill, database.roadmap.c.category_position, database.roadmap.c.position)
            .where(database.roadmap.c.session_id == session_id, database.roadmap.c.is_done.is_(True))
        ).all()
        assert len(done_rows) == 1
        assert (done_rows[0].category, done_rows[0].skill) == (first_cat, first_skill)
        assert done_rows[0].category_position == reversed_cats.index(first_cat)
        assert done_rows[0].position == skill_order.index(first_skill)
        course_count = conn.scalar(
            sa.select(sa.func.count()).select_from(database.course_progress)
            .where(database.course_progress.c.session_id == session_id)
        )
        assert course_count and course_count > 0


def test_batch_save_handles_empty_roadmap_without_empty_inserts(isolated_db):
    user_id = str(uuid4())
    session_id = str(uuid4())
    database.ensure_user({'id': user_id, 'display_name': 'Full Coverage User'})

    database.save_recommendation_session(
        session_id=session_id,
        user_id=user_id,
        profile={'skills': ['python', 'sql'], 'lang': 'en'},
        result_payload={'top_profession': 'Data Analyst', 'final_scores': {'Data Analyst': 1.0}},
        context='All skills covered',
        roadmaps_by_profession={'Data Analyst': {'full': {'programming': ['python', 'sql']}, 'gap': {}}},
        roadmap_with_courses={},
    )

    state = database.get_recommendation_state(session_id=session_id, user_id=user_id)
    assert state is not None
    assert state['results']['top_profession'] == 'Data Analyst'
    with database.get_connection() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(database.roadmap).where(database.roadmap.c.session_id == session_id)) == 0
        assert conn.scalar(sa.select(sa.func.count()).select_from(database.course_progress).where(database.course_progress.c.session_id == session_id)) == 0
