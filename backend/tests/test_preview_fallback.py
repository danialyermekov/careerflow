"""The free preview asks the next flash-lite model when the configured one is overloaded."""
import pytest

from application.course_lookup import StoredCourses
from infrastructure import llm, llm_agent


class Overloaded(Exception):
    code = 503


class Rejected(Exception):
    code = 400


@pytest.fixture
def models_called(monkeypatch):
    called, failures = [], {}

    class Rounds:
        def __init__(self, client, model, contents, config, tools):
            called.append(model)
            self.model = model

    def run(rounds, tools, steps):
        if rounds.model in failures:
            raise failures[rounds.model]()
        yield {'type': 'text', 'content': f'answer from {rounds.model}'}

    monkeypatch.setattr(llm_agent, 'GeminiRounds', Rounds)
    monkeypatch.setattr(llm_agent, 'run', run)
    return called, failures


def ask(model='gemini-3.5-flash-lite'):
    return llm.GeminiProvider().chat_preview('key', model, 'system', [], 'question')


def test_overloaded_model_falls_back_to_the_next(models_called):
    called, failures = models_called
    failures['gemini-3.5-flash-lite'] = Overloaded
    assert ask() == ('answer from gemini-2.5-flash-lite', [])
    assert called == ['gemini-3.5-flash-lite', 'gemini-2.5-flash-lite']


def test_rejected_request_is_not_retried(models_called):
    called, failures = models_called
    failures['gemini-3.5-flash-lite'] = Rejected
    with pytest.raises(Rejected):
        ask()
    assert called == ['gemini-3.5-flash-lite']


def test_every_model_overloaded_raises_the_last_error(models_called):
    called, failures = models_called
    for name in ('gemini-3.5-flash-lite', *llm.PREVIEW_FALLBACKS):
        failures[name] = Overloaded
    with pytest.raises(Overloaded):
        ask()
    assert called == ['gemini-3.5-flash-lite', *llm.PREVIEW_FALLBACKS]


class Runtime:
    def __init__(self, finder=None):
        self.instances = {'course_finder': finder} if finder else {}
        self.background = []

    def fill_courses_in_background(self, skills, lang, store):
        self.background.append((skills, lang, store))


def test_assistant_courses_never_load_the_catalog(monkeypatch):
    from infrastructure import content_store
    monkeypatch.setattr(content_store, 'get_skill_courses', lambda skills, lang: {'sql': [{'title': 'SQL'}]})
    runtime = Runtime()
    assert StoredCourses(runtime).find_courses('sql', 'ru') == [{'title': 'SQL'}]
    assert StoredCourses(runtime).find_courses('power bi', 'ru') == []
    assert runtime.background == [(['power bi'], 'ru', True)]

    class Finder:
        def find_courses(self, skill, lang):
            return [{'title': f'{skill} in memory'}]
    assert StoredCourses(Runtime(Finder())).find_courses('power bi') == [{'title': 'power bi in memory'}]


def test_assistant_courses_fall_back_to_another_language(monkeypatch):
    from infrastructure import content_store
    stored = {'en': {'powerbi': []}, 'ru': {'powerbi': [{'title': 'Power BI по-русски'}]}}
    monkeypatch.setattr(content_store, 'get_skill_courses', lambda skills, lang: stored.get(lang, {}))
    assert StoredCourses(Runtime()).find_courses('powerbi', 'en') == [{'title': 'Power BI по-русски'}]
    stored['ru'] = {'powerbi': []}
    assert StoredCourses(Runtime()).find_courses('powerbi', 'en') == []
