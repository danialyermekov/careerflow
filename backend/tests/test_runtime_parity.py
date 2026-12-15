"""Fixed-week outputs from the real artifacts (week ending 2023-10-22 of the precomputed demand table)."""
import hashlib
import json

from datetime import date

import pytest

from conftest import TEST_PROFILE
from infrastructure.ml.course_finder import CourseFinderService
from infrastructure.ml.demand import DemandService
from infrastructure.ml.skill_matcher import SkillMatcherService
from domain.ranking import get_top_profession


def _normalize(value):
    if isinstance(value, dict):
        return {key: _normalize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_normalize(item) for item in value]
    return round(value, 8) if isinstance(value, float) else value


def _digest(value):
    return hashlib.sha256(json.dumps(_normalize(value), sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def test_real_artifacts_preserve_scores(monkeypatch):
    monkeypatch.setattr(DemandService, '_today', lambda self: date(2026, 10, 18))
    demand, matcher = DemandService(), SkillMatcherService()
    scores = {
        'demand': demand.get_scores(),
        'skills': matcher.get_scores(TEST_PROFILE['skills']),
        'ranked_skills': matcher.get_user_skills_ranked(TEST_PROFILE['skills']),
    }
    assert _digest(scores) == 'f0055a61968d2cb49a44b4f865c85b5d44d1c751d58fd7714e457faf148e6e36'
    assert get_top_profession(scores['skills'], scores['demand']) == (
        'Machine Learning Engineer', {'Machine Learning Engineer': 0.9068, 'Data Scientist': 0.8904,
                                      'Data Engineer': 0.4704, 'Cloud Engineer': 0.4361,
                                      'Data Analyst': 0.4217, 'Software Engineer': 0.3888,
                                      'Business Analyst': 0.3767},
        ['Machine Learning Engineer', 'Data Scientist'],
    )
    assert demand.get_scores() == scores['demand']
    assert matcher.get_scores([]) == {name: 0.0 for name in matcher.profession_names}


@pytest.mark.parametrize(('lang', 'expected'), [
    ('en', '063a4cd6039dd27cbd30f9bc2e7204002043054fa5042ad6d8111745041d79e5'),
])
def test_real_catalog_preserves_roadmaps_and_locale_fallback(lang, expected):
    result = CourseFinderService().get_gap_summary_for_all(TEST_PROFILE['skills'], lang=lang)
    assert _digest(result) == expected
