"""Startup warm-up loads the recommendation services off the request path."""
from fastapi.testclient import TestClient

import main
from application.runtime import Runtime


def test_warm_up_loads_recommendation_services(monkeypatch):
    loaded = []
    runtime = Runtime()
    monkeypatch.setattr(runtime, 'get', loaded.append)
    runtime.warm_up_in_background().join(timeout=5)
    assert loaded == ['skill_matcher', 'demand', 'course_finder']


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
