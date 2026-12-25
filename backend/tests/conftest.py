import pytest
from fastapi.testclient import TestClient

import main as app_main
from infrastructure import database, guest_sessions, tables
from api.routes import vacancies
from core import security
from core.settings import PreviewSettings
import sqlalchemy as sa


EXPECTED_PROFESSIONS = {
    "Business Analyst",
    "Cloud Engineer",
    "Data Analyst",
    "Data Engineer",
    "Data Scientist",
    "Machine Learning Engineer",
    "Software Engineer",
}


@pytest.fixture(autouse=True)
def isolated_preview_configuration(monkeypatch):
    # Test environment mutations must never fall back to real local AI secrets.
    monkeypatch.setitem(PreviewSettings.model_config, 'env_file', None)


TEST_PROFILE = {
    "skills": ["python", "sql", "tensorflow", "pytorch", "aws"],
    "lang": "en",
}


class DummySkillMatcher:
    def get_user_skills_ranked(self, skills):
        return [{"skill": skill, "canonical_skill": skill.lower(), "tfidf_weight": 0.0, "status": "verified"} for skill in skills]

    def get_scores(self, skills):
        has_ml = any(skill.lower() in {"pytorch", "tensorflow", "machine learning"} for skill in skills)
        return {
            "Business Analyst": 0.15,
            "Cloud Engineer": 0.35 if "aws" in {s.lower() for s in skills} else 0.12,
            "Data Analyst": 0.45,
            "Data Engineer": 0.40,
            "Data Scientist": 0.70 if has_ml else 0.30,
            "Machine Learning Engineer": 0.95 if has_ml else 0.25,
            "Software Engineer": 0.30,
        }


class DummyDemand:
    def get_scores(self):
        return {
            "Business Analyst": {
                "trend_score": 0.30,
                "market_share": 0.10,
                "predicted_vacancies": 900,
            },
            "Cloud Engineer": {
                "trend_score": 0.28,
                "market_share": 0.08,
                "predicted_vacancies": 700,
            },
            "Data Analyst": {
                "trend_score": 0.50,
                "market_share": 0.16,
                "predicted_vacancies": 1500,
            },
            "Data Engineer": {
                "trend_score": 0.78,
                "market_share": 0.33,
                "predicted_vacancies": 4695,
            },
            "Data Scientist": {
                "trend_score": 0.42,
                "market_share": 0.11,
                "predicted_vacancies": 1100,
            },
            "Machine Learning Engineer": {
                "trend_score": 0.56,
                "market_share": 0.12,
                "predicted_vacancies": 2060,
            },
            "Software Engineer": {
                "trend_score": 0.35,
                "market_share": 0.10,
                "predicted_vacancies": 1300,
            },
        }


class DummyCourseFinder:
    def __init__(self):
        self.calls = []

    def get_roadmap_with_courses(self, profession, student_skills, lang="en"):
        self.calls.append(
            {
                "profession": profession,
                "student_skills": list(student_skills),
                "lang": lang,
            }
        )
        course_title = "PyTorch for Deep Learning" if lang == "en" else "PyTorch на практике"
        return (
            {
                "libraries": {
                    "pytorch": {
                        "courses": [
                            {
                                "title": course_title,
                                "platform": "Test Platform",
                                "rating": 4.8,
                                "reviews": 120,
                                "course_url": "https://example.com/course",
                            }
                        ]
                    }
                }
            },
            {"libraries": ["pytorch"]},
        )


class DummyLLM:
    def build_context(
        self,
        skills,
        top_profession,
        alternative_profession,
        final_scores,
        skill_scores,
        demand_scores,
        roadmap_with_courses,
        country='KZ',
    ):
        return f"Context for skills: {', '.join(skills)}"

    def chat(self, context, history, message, *, provider, api_key):
        return f"Mock advisor response: {message}"

    def chat_stream(self, context, history, message, deep=False, *, provider, api_key, tools=None, guide='', reply_hint=''):
        yield "Mock streamed advisor response"


class NoMarket:
    """No live vacancy profiles: recommendations use the built-in 2023 profiles."""
    def get(self):
        return None


@pytest.fixture
def mocked_services(monkeypatch):
    course_finder = DummyCourseFinder()
    monkeypatch.setattr(app_main.app.state.runtime, 'instances', {
        'skill_matcher': DummySkillMatcher(),
        'demand': DummyDemand(), 'course_finder': course_finder, 'llm': DummyLLM(), 'market': NoMarket(),
    })
    guest_sessions.sessions.clear()
    security.buckets.clear()
    return course_finder


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    for _, postings in vacancies.MARKETS.values():  # the lists read from another test's database
        monkeypatch.setattr(postings, '_cache', {})
    # A file, not one shared in-memory connection: requests start background writes (usage events, course lookups),
    # and on a shared connection a rollback in one thread discarded the other thread's rows. Each thread now gets
    # its own connection, and BEGIN IMMEDIATE makes transactions wait for each other instead of failing.
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'careerflow.db'}", connect_args={'check_same_thread': False, 'timeout': 30},
        execution_options={'schema_translate_map': {'careerflow': None}})
    @sa.event.listens_for(engine, 'connect')
    def foreign_keys(connection, record):
        connection.isolation_level = None  # the driver opens no transactions itself; the 'begin' hook below does
        connection.execute('PRAGMA foreign_keys=ON')

    @sa.event.listens_for(engine, 'begin')
    def begin_immediate(connection):
        connection.exec_driver_sql('BEGIN IMMEDIATE')
    tables.metadata.create_all(engine)
    monkeypatch.setattr(database, 'get_engine', lambda: engine)
    yield engine
    engine.dispose()


@pytest.fixture
def client(mocked_services, isolated_db):
    with TestClient(app_main.app, headers={'X-Guest-Token': 'a' * 64}) as test_client:
        yield test_client


@pytest.fixture
def recommendation_response(client):
    response = client.post("/recommend", json=TEST_PROFILE)
    assert response.status_code == 200, response.text
    return response.json()


def store_daily(connection, rows):
    """Add daily history given as one count per profession and skill ('' for the profession itself)."""
    from infrastructure.tables import vacancy_days
    for row in rows:
        this = sa.and_(*(vacancy_days.c[key] == row[key] for key in ('country', 'day', 'profession')))
        stored = connection.execute(sa.select(vacancy_days).where(this)).mappings().first()
        values = dict(stored) if stored else {'open_vacancies': 0, 'new_vacancies': 0, 'skills': {}, 'new_skills': {}}
        if row['skill']:
            values['skills'] = values['skills'] | {row['skill']: row['open_vacancies']}
            values['new_skills'] = values['new_skills'] | {row['skill']: row['new_vacancies']}
        else:
            values |= {key: row[key] for key in ('open_vacancies', 'new_vacancies')}
        values |= {key: row[key] for key in ('country', 'day', 'profession', 'reconstructed')}
        connection.execute(sa.delete(vacancy_days).where(this))
        connection.execute(sa.insert(vacancy_days).values(values))
