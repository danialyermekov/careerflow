"""Weekly free-course refresh: hand-picked list, Stepik and Coursera filters, the choice per language."""
import urllib.error
from datetime import datetime, timezone

import pytest
import sqlalchemy as sa

import main as app_main
from infrastructure import content_store, database, tables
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
    assert fc.link_alive('https://x.example/course/1', opener=lambda url: (outcome, url)) is alive


@pytest.mark.parametrize('final, alive', [
    ('https://ru.hexlet.io/courses', False),  # removed course sent back to the catalog
    ('https://ru.hexlet.io/', False),
    ('https://ru.hexlet.io/programs/git-basics-free', True),
    ('https://ru.hexlet.io/programs/git-basics-free/lessons/intro', True),
])
def test_link_check_treats_a_redirect_up_to_a_catalog_as_gone(final, alive):
    assert fc.link_alive('https://ru.hexlet.io/programs/git-basics-free', opener=lambda url: (200, final)) is alive


def test_link_check_gives_a_second_chance_to_network_errors(monkeypatch):
    monkeypatch.setattr(fc.time, 'sleep', lambda seconds: None)
    calls = []

    def flaky(url):
        calls.append(url)
        if len(calls) == 1:
            raise urllib.error.URLError('reset')
        return 200, url
    assert fc.link_alive('https://x.example/', opener=flaky) is True

    def down(url):
        raise urllib.error.URLError('no host')
    assert fc.link_alive('https://x.example/', opener=down) is False


def _stepik_course(course_id, title, *, paid=False, language='ru', average=4.8, count=200, learners=5000, archived=False,
                   time_to_complete=None):
    return {'id': course_id, 'title': title, 'is_paid': paid, 'is_public': True, 'is_active': True,
            'time_to_complete': time_to_complete,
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
        _stepik_course(9, 'SQL без отзывов, но популярный', average=4.1, count=3, learners=1500),
        _stepik_course(10, 'SQL с невысокой оценкой', average=3.8, count=3, learners=1500),
        _stepik_course(7, 'Архивный SQL', archived=True),
        _stepik_course(8, '[Архив] Старый SQL'),
    ])
    found = stepik.courses('sql', 'ru', CHECKED)
    assert [course['title'] for course in found] == ['Интерактивный тренажёр по SQL', 'Основы SQL', 'SQL без отзывов, но популярный']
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


def test_choice_takes_up_to_three_courses_one_per_source_before_seconds_and_the_reader_language_first():
    picked = {'en': [_free('picked en', 'en'), _free('picked en 2', 'en')], 'ru': [_free('picked ru', 'ru')]}
    stepik = {'ru': [_free('stepik ru', 'ru'), _free('stepik ru 2', 'ru')], 'en': [_free('stepik en', 'en')],
              'kk': [_free('stepik kk', 'kk')]}
    microsoft = {'en': [_free('ms en', 'en')], 'ru': [_free('ms ru', 'ru')]}
    coursera = {'en': [_free('coursera en', 'en')]}
    pools = [picked, stepik, microsoft, coursera]

    def titles(lang, chosen_pools=pools):
        return [course['title'] for course in fc.choose(chosen_pools, lang)]
    assert titles('en') == ['picked en', 'stepik en', 'ms en']
    assert titles('ru') == ['picked ru', 'stepik ru', 'ms ru']
    assert titles('kk') == ['stepik kk', 'picked ru', 'stepik ru']
    assert titles('ru', [picked, {'ru': stepik['ru']}, {}, {}]) == ['picked ru', 'stepik ru', 'stepik ru 2']
    assert titles('ru', [{}, {}, {}, coursera]) == ['coursera en']
    assert fc.choose([{'ru': [_free('stepik ru', 'ru')]}], 'en') == []
    parts = {'en': [_free('Excel for Analysts, Part 1', 'en'), _free('Excel for Analysts, Part 2', 'en'), _free('Excel charts', 'en')]}
    assert [c['title'] for c in fc.choose([parts], 'en')] == ['Excel for Analysts, Part 1', 'Excel charts']
    same = _free('same', 'en')
    assert [c['title'] for c in fc.choose([{'en': [same]}, {'en': [same, _free('other', 'en')]}], 'en')] == ['same', 'other']


def test_microsoft_learn_keeps_titles_about_the_skill_and_skips_product_courses():
    rows = [
        {'title': 'Get started with Python', 'url': 'https://learn.microsoft.com/en-us/training/paths/python/?WT.mc_id=api',
         'levels': ['beginner'], 'popularity': 0.4, 'summary': 's', '_path': True},
        {'title': 'Python fundamentals module', 'url': 'https://learn.microsoft.com/en-us/training/modules/py/',
         'levels': ['beginner'], 'popularity': 0.9, 'summary': 's', '_path': False},
        {'title': 'Python on Azure Functions', 'url': 'https://learn.microsoft.com/a', 'levels': [], 'popularity': 1, '_path': True},
        {'title': 'Explore Microsoft Graph scenarios for Python development', 'url': 'https://learn.microsoft.com/b',
         'levels': [], 'popularity': 1, '_path': True},
        {'title': 'Build apps with Python and more', 'url': 'https://learn.microsoft.com/c', 'levels': [], 'popularity': 1, '_path': True},
        {'title': 'Python for Minecraft', 'url': 'https://learn.microsoft.com/e', 'levels': [], 'popularity': 1, '_path': True},
        {'title': 'Get started with Python: Part 2', 'url': 'https://learn.microsoft.com/f', 'levels': [], 'popularity': 0.9, '_path': True},
        {'title': 'Get started with Python: Part 1', 'url': 'https://learn.microsoft.com/g', 'levels': [], 'popularity': 0.1, '_path': True},
    ]
    found = fc.mslearn_courses(rows, 'python', 'en', CHECKED)
    assert [course['title'] for course in found] == ['Get started with Python', 'Get started with Python: Part 1',
                                                     'Get started with Python: Part 2']
    assert found[0]['course_url'] == 'https://learn.microsoft.com/en-us/training/paths/python/'
    assert found[0]['level'] == 'Beginner' and found[0]['platform'] == 'Microsoft Learn'
    azure = [{'title': 'Azure fundamentals', 'url': 'https://learn.microsoft.com/d', 'levels': [], 'popularity': 1, '_path': True}]
    assert [course['title'] for course in fc.mslearn_courses(azure, 'azure', 'en', CHECKED)] == ['Azure fundamentals']


def test_skills_without_a_free_course_take_only_free_catalog_courses():
    def fallback(skill, lang):
        return [{'title': f'paid {skill} {lang}', 'price_type': 'paid'}] + (
            [{'title': f'free {skill} {lang}', 'price_type': 'free'}] if skill == 'sap' else [])
    entries = fc.collect(['docker', 'sap', 'zabbix'], CHECKED, curated={'docker': [_free('Docker Learn', 'en')]}, stepik=None,
                         catalog=[], mslearn={'en': [], 'ru': []}, fallback=fallback)
    chosen = {(skill, lang): [course['title'] for course in courses] for skill, lang, courses in entries}
    assert chosen[('docker', 'ru')] == ['Docker Learn']
    assert chosen[('sap', 'kk')] == ['free sap kk']
    assert chosen[('zabbix', 'en')] == []  # stored with no course: the plan says so instead of offering a paid one
    assert len(entries) == 9


def test_course_lengths_come_from_each_source():
    assert fc.workload_hours('Approx. 14 hours to complete') == 14
    assert fc.workload_hours('4 weeks of study, 2-3 hours/week') == 10
    assert fc.workload_hours('3-5 hours per week') is None  # no number of weeks, no total
    assert fc.workload_hours('45 minutes') == 1
    assert fc.workload_hours('') is None and fc.workload_hours('Self-paced') is None
    assert fc.whole_hours(201666 / 3600) == 56 and fc.whole_hours(0) is None
    stepik = _fake_stepik([_stepik_course(1, 'Основы SQL', average=4.6, count=50, time_to_complete=36000)])
    assert stepik.courses('sql', 'ru', CHECKED)[0]['hours'] == 10
    catalog = [{'title': 'Introduction to SQL', 'url': 'https://learn.microsoft.com/sql', 'levels': ['beginner'],
                'duration_in_minutes': 102, '_path': True}]
    assert fc.mslearn_courses(catalog, 'sql', 'en', CHECKED)[0]['hours'] == 2


def test_the_main_course_is_in_the_reader_language_free_for_beginners_and_short():
    def course(title, language='en', level='Beginner', hours=None, rating=0.0, reviews=0):
        return {**_free(title, language), 'level': level, 'hours': hours, 'rating': rating, 'reviews': reviews}
    zoomcamp = course('Zoomcamp', level='Intermediate', hours=120, rating=4.9, reviews=900)
    long_beginner = course('Long beginner', hours=80, rating=4.8, reviews=500)
    short = course('Short one', hours=6, rating=4.2, reviews=40)
    better = course('Better rated', hours=12, rating=4.7, reviews=300)
    assert fc.choose([{}, {'en': [zoomcamp, long_beginner, short, better]}], 'en')[0]['title'] == 'Better rated'
    # The hand-picked list wins among suitable courses, whatever the ratings.
    picked = course('Picked', hours=10)
    assert fc.choose([{'en': [picked]}, {'en': [better]}], 'en')[0]['title'] == 'Picked'
    # A Russian reader gets a Russian course first even when an English one is rated higher.
    russian = course('Русский курс', language='ru', hours=8, rating=4.3, reviews=20)
    assert fc.choose([{}, {'ru': [russian], 'en': [better]}], 'ru')[0]['title'] == 'Русский курс'
    # With nothing short or for beginners, the best of what there is still comes first.
    assert fc.choose([{}, {'en': [zoomcamp]}], 'en')[0]['title'] == 'Zoomcamp'


def test_russian_searches_also_use_the_russian_name_of_the_skill():
    stepik = _fake_stepik([
        _stepik_course(1, 'Продуктовая аналитика с нуля', average=4.7, count=80),
        _stepik_course(2, 'Аналитика продаж', average=4.9, count=900),
    ])
    found = stepik.courses('product analytics', 'ru', CHECKED)
    assert [course['title'] for course in found] == ['Продуктовая аналитика с нуля']


def test_daily_precompute_adds_missing_skills_and_keeps_free_courses(isolated_db):
    stamp = datetime(2026, 12, 17, 2, 30, tzinfo=timezone.utc)
    vacancies = [Vacancy(source='freehire', source_id=f'fe-{idx}', title='Frontend Developer', company='Acme',
                         url=f'https://example.com/fe/{idx}', profession='Frontend Developer', skills=('react.js', 'typescript'),
                         location_country='KZ', is_remote=False, worldwide=False, eligible_countries=('KZ',))
                 for idx in range(30)]
    free = [_free('React free', lang) for lang in fc.LANGUAGES]
    content_store.upsert_skill_courses([('react.js', lang, [course]) for lang, course in zip(fc.LANGUAGES, free)])

    class Finder:
        def find_courses(self, skill, lang='en'):
            return [{'title': f'catalog {skill}', 'platform': 'Udemy', 'rating': 4.5, 'reviews': 10, 'course_url': None}]

    with database.get_connection() as conn:
        upsert(conn, vacancies, stamp)
        assert ingestion_courses.refresh(conn, ('KZ',), stamp, finder=Finder()) == 3
        assert ingestion_courses.refresh(conn, ('KZ',), stamp, finder=Finder()) == 0
    assert content_store.get_skill_courses(['react.js'], 'ru')['react.js'][0]['title'] == 'React free'
    assert content_store.get_skill_courses(['typescript'], 'kk')['typescript'][0]['title'] == 'catalog typescript'


class _CatalogFinder:
    def update_courses_by_filters(self, skills_gaps, lang='en', filters=None):
        return {skill: [{'title': f'catalog {skill}', 'platform': 'Udemy', 'rating': 4.5, 'reviews': 10,
                         'course_url': None, 'language': 'en', 'price_type': 'paid'}] for skill in skills_gaps}


def test_course_filters_keep_the_stored_free_course_when_it_matches(client, monkeypatch):
    monkeypatch.setitem(app_main.app.state.runtime.instances, 'course_finder', _CatalogFinder())
    content_store.upsert_skill_courses([('docker', 'ru', [_free('Docker бесплатно', 'ru')])])

    free_only = client.post('/courses/filter', json={'skills_gaps': ['docker', 'sap'], 'lang': 'ru',
                                                     'filters': {'price_types': ['free']}})
    assert free_only.status_code == 200, free_only.text
    body = free_only.json()['courses_by_skills']
    assert body['docker'][0]['title'] == 'Docker бесплатно' and body['docker'][0]['checked_at'] == CHECKED
    assert body['sap'][0]['title'] == 'catalog sap'

    def docker(**filters):
        answer = client.post('/courses/filter', json={'skills_gaps': ['docker'], 'lang': 'ru', 'filters': filters})
        return [course['title'] for course in answer.json()['courses_by_skills']['docker']]

    assert docker(languages=['en']) == []  # the plan has no paid courses, and a language does not bring them in
    assert docker(languages=['en'], price_types=['paid']) == ['catalog docker']


def test_the_answer_keeps_every_field_the_refresh_writes(client, monkeypatch):
    # The length was cut off by the response schema, so no course card ever showed it.
    course = fc._course('Pro Git', 'Книга', 'https://git-scm.com/book', 'ru', 'Beginner', False, '', CHECKED, access='audit', hours=12)
    monkeypatch.setitem(app_main.app.state.runtime.instances, 'course_finder', _CatalogFinder())
    content_store.upsert_skill_courses([('git', 'ru', [course])])
    answer = client.post('/courses/filter', json={'skills_gaps': ['git'], 'lang': 'ru', 'filters': {}})
    assert answer.json()['courses_by_skills']['git'] == [course]


def test_a_course_is_found_by_the_name_a_person_writes(client, monkeypatch):
    monkeypatch.setitem(app_main.app.state.runtime.instances, 'course_finder', _CatalogFinder())
    content_store.upsert_skill_courses([('powerbi', 'ru', [_free('Power BI с нуля', 'ru')]), ('docker', 'ru', [_free('Docker с нуля', 'ru')])])
    asked = ['Power BI', 'power bi', 'Docker', 'powerbi', 'quantum gardening']
    body = client.post('/courses/filter', json={'skills_gaps': asked, 'lang': 'ru', 'filters': {}}).json()['courses_by_skills']
    assert {name: [course['title'] for course in body[name]] for name in asked} == {
        'Power BI': ['Power BI с нуля'], 'power bi': ['Power BI с нуля'], 'powerbi': ['Power BI с нуля'], 'Docker': ['Docker с нуля'], 'quantum gardening': []}


def test_the_catalog_is_searched_by_the_known_name_of_a_skill(client, monkeypatch):
    # "Go" as written found "Java for Noobs: Go from Noob to Semi-Noob": only the known names have the rules against it.
    monkeypatch.setitem(app_main.app.state.runtime.instances, 'course_finder', _CatalogFinder())
    asked = {'Go': 'go', 'golang': 'go', '1С': '1c', 'k8s': 'kubernetes', 'quantum gardening': 'quantum gardening'}
    answer = client.post('/courses/filter', json={'skills_gaps': [*asked], 'lang': 'ru', 'filters': {'price_types': ['free', 'paid']}})
    body = answer.json()['courses_by_skills']
    assert {name: body[name][0]['title'] for name in asked} == {name: f'catalog {known}' for name, known in asked.items()}


def test_free_course_rows_fit_the_course_table(isolated_db):
    # A Russian course serves Russian and Kazakh readers; English readers are not offered it.
    entries = fc.collect(['git'], CHECKED, curated={'git': [_free('Pro Git', 'ru')]}, stepik=None, catalog=[])
    assert content_store.upsert_skill_courses(entries) == 2
    with database.get_connection() as conn:
        rows = conn.execute(sa.select(tables.skill_courses.c.lang)).scalars().all()
    assert sorted(rows) == ['kk', 'ru']


def test_skills_no_course_source_covers_have_a_curated_free_course():
    # Stepik, Microsoft Learn and Coursera found no free course for these skills (dry run, 2026-12-18).
    covered = {skill for item in fc.load_curated() for skill in item['skills']}
    gaps = {'redis', 'microservices', 'snowflake', 'siem', 'cisco', 'vpn', 'xml', 'adobe after effects',
            'adobe indesign', 'itil', 'risk management', 'stakeholder management', 'design systems', 'vmware'}
    assert gaps <= covered


def test_off_topic_courses_are_dropped_but_curated_ones_stay():
    tf = {'title': 'Data Pipelines with TensorFlow Data Services', 'course_url': 'https://x/tf'}
    ok = {'title': 'Intro to ETL', 'course_url': 'https://x/etl'}
    assert fc.on_topic('etl', [tf, ok]) == [ok]
    assert fc.on_topic('sql', [tf]) == [tf]
    jsm = {'title': 'Jira Service Management: служба поддержки пользователей'}
    assert fc.on_topic('jira', [jsm, ok]) == [ok]
    curated = {'title': 'TensorFlow ETL done right', 'course_url': 'https://x/c', 'language': 'en', 'level': 'Beginner'}
    rows = fc.collect(['etl'], '2026-12-18', curated={'etl': [curated]}, stepik=None,
                      catalog=[], mslearn=None)
    assert rows[0][2][0]['title'] == 'TensorFlow ETL done right'


def test_the_replacements_for_off_topic_courses_are_curated():
    covered = {skill for item in fc.load_curated() for skill in item['skills']}
    assert {'etl', 'aws', 'gcp', 'ci/cd', 'excel', 'databricks', 'iso 27001', 'adobe photoshop', 'figma'} <= covered
    english = {skill for item in fc.load_curated() if item['language'] == 'en' for skill in item['skills']}
    assert {'jira', 'confluence', 'bpmn', 'rest api', 'adobe illustrator'} <= english


def test_link_check_accepts_what_browsers_accept_but_not_bad_certificates():
    import ssl
    assert not fc.BROWSER_TLS.verify_flags & ssl.VERIFY_X509_STRICT
    assert fc.BROWSER_TLS.verify_mode == ssl.CERT_REQUIRED and fc.BROWSER_TLS.check_hostname
