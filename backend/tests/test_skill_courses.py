"""Precomputed careerflow.skill_courses read path, fallbacks, ingestion population, and lazy model loading."""
from datetime import datetime, timezone

from fastapi.testclient import TestClient
import sqlalchemy as sa

from application.market_profiles import build_profiles
from application.runtime import Runtime
from conftest import DummyCourseFinder, DummyDemand, DummyLLM, DummySkillMatcher, NoMarket, TEST_PROFILE
from infrastructure import content_store, database, guest_sessions, tables
from ingestion import courses as ingestion_courses
from ingestion.record import Vacancy
from ingestion.store import upsert
import main

LIVE_ROWS = (
    [{'profession': 'Frontend Developer', 'skills': ['react.js', 'javascript', 'css']}] * 30
    + [{'profession': 'Data Scientist', 'skills': ['python', 'sql', 'pandas']}] * 30
)


class _LiveMarket:
    def get(self):
        return build_profiles(LIVE_ROWS, min_jobs=25)


class _StubFinder:
    def __init__(self):
        self.calls: list[tuple[str, str]] = []

    def find_courses(self, skill: str, lang: str = 'en') -> list[dict]:
        self.calls.append((skill, lang))
        return [{
            'title': f'{skill} ({lang})',
            'platform': 'Stepik',
            'rating': 4.8,
            'reviews': 90,
            'course_url': f'https://example.com/{skill}/{lang}',
        }]

    def update_courses_by_filters(self, skills_gaps, lang='en', filters=None):
        self.calls.extend((skill, lang) for skill in skills_gaps)
        return {skill: self.find_courses(skill, lang) for skill in skills_gaps}


def test_recommend_reads_precomputed_courses_without_loading_ml_or_course_finder(isolated_db, monkeypatch):
    content_store.upsert_skill_courses([
        ('css', 'en', [{'title': 'Precomputed CSS', 'platform': 'Coursera', 'rating': 4.9,
                        'reviews': 200, 'course_url': 'https://example.com/css'}]),
        ('pandas', 'en', []),
        ('python', 'en', []),
        ('sql', 'en', []),
    ])

    runtime = Runtime()
    runtime.instances = {'llm': DummyLLM(), 'market': _LiveMarket()}

    def forbid_heavy(name: str):
        if name in {'skill_matcher', 'demand', 'course_finder'}:
            raise AssertionError(f'{name} must not be loaded when live profiles and skill_courses exist')
        return runtime.instances[name]

    monkeypatch.setattr(runtime, 'get', forbid_heavy)
    app = main.create_app()
    app.state.runtime = runtime
    guest_sessions.sessions.clear()

    with TestClient(app, headers={'X-Guest-Token': 'a' * 64}) as client:
        response = client.post('/recommend', json={'skills': ['JavaScript'], 'lang': 'en'})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['top_profession'] == 'Frontend Developer'
    assert body['roadmap_with_courses']['webframeworks']['css']['courses'][0]['title'] == 'Precomputed CSS'
    assert body['roadmaps_by_profession']['Data Scientist']['roadmap_with_courses']['libraries']['pandas']['courses'] == []


def test_missing_skill_falls_back_to_course_finder_and_persists_to_table(isolated_db):
    content_store.upsert_skill_courses([
        ('css', 'ru', [{'title': 'Stored CSS RU', 'platform': 'Stepik', 'rating': 4.7,
                        'reviews': 40, 'course_url': 'https://example.com/css-ru'}]),
    ])
    finder = _StubFinder()
    app = main.create_app()
    app.state.runtime.instances = {'llm': DummyLLM(), 'market': _LiveMarket(), 'course_finder': finder}
    guest_sessions.sessions.clear()

    with TestClient(app, headers={'X-Guest-Token': 'b' * 64}) as client:
        first = client.post('/recommend', json={'skills': ['React', 'JavaScript', 'Python', 'SQL'], 'lang': 'ru'})
        assert first.status_code == 200, first.text
        # 'css' was already in skill_courses; only missing 'pandas' should hit course_finder.
        assert finder.calls == [('pandas', 'ru')]

        finder.calls.clear()
        second = client.post('/recommend', json={'skills': ['React', 'JavaScript', 'Python', 'SQL'], 'lang': 'ru'})
        assert second.status_code == 200, second.text
        # Now 'pandas' was written back into skill_courses, so second request does zero course_finder lookups.
        assert finder.calls == []

    stored = content_store.get_skill_courses(['css', 'pandas'], 'ru')
    assert stored is not None
    assert stored['css'][0]['title'] == 'Stored CSS RU'
    assert stored['pandas'][0]['title'] == 'pandas (ru)'


def test_recommend_works_before_migration_when_skill_courses_table_is_missing(isolated_db, monkeypatch):
    tables.skill_courses.drop(isolated_db)
    finder = _StubFinder()
    app = main.create_app()
    app.state.runtime.instances = {'llm': DummyLLM(), 'market': _LiveMarket(), 'course_finder': finder}
    guest_sessions.sessions.clear()

    db_probes = 0
    original_get_skill_courses = content_store.get_skill_courses

    def counted_get(skills, lang):
        nonlocal db_probes
        db_probes += 1
        return original_get_skill_courses(skills, lang)

    monkeypatch.setattr(content_store, 'get_skill_courses', counted_get)

    with TestClient(app, headers={'X-Guest-Token': 'c' * 64}) as client:
        response = client.post('/recommend', json={'skills': ['JavaScript'], 'lang': 'en'})
        second = client.post('/recommend', json={'skills': ['JavaScript'], 'lang': 'en'})
    assert response.status_code == 200, response.text
    assert second.status_code == 200, second.text
    assert response.json()['roadmap_with_courses']['webframeworks']['css']['courses'][0]['title'] == 'css (en)'
    assert ('css', 'en') in finder.calls
    # Missing table backs off for 60s instead of probing an unmigrated table on every request.
    assert db_probes == 1


def test_legacy_models_and_course_filter_load_lazily(isolated_db, monkeypatch):
    instantiated: list[str] = []

    class LazyMatcher(DummySkillMatcher):
        def __init__(self):
            instantiated.append('skill_matcher')

    class LazyDemand(DummyDemand):
        def __init__(self):
            instantiated.append('demand')

    class LazyFinder(DummyCourseFinder):
        def __init__(self):
            super().__init__()
            instantiated.append('course_finder')

        def update_courses_by_filters(self, skills_gaps, lang='en', filters=None):
            return {skill: [{'title': f'Filtered {skill}', 'platform': 'Coursera', 'rating': 4.6,
                             'reviews': 15, 'course_url': 'https://example.com/f'}] for skill in skills_gaps}

    app = main.create_app()
    runtime = app.state.runtime
    runtime.instances = {'llm': DummyLLM(), 'market': _LiveMarket()}

    original_get = runtime.get

    def tracked_get(name: str):
        if name not in runtime.instances:
            if name == 'skill_matcher':
                runtime.instances[name] = LazyMatcher()
            elif name == 'demand':
                runtime.instances[name] = LazyDemand()
            elif name == 'course_finder':
                runtime.instances[name] = LazyFinder()
        return original_get(name)

    monkeypatch.setattr(runtime, 'get', tracked_get)
    content_store.upsert_skill_courses([
        (skill, 'en', []) for skill in ('react.js', 'javascript', 'css', 'python', 'sql', 'pandas')
    ])

    with TestClient(app, headers={'X-Guest-Token': 'd' * 64}) as client:
        # Live recommendation with precomputed courses loads none of the heavy services.
        live_resp = client.post('/recommend', json=TEST_PROFILE)
        assert live_resp.status_code == 200
        assert instantiated == []

        # /courses/filter lazily loads only course_finder, not legacy 2023 models.
        filter_resp = client.post('/courses/filter', json={'skills_gaps': ['docker'], 'lang': 'en', 'filters': {}})
        assert filter_resp.status_code == 200
        assert instantiated == ['course_finder']

        # When live market profiles are unavailable, fallback lazily loads skill_matcher and demand.
        runtime.instances['market'] = NoMarket()
        fallback_resp = client.post('/recommend', json=TEST_PROFILE)
        assert fallback_resp.status_code == 200
        assert set(instantiated) == {'course_finder', 'skill_matcher', 'demand'}


def test_ingestion_populates_skill_courses_for_market_skills_in_all_languages(isolated_db):
    stamp = datetime(2026, 12, 16, 2, 30, tzinfo=timezone.utc)
    vacancies = [
        Vacancy(
            source='freehire', source_id=f'fe-{idx}', title='Frontend Developer', company='Acme',
            url=f'https://example.com/fe/{idx}', profession='Frontend Developer',
            skills=('react.js', 'typescript'), location_country='KZ', is_remote=False, worldwide=False,
            eligible_countries=('KZ',),
        )
        for idx in range(30)
    ] + [
        # Below MIN_JOBS (25): should not enter market profiles or skill_courses.
        Vacancy(
            source='freehire', source_id=f'qa-{idx}', title='QA Engineer', company='Acme',
            url=f'https://example.com/qa/{idx}', profession='QA Engineer',
            skills=('selenium',), location_country='KZ', is_remote=False, worldwide=False,
            eligible_countries=('KZ',),
        )
        for idx in range(5)
    ]

    finder = _StubFinder()
    with database.get_connection() as conn:
        upsert(conn, vacancies, stamp)
        written = ingestion_courses.refresh(conn, ('KZ',), stamp, finder=finder)

    assert written == 2 * 3  # 2 market skills ('react.js', 'typescript') * 3 languages
    with database.get_connection() as conn:
        rows = conn.execute(sa.select(tables.skill_courses.c.skill, tables.skill_courses.c.lang)).all()
    assert sorted((row.skill, row.lang) for row in rows) == [
        (skill, lang) for skill in ('react.js', 'typescript') for lang in ('en', 'kk', 'ru')
    ]


def test_unloaded_course_catalog_answers_at_once_and_fills_missing_courses_in_background(isolated_db, monkeypatch):
    content_store.upsert_skill_courses([('css', 'en', [{'title': 'Stored CSS', 'platform': 'Stepik', 'rating': 4.7,
                                                   'reviews': 40, 'course_url': 'https://example.com/css'}])])
    finder = _StubFinder()
    app = main.create_app()
    runtime = app.state.runtime
    runtime.instances = {'llm': DummyLLM(), 'market': _LiveMarket()}
    threads = []
    original_fill = runtime.fill_courses_in_background

    def tracked_fill(skills, lang, store):
        # Loading the catalog must never happen on the request thread.
        monkeypatch.setitem(runtime.instances, 'course_finder', finder)
        thread = original_fill(skills, lang, store)
        threads.append(thread)
        return thread

    monkeypatch.setattr(runtime, 'fill_courses_in_background', tracked_fill)
    guest_sessions.sessions.clear()

    with TestClient(app, headers={'X-Guest-Token': 'd' * 64}) as client:
        first = client.post('/recommend', json={'skills': ['JavaScript', 'Python', 'SQL'], 'lang': 'en'})
        assert first.status_code == 200, first.text
        body = first.json()
        frontend = body['roadmaps_by_profession']['Frontend Developer']['roadmap_with_courses']
        assert frontend['webframeworks']['css']['courses'][0]['title'] == 'Stored CSS'
        # 'pandas' is not stored yet: the answer leaves it without courses instead of waiting for the catalog.
        assert body['roadmaps_by_profession']['Data Scientist']['roadmap_with_courses']['libraries']['pandas']['courses'] == []
        assert len(threads) == 1
        threads[0].join(timeout=5)

        second = client.post('/recommend', json={'skills': ['JavaScript', 'Python', 'SQL'], 'lang': 'en'})
        pandas = second.json()['roadmaps_by_profession']['Data Scientist']['roadmap_with_courses']['libraries']['pandas']
        assert pandas['courses'][0]['title'] == 'pandas (en)'
    assert content_store.get_skill_courses(['pandas'], 'en')['pandas'][0]['title'] == 'pandas (en)'
    assert finder.calls == [('react.js', 'en'), ('pandas', 'en')]


def test_background_fill_skips_skills_already_being_filled(monkeypatch):
    runtime = Runtime()
    started = []

    class SlowFinder(_StubFinder):
        def find_courses(self, skill, lang='en'):
            started.append(skill)
            return []

    runtime.instances = {'course_finder': SlowFinder()}
    runtime._pending_courses.add(('sql', 'en'))
    thread = runtime.fill_courses_in_background(['sql', 'git', 'git'], 'en', store=False)
    assert thread is not None
    thread.join(timeout=5)
    assert started == ['git']
    assert runtime.fill_courses_in_background(['sql'], 'en', store=False) is None
    assert ('git', 'en') not in runtime._pending_courses


def test_a_step_takes_the_free_course_of_another_language_before_none(isolated_db):
    from application.course_lookup import fill_from_other_languages, not_paid
    content_store.upsert_skill_courses([
        ('css', 'kk', [{'title': 'Paid', 'price_type': 'paid'}]), ('css', 'ru', [{'title': 'CSS по-русски', 'price_type': 'free'}]),
        ('git', 'kk', [{'title': 'Git қазақша', 'price_type': 'free'}]), ('git', 'ru', [{'title': 'Git', 'price_type': 'free'}]),
        ('sql', 'ru', []), ('sql', 'en', [{'title': 'SQL', 'price_type': 'free'}])])
    own = not_paid(content_store.get_skill_courses(['css', 'git', 'sql'], 'kk'))
    found = fill_from_other_languages(['css', 'git', 'sql', 'go'], own, 'kk')
    assert {skill: [course['title'] for course in courses] for skill, courses in found.items()} == {
        'css': ['CSS по-русски'], 'git': ['Git қазақша'], 'sql': ['SQL']}
