"""Startup warm-up primes live market profiles and then the course catalog, while legacy models stay lazy."""
from fastapi.testclient import TestClient

import main
from application.market_profiles import ProfessionProfile
from application.runtime import Runtime


def test_warm_up_loads_live_services_and_the_catalog_last(monkeypatch):
    loaded = []
    runtime = Runtime()
    monkeypatch.setattr(runtime, 'get', loaded.append)
    runtime.warm_up_in_background().join(timeout=5)
    assert loaded == ['llm', 'market', 'course_finder']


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


def test_warm_up_primes_market_without_loading_legacy_models():
    class Market:
        def __init__(self):
            self.calls = 0

        def get(self):
            self.calls += 1
            return {'QA Engineer': ProfessionProfile('QA Engineer', 40, {'selenium': 0.5, 'sql': 0.3})}

    runtime = Runtime()
    market = Market()
    runtime.instances = {'market': market, 'course_finder': object()}
    runtime.warm_up_in_background().join(timeout=5)
    assert market.calls == 1
    assert set(runtime.instances) == {'llm', 'market', 'course_finder'}
