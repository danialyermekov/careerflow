"""The free preview cuts its context at a fixed length; the cut must not take the user's own skills."""
from application import ai_trial


def test_a_long_roadmap_does_not_push_out_the_user_skills():
    result = {'top_profession': 'Data Analyst', '_formData': {'skills': ['sql']}, 'roadmap_with_courses': {'own': 'plan'},
              'roadmaps_by_profession': {'text': 'x' * 30000}}
    text = ai_trial.context(result)
    assert len(text) == 20000 and '"existing_skills": ["sql"]' in text and '"own": "plan"' in text
