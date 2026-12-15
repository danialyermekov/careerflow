"""Startup warm-up loads the recommendation services off the request path."""
from fastapi.testclient import TestClient

import main
from application.runtime import Runtime


def test_warm_up_loads_recommendation_services(monkeypatch):
    loaded = []
    runtime = Runtime()
    monkeypatch.setattr(runtime, 'get', loaded.append)
    runtime.warm_up_in_background().join(timeout=5)
    assert loaded == ['skill_matcher', 'demand', 'course_finder', 'market']


def test_startup_warms_up_only_when_enabled(monkeypatch):
    started = []
    monkeypatch.setattr(Runtime, 'warm_up_in_background', lambda self: started.append(True))
    for enabled in (False, True):
        monkeypatch.setenv('WARM_UP_ON_START', str(enabled).lower())
        main.get_settings.cache_clear()
        with TestClient(main.create_app()):
            pass
    main.get_settings.cache_clear()
    assert started == [True]


def test_warm_up_prefetches_courses_for_live_roadmap_skills():
    from application.market_profiles import ProfessionProfile

    class Market:
        def get(self):
            return {'QA Engineer': ProfessionProfile('QA Engineer', 40, {'selenium': 0.5, 'sql': 0.3})}

    class Courses:
        def __init__(self):
            self.calls = []

        def find_courses(self, skill, lang):
            self.calls.append((skill, lang))

    runtime = Runtime()
    courses = Courses()
    runtime.instances = {'skill_matcher': object(), 'demand': object(), 'course_finder': courses, 'market': Market()}
    runtime.warm_up_in_background().join(timeout=5)
    assert courses.calls == [(skill, lang) for skill in ('selenium', 'sql') for lang in ('en', 'ru', 'kk')]
