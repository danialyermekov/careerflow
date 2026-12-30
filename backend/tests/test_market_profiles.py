"""Professions, skill fit and roadmaps built from collected vacancies."""
import time
from concurrent.futures import ThreadPoolExecutor

from application import market_profiles
from application.data_version import STALE_SECONDS
from application.market_profiles import MarketProfiles, build_profiles, demand, fit, roadmap

ROWS = (
    [{'profession': 'Frontend Developer', 'skills': ['react.js', 'javascript', 'css', 'git']}] * 20
    + [{'profession': 'Frontend Developer', 'skills': ['vue.js', 'javascript']}] * 10
    + [{'profession': 'Project Manager', 'skills': ['agile']}] * 10
    + [{'profession': 'Project Manager', 'skills': []}] * 30
    + [{'profession': 'Data Scientist', 'skills': ['python']}] * 5
)


def test_only_professions_with_enough_vacancies_are_offered():
    profiles = build_profiles(ROWS, min_jobs=25)
    assert list(profiles) == ['Project Manager', 'Frontend Developer']
    frontend = profiles['Frontend Developer']
    assert frontend.jobs == 30
    assert frontend.shares == {'javascript': 1.0, 'css': 0.667, 'git': 0.667, 'react.js': 0.667, 'vue.js': 0.333}


def test_fit_rewards_covering_the_profile_with_relevant_skills():
    profiles = build_profiles(ROWS, min_jobs=25)
    frontend, manager = profiles['Frontend Developer'], profiles['Project Manager']
    developer = {'react.js', 'javascript', 'css', 'git', 'agile'}
    assert fit(frontend, developer) > fit(manager, developer)
    # A thin profile cannot be covered by one generic skill: coverage divides by at least 1.5.
    assert fit(manager, {'agile'}) == round((0.25 / 1.5) ** 0.5, 4)
    assert fit(frontend, set()) == 0.0


def test_demand_smooths_the_market_share():
    scores = demand(build_profiles(ROWS, min_jobs=25))
    assert scores['Project Manager'] == {'market_share': 0.5714, 'market_signal': 0.7559, 'vacancies': 40}
    assert scores['Frontend Developer']['vacancies'] == 30


def test_roadmap_groups_the_top_skills_and_lists_the_missing_ones():
    frontend = build_profiles(ROWS, min_jobs=25)['Frontend Developer']
    plan = roadmap(frontend, {'javascript', 'git'})
    assert plan['full'] == {'programming': ['javascript'], 'webframeworks': ['css', 'react.js'], 'other': ['git']}
    assert plan['gap'] == {'webframeworks': ['css', 'react.js']}  # Vue does the same job as React


def test_profiles_are_cached_and_survive_a_failed_reload():
    now = [0.0]
    calls = []

    def load():
        calls.append(now[0])
        if len(calls) > 1:
            raise RuntimeError('database down')
        return ROWS

    market = MarketProfiles(load=load, clock=lambda: now[0])
    first = market.get()
    assert first is not None and 'Frontend Developer' in first
    assert market.get() is first and len(calls) == 1
    now[0] = market_profiles.CACHE_SECONDS + 1
    assert market.get() is first  # stale profiles beat none and return without blocking
    if market._refresh_thread is not None:
        market._refresh_thread.join(timeout=2)
    assert market.get() is first and len(calls) == 2  # and the database is not retried at once


def test_expired_profiles_return_stale_immediately_and_refresh_in_background():
    from threading import Event

    now = [0.0]
    gate = Event()
    started = Event()
    updated_rows = (
        [{'profession': 'Frontend Developer', 'skills': ['react.js', 'typescript']}] * 30
        + [{'profession': 'Backend Developer', 'skills': ['python', 'postgresql']}] * 35
    )
    calls = []

    def load():
        calls.append(now[0])
        if len(calls) == 1:
            return ROWS
        started.set()
        gate.wait(timeout=3)
        return updated_rows

    market = MarketProfiles(load=load, clock=lambda: now[0])
    initial = market.get()
    assert initial is not None and set(initial) == {'Project Manager', 'Frontend Developer'}

    now[0] = market_profiles.CACHE_SECONDS + 5
    # Must return stale profiles immediately while background refresh is blocked on `gate`.
    stale = market.get()
    assert stale is initial
    assert started.wait(timeout=2)
    # Concurrent callers during refresh still get stale profiles without spawning duplicate loads.
    assert market.get() is initial
    assert len(calls) == 2

    gate.set()
    assert market._refresh_thread is not None
    market._refresh_thread.join(timeout=2)
    refreshed = market.get()
    assert refreshed is not None and set(refreshed) == {'Backend Developer', 'Frontend Developer'}


def test_no_vacancies_means_no_profiles():
    assert MarketProfiles(load=lambda: []).get() is None


class FixedMarket:
    def get(self):
        return build_profiles(ROWS, min_jobs=25)


class CourseStub:
    def __init__(self):
        self.looked_up = []

    def find_courses(self, skill, lang='en'):
        self.looked_up.append(skill)
        return [{'title': f'{skill} course', 'platform': 'Test', 'rating': 4.5, 'reviews': 10, 'course_url': 'https://example.com'}]


def test_recommendation_ranks_live_professions_without_trend(client, monkeypatch):
    import main
    courses = CourseStub()
    instances = main.app.state.runtime.instances
    monkeypatch.setitem(instances, 'market', FixedMarket())
    monkeypatch.setitem(instances, 'course_finder', courses)
    response = client.post('/recommend', json={'skills': ['JavaScript', 'Git'], 'lang': 'en'})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['top_profession'] == 'Frontend Developer'
    assert body['alternative_profession'] == 'Project Manager'
    assert set(body['final_scores']) == {'Frontend Developer', 'Project Manager'}
    assert body['scoring_weights'] == {'skill_matcher': 0.85, 'demand_market_share': 0.15}
    assert body['demand_scores']['Frontend Developer']['vacancies'] == 30
    assert 'trend_score' not in body['demand_scores']['Frontend Developer']
    assert list(body['roadmap_with_courses']) == ['webframeworks']
    assert list(body['roadmap_with_courses']['webframeworks']) == ['css', 'react.js']
    assert body['roadmap_with_courses']['webframeworks']['css']['courses'][0]['title'] == 'css course'
    assert body['full_roadmap']['webframeworks'] == ['css', 'react.js']
    assert sorted(courses.looked_up) == ['agile', 'css', 'react.js']  # each missing skill looked up once


def _many(profession, shares, jobs=100):
    return [{'profession': profession, 'skills': [skill for skill, share in shares.items() if index < share]} for index in range(jobs)]


# Shares in percent, close to those of the collected market.
MARKET = build_profiles(
    _many('Software Engineer', {'sql': 26, 'git': 24, 'linux': 22, 'c++': 20, 'python': 19, 'java': 14, 'c#': 9, 'php': 4}, 400)
    + _many('Backend Developer', {'sql': 40, 'python': 33, 'java': 30, 'postgresql': 45, 'docker': 38, 'git': 30, 'go': 22, 'php': 9, 'laravel': 6,
                                  'c#': 8, 'mysql': 9, 'spring': 9})
    + _many('Frontend Developer', {'javascript': 70, 'react.js': 60, 'typescript': 55, 'html': 45, 'css': 44, 'vue.js': 25, 'angular.js': 14, 'git': 30})
    + _many('Data Analyst', {'sql': 72, 'python': 53, 'excel': 25, 'powerbi': 21, 'tableau': 20, 'c#': 1}))


def _best(*skills):
    from application.vacancy_matches import known_skills
    known = known_skills(skills)
    return max(MARKET, key=lambda name: fit(MARKET[name], known)), known


def test_skills_a_profession_asks_for_less_often_still_count():
    assert _best('PHP', 'Laravel', 'MySQL')[0] == 'Backend Developer'
    assert _best('php')[0] == 'Backend Developer' and fit(MARKET['Backend Developer'], {'php'}) > 0
    assert _best('Spring Boot', 'Hibernate') == ('Backend Developer', {'spring', 'hibernate', 'java'})
    assert _best('Питон', 'SQL', 'эксель')[0] == 'Data Analyst'


def test_a_plan_asks_for_one_of_the_technologies_that_do_the_same_job():
    def missing(profession, *skills):
        return {skill for group in roadmap(MARKET[profession], _best(*skills)[1])['gap'].values() for skill in group}

    assert missing('Frontend Developer', 'React', 'TypeScript') == {'git'}
    assert not {'react.js', 'angular.js'} & missing('Frontend Developer', 'Vue')
    assert not {'python', 'go', 'c++'} & missing('Backend Developer', 'Java')
    assert not {'python', 'java', 'go'} & missing('Backend Developer', 'PHP')
    assert roadmap(MARKET['Backend Developer'], {'php'})['full']['programming'][0] == 'php'  # known: one of the plan's skills
    assert roadmap(MARKET['Frontend Developer'], {'react.js'})['instead'] == {'vue.js': 'react.js', 'angular.js': 'react.js'}
    assert roadmap(MARKET['Backend Developer'], {'php'})['instead']['java'] == 'php'
    beginner = missing('Backend Developer')
    assert 'python' in beginner and not {'java', 'go'} & beginner
    # "Python instead" is said only to someone who knows Python: the plan leaves Java and Go out without a reason to show.
    assert roadmap(MARKET['Backend Developer'], set())['instead'] == {}
    assert roadmap(MARKET['Backend Developer'], {'docker'})['instead'] == {}
    assert 'python' in missing('Data Analyst', 'PHP')  # PHP does not do Python's job there


def test_a_java_developer_still_learns_kotlin_for_mobile():
    mobile = build_profiles(_many('Mobile Developer', {'kotlin': 50, 'android': 45, 'swift': 40, 'ios': 38, 'java': 15, 'git': 30}))['Mobile Developer']
    missing = {skill for group in roadmap(mobile, {'java'})['gap'].values() for skill in group}
    assert missing == {'kotlin', 'android', 'git'}
    assert {skill for group in roadmap(mobile, {'swift'})['gap'].values() for skill in group} == {'ios', 'java', 'git'}


def test_profiles_of_days_ago_are_not_served():
    """The plan counted from the profiles of an old night while the overview beside it counted today's vacancies."""
    now, rows = [0.0], [list(ROWS)]
    market = MarketProfiles(load=lambda: rows[0], clock=lambda: now[0])
    assert 'Backend Developer' not in (market.get() or {})
    rows[0] = [{'profession': 'Backend Developer', 'skills': ['python']}] * 30
    now[0] = market_profiles.CACHE_SECONDS + STALE_SECONDS + 1
    assert set(market.get() or {}) == {'Backend Developer'}


def test_old_profiles_beat_none_when_the_database_does_not_answer():
    now, calls = [0.0], []

    def load():
        calls.append(now[0])
        if len(calls) > 1:
            raise RuntimeError('database down')
        return ROWS

    market = MarketProfiles(load=load, clock=lambda: now[0])
    first = market.get()
    now[0] = 3 * 24 * 3600.0
    assert market.get() is first and len(calls) == 2
    assert market.get() is first and len(calls) == 2  # nobody waits for it again until RETRY_SECONDS pass


def test_many_readers_of_old_profiles_load_them_once():
    now, calls = [0.0], []

    def load():
        calls.append(now[0])
        time.sleep(0.05)
        return ROWS

    market = MarketProfiles(load=load, clock=lambda: now[0])
    market.get()
    now[0] = 3 * 24 * 3600.0
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: market.get(), range(8)))
    assert len(calls) == 2
