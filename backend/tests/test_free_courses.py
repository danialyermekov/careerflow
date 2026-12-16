"""Weekly free-course refresh: hand-picked list, Stepik and Coursera filters, the choice per language."""
import urllib.error
from datetime import datetime, timezone

import pytest
import sqlalchemy as sa

import main as app_main
from infrastructure import database
from ingestion import courses as ingestion_courses
from ingestion import free_courses as fc
from ingestion.classify import SKILL_PATTERNS
from ingestion.record import Vacancy
from ingestion.store import upsert

CHECKED = '2026-12-17'


def test_hand_picked_list_uses_canonical_skills_and_valid_fields():
    items = fc.load_curated()
    assert len(items) >= 60
    for item in items:
        assert item['skills'] and set(item['skills']) <= set(SKILL_PATTERNS), item['title']
        assert item['url'].startswith('https://'), item['url']
        assert item['language'] in fc.LANGUAGES
        assert item['level'] in {'Beginner', 'Intermediate', 'Advanced', 'Mixed'}
        assert item['title'].strip() and item['description'].strip() and item['platform'].strip()
    pairs = [(skill, item['url']) for item in items for skill in item['skills']]
    assert len(pairs) == len(set(pairs))


def test_dead_hand_picked_links_are_dropped_and_courses_are_marked_free():
    items = [
        {'skills': ['git'], 'title': 'Alive', 'platform': 'A', 'url': 'https://a.example/', 'language': 'en',
         'level': 'Beginner', 'description': 'd'},
        {'skills': ['git', 'linux'], 'title': 'Dead', 'platform': 'B', 'url': 'https://b.example/', 'language': 'en',
         'level': 'Beginner', 'description': 'd'},
    ]
    found = fc.curated_courses(items, CHECKED, alive=lambda url: 'a.example' in url)
    assert [course['title'] for course in found['git']] == ['Alive']
    assert 'linux' not in found
    assert found['git'][0]['price_type'] == 'free' and found['git'][0]['checked_at'] == CHECKED


@pytest.mark.parametrize('outcome, alive', [(200, True), (403, True), (404, False), (410, False)])
def test_link_check_drops_only_links_that_are_gone(outcome, alive):
    assert fc.link_alive('https://x.example/', opener=lambda url: outcome) is alive


def test_link_check_gives_a_second_chance_to_network_errors(monkeypatch):
    monkeypatch.setattr(fc.time, 'sleep', lambda seconds: None)
    calls = []

    def flaky(url):
        calls.append(url)
        if len(calls) == 1:
            raise urllib.error.URLError('reset')
        return 200
    assert fc.link_alive('https://x.example/', opener=flaky) is True

    def down(url):
        raise urllib.error.URLError('no host')
    assert fc.link_alive('https://x.example/', opener=down) is False


def _stepik_course(course_id, title, *, paid=False, language='ru', average=4.8, count=200, learners=5000, archived=False):
    return {'id': course_id, 'title': title, 'is_paid': paid, 'is_public': True, 'is_active': True,
            'is_archived': archived, 'readiness': 1.0, 'language': language, 'learners_count': learners,
            'review_summary': course_id * 10, 'difficulty': 'easy', 'with_certificate': True, 'summary': 's',
            'canonical_url': f'https://stepik.org/course/{course_id}/', '_average': average, '_count': count}


def _fake_stepik(courses):
    by_id = {course['id']: course for course in courses}

    def get_json(url):
        if '/search-results?' in url:
            return {'meta': {'has_next': False},
                    'search-results': [{'course': course_id, 'course_title': c['title']} for course_id, c in by_id.items()]}
        if '/courses?' in url:
            return {'courses': [{k: v for k, v in course.items() if not k.startswith('_')} for course in courses]}
        if '/course-review-summaries?' in url:
            return {'course-review-summaries': [{'course': c['id'], 'average': c['_average'], 'count': c['_count']}
                                                  for c in courses]}
        raise AssertionError(url)
    return fc.Stepik(get_json=get_json, pause=0)


def test_stepik_keeps_free_well_rated_courses_whose_title_names_the_skill():
    stepik = _fake_stepik([
        _stepik_course(1, 'Основы SQL', average=4.6, count=50),
        _stepik_course(2, 'Интерактивный тренажёр по SQL', average=4.9, count=5000),
        _stepik_course(3, 'SQL для профи', paid=True),
        _stepik_course(4, 'Поколение Python'),  # found by search, but the title is not about SQL
        _stepik_course(5, 'SQL на английском', language='en'),
        _stepik_course(6, 'Сырой курс по SQL', average=3.1, count=40, learners=100),
        _stepik_course(7, 'Архивный SQL', archived=True),
        _stepik_course(8, '[Архив] Старый SQL'),
    ])
    found = stepik.courses('sql', 'ru', CHECKED)
    assert [course['title'] for course in found] == ['Интерактивный тренажёр по SQL', 'Основы SQL']
    assert found[0]['platform'] == 'Stepik' and found[0]['level'] == 'Beginner' and found[0]['reviews'] == 5000
    assert found[0]['course_url'] == 'https://stepik.org/course/2/'


def test_coursera_keeps_university_courses_without_projects_and_puts_title_starts_first():
    rows = [
        {'id': 'a', 'name': 'Containers with Docker', 'slug': 'containers-docker', 'courseType': 'v2.ondemand',
         'primaryLanguages': ['en'], 'partnerIds': ['1'], 'description': 'University course.'},
        {'id': 'b', 'name': 'Docker Basics', 'slug': 'docker-basics', 'courseType': 'v2.ondemand',
         'primaryLanguages': ['en'], 'partnerIds': ['1'], 'description': 'University course.'},
        {'id': 'c', 'name': 'Docker in an hour', 'slug': 'docker-project', 'courseType': 'v2.ondemand',
         'primaryLanguages': ['en'], 'partnerIds': ['1'], 'description': 'A guided project.'},
        {'id': 'd', 'name': 'Docker by a vendor', 'slug': 'docker-vendor', 'courseType': 'v2.ondemand',
         'primaryLanguages': ['en'], 'partnerIds': ['2'], 'description': 'Vendor course.'},
        {'id': 'e', 'name': 'Docker capstone', 'slug': 'docker-capstone', 'courseType': 'v2.capstone',
         'primaryLanguages': ['en'], 'partnerIds': ['1'], 'description': 'Capstone.'},
    ]

    def get_json(url):
        if '/courses.v1?' in url:
            return {'elements': rows, 'paging': {}}
        if '/partners.v1?' in url:
            return {'elements': [{'id': '1', 'shortName': 'umich'}, {'id': '2', 'shortName': 'packt'}]}
        raise AssertionError(url)
    catalog = fc.coursera_catalog(get_json=get_json, pause=0)
    assert [row['id'] for row in catalog] == ['a', 'b']
    found = fc.coursera_courses(catalog, 'docker', 'en', CHECKED)
    assert [course['title'] for course in found] == ['Docker Basics', 'Containers with Docker']
    assert found[0]['course_url'] == 'https://www.coursera.org/learn/docker-basics'
    assert found[0]['access'] == 'audit' and found[0]['price_type'] == 'free'
    assert fc.coursera_courses(catalog, 'docker', 'ru', CHECKED) == []
    side_topic = [{**catalog[0], 'name': 'Building Rust Docker Services with Cargo'}]
    assert fc.coursera_courses(side_topic, 'docker', 'en', CHECKED) == []


def _free(title, language):
    return fc._course(title, 'P', f'https://example.com/{title}', language, 'Beginner', False, '', CHECKED)


def test_choice_prefers_the_reader_language_then_hand_picked_then_stepik_then_coursera():
    curated = [_free('picked en', 'en')]
    stepik = {'ru': [_free('stepik ru', 'ru')], 'en': [_free('stepik en', 'en')]}
    coursera = {'en': [_free('coursera en', 'en')]}
    assert fc.choose(curated, stepik, coursera, 'en')['title'] == 'picked en'
    assert fc.choose(curated, stepik, coursera, 'ru')['title'] == 'stepik ru'
    assert fc.choose([_free('picked ru', 'ru')] + curated, stepik, coursera, 'ru')['title'] == 'picked ru'
    assert fc.choose(curated, {'kk': [_free('stepik kk', 'kk')], **stepik}, coursera, 'kk')['title'] == 'stepik kk'
    assert fc.choose(curated, stepik, coursera, 'kk')['title'] == 'stepik ru'
    assert fc.choose([], {}, coursera, 'en')['title'] == 'coursera en'
    assert fc.choose([], {'ru': [_free('stepik ru', 'ru')]}, {}, 'en') is None


def test_skills_without_a_free_course_keep_the_catalog_course():
    entries = fc.collect(['docker', 'sap'], CHECKED, curated={'docker': [_free('Docker Learn', 'en')]}, stepik=None,
                         catalog=[], fallback=lambda skill, lang: [{'title': f'catalog {skill} {lang}', 'price_type': 'paid'}])
    chosen = {(skill, lang): courses[0]['title'] for skill, lang, courses in entries}
    assert chosen[('docker', 'ru')] == 'Docker Learn'
    assert chosen[('sap', 'kk')] == 'catalog sap kk'
    assert len(entries) == 6


def test_daily_precompute_adds_missing_skills_and_keeps_free_courses(isolated_db):
    stamp = datetime(2026, 12, 17, 2, 30, tzinfo=timezone.utc)
    vacancies = [Vacancy(source='freehire', source_id=f'fe-{idx}', title='Frontend Developer', company='Acme',
                         url=f'https://example.com/fe/{idx}', profession='Frontend Developer', skills=('react.js', 'typescript'),
                         location_country='KZ', is_remote=False, worldwide=False, eligible_countries=('KZ',))
                 for idx in range(30)]
    free = [_free('React free', lang) for lang in fc.LANGUAGES]
    database.upsert_skill_courses([('react.js', lang, [course]) for lang, course in zip(fc.LANGUAGES, free)])

    class Finder:
        def find_courses(self, skill, lang='en'):
            return [{'title': f'catalog {skill}', 'platform': 'Udemy', 'rating': 4.5, 'reviews': 10, 'course_url': None}]

    with database.get_connection() as conn:
        upsert(conn, vacancies, stamp)
        assert ingestion_courses.refresh(conn, ('KZ',), stamp, finder=Finder()) == 3
        assert ingestion_courses.refresh(conn, ('KZ',), stamp, finder=Finder()) == 0
    assert database.get_skill_courses(['react.js'], 'ru')['react.js'][0]['title'] == 'React free'
    assert database.get_skill_courses(['typescript'], 'kk')['typescript'][0]['title'] == 'catalog typescript'


class _CatalogFinder:
    def update_courses_by_filters(self, skills_gaps, lang='en', filters=None):
        return {skill: [{'title': f'catalog {skill}', 'platform': 'Udemy', 'rating': 4.5, 'reviews': 10,
                         'course_url': None, 'language': 'en', 'price_type': 'paid'}] for skill in skills_gaps}


def test_course_filters_keep_the_stored_free_course_when_it_matches(client, monkeypatch):
    monkeypatch.setitem(app_main.app.state.runtime.instances, 'course_finder', _CatalogFinder())
    database.upsert_skill_courses([('docker', 'ru', [_free('Docker бесплатно', 'ru')])])

    free_only = client.post('/courses/filter', json={'skills_gaps': ['docker', 'sap'], 'lang': 'ru',
                                                     'filters': {'price_types': ['free']}})
    assert free_only.status_code == 200, free_only.text
    body = free_only.json()['courses_by_skills']
    assert body['docker'][0]['title'] == 'Docker бесплатно' and body['docker'][0]['checked_at'] == CHECKED
    assert body['sap'][0]['title'] == 'catalog sap'

    english = client.post('/courses/filter', json={'skills_gaps': ['docker'], 'lang': 'ru', 'filters': {'languages': ['en']}})
    assert english.json()['courses_by_skills']['docker'][0]['title'] == 'catalog docker'


def test_free_course_rows_fit_the_course_table(isolated_db):
    # A Russian course serves Russian and Kazakh readers; English readers are not offered it.
    entries = fc.collect(['git'], CHECKED, curated={'git': [_free('Pro Git', 'ru')]}, stepik=None, catalog=[])
    assert database.upsert_skill_courses(entries) == 2
    with database.get_connection() as conn:
        rows = conn.execute(sa.select(database.skill_courses.c.lang)).scalars().all()
    assert sorted(rows) == ['kk', 'ru']
