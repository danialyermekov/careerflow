"""Progress impact recalculation using the same ranking formula as /recommend."""
from fastapi.testclient import TestClient

from application.market_profiles import build_profiles
from application.recommendations import RecommendationService
from application.runtime import Runtime
from infrastructure import content_store, market_store


LIVE_ROWS = (
    [{'profession': 'Data Analyst', 'skills': ['sql', 'python', 'powerbi', 'tableau', 'excel']}] * 30
    + [{'profession': 'Backend Developer', 'skills': ['python', 'sql', 'docker', 'postgresql']}] * 35
    + [{'profession': 'Frontend Developer', 'skills': ['javascript', 'react.js', 'css', 'typescript']}] * 30
)

VACANCY_ROWS = [
    {
        'title': 'Junior Data Analyst', 'company': 'Kaspi', 'url': 'https://example.com/1', 'source': 'freehire',
        'seniority': 'entry-level', 'salary_min': None, 'salary_max': None, 'salary_currency': None,
        'salary_period': None, 'worldwide': False, 'is_remote': False, 'location_country': 'KZ',
        'published_at': None, 'skills': ['sql', 'python', 'powerbi'], 'nice_skills': [],
    },
    {
        'title': 'BI Analyst', 'company': 'Kolesa', 'url': 'https://example.com/2', 'source': 'freehire',
        'seniority': 'entry-level', 'salary_min': None, 'salary_max': None, 'salary_currency': None,
        'salary_period': None, 'worldwide': False, 'is_remote': False, 'location_country': 'KZ',
        'published_at': None, 'skills': ['sql', 'powerbi', 'tableau'], 'nice_skills': [],
    },
    {
        'title': 'Product Analyst', 'company': 'Freedom', 'url': 'https://example.com/3', 'source': 'freehire',
        'seniority': 'mid-level', 'salary_min': None, 'salary_max': None, 'salary_currency': None,
        'salary_period': None, 'worldwide': False, 'is_remote': True, 'location_country': 'KZ',
        'published_at': None, 'skills': ['sql', 'python', 'powerbi', 'tableau'], 'nice_skills': [],
    },
]


class _FixedMarket:
    def get(self):
        return build_profiles(LIVE_ROWS, min_jobs=25)


class _LLMStub:
    def build_context(self, **kwargs):
        return 'context'


class _CourseStub:
    def find_courses(self, skill, lang='en'):
        return []


def _service() -> RecommendationService:
    runtime = Runtime()
    runtime.instances = {'market': _FixedMarket(), 'llm': _LLMStub(), 'course_finder': _CourseStub()}
    return RecommendationService(runtime)


def test_marking_skill_increases_coverage_ready_vacancies_and_rank(monkeypatch):
    monkeypatch.setattr(content_store, 'get_skill_courses', lambda skills, lang: {})
    monkeypatch.setattr(market_store, 'list_recent_vacancies', lambda profession, country, since: VACANCY_ROWS)
    service = _service()

    baseline = service.recommend({'skills': ['Python', 'SQL'], 'lang': 'en'})
    assert baseline['top_profession'] == 'Backend Developer'

    impact = service.evaluate_progress(
        profession='Data Analyst',
        skills=['Python', 'SQL'],
        done_skills=['analyst_tools::powerbi', 'analyst_tools::tableau'],
    )
    assert impact['profession'] == 'Data Analyst'
    assert impact['marked_count'] == 2
    assert impact['key_skills_total'] == 4  # one of Power BI and Tableau is enough
    assert impact['key_skills_before'] == 2
    assert impact['key_skills_after'] == 3
    assert impact['demand_coverage_before'] is not None
    assert impact['demand_coverage_after'] is not None
    assert impact['demand_coverage_after'] > impact['demand_coverage_before']
    assert impact['ready_vacancies_before'] == 1
    assert impact['ready_vacancies_after'] == 3
    assert impact['rank_before'] == 2
    assert impact['rank_after'] == 1
    assert impact['total_professions'] == 3
    assert impact['score_after'] > impact['score_before']

    # Baseline ranking with the original profile remains identical.
    baseline_again = service.recommend({'skills': ['Python', 'SQL'], 'lang': 'en'})
    assert baseline_again['final_scores'] == baseline['final_scores']


def test_progress_impact_works_without_vacancies_db(monkeypatch):
    def _boom(*args, **kwargs):
        raise RuntimeError('database unavailable')

    monkeypatch.setattr(market_store, 'list_recent_vacancies', _boom)
    service = _service()

    impact = service.evaluate_progress(
        profession='Data Analyst',
        skills=['Python', 'SQL'],
        done_skills=['analyst_tools::powerbi'],
    )
    assert impact['key_skills_before'] == 2
    assert impact['key_skills_after'] == 3
    assert impact['demand_coverage_before'] is not None
    assert impact['demand_coverage_after'] is not None
    assert impact['demand_coverage_after'] > impact['demand_coverage_before']
    assert impact['ready_vacancies_before'] is None
    assert impact['ready_vacancies_after'] is None
    assert impact['rank_before'] == 2
    assert impact['rank_after'] == 1


def test_progress_impact_endpoint(monkeypatch):
    from api.dependencies import get_recommendation_service
    from main import app

    monkeypatch.setattr(market_store, 'list_recent_vacancies', lambda profession, country, since: VACANCY_ROWS)
    service = _service()
    app.dependency_overrides[get_recommendation_service] = lambda: service
    try:
        client = TestClient(app)
        response = client.post(
            '/recommendation/progress-impact',
            json={
                'profession': 'Data Analyst',
                'skills': ['Python', 'SQL'],
                'done_skills': ['analyst_tools::powerbi'],
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body['profession'] == 'Data Analyst'
        assert body['key_skills_before'] == 2
        assert body['key_skills_after'] == 3
        assert body['ready_vacancies_before'] == 1
        assert body['ready_vacancies_after'] == 3
        assert body['rank_before'] == 2
        assert body['rank_after'] == 1
    finally:
        app.dependency_overrides.pop(get_recommendation_service, None)
