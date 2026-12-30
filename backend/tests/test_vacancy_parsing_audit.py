"""Cases from the audit of 300 parsed vacancies on 29 December 2026. Wording is shortened or invented, never a posting's text."""
import pytest

from ingestion.classify import extract_skill_sections, extract_skills, is_it_role, profession_for_title, stated_level


@pytest.mark.parametrize('title', [
    'QA/QC Engineer — Electrical', 'QA/QC Engineer — Mechanical', 'QA/QC Engineer — CSA',
    'QA/QC Engineer / Инженер по обеспечению качества (Welding, NDT)', 'Инженер QA/QC (сварка)',
    'Quality Assurance Specialist, Global Underwriting Philosophy',
])
def test_quality_control_of_sites_and_plants_is_not_software_testing(title):
    assert profession_for_title(title) is None


def test_a_bare_qa_qc_title_needs_a_sign_of_software():
    assert not is_it_role('QA Engineer', 'QA/QC Manager', ('test design', 'stakeholder management', 'excel'))
    assert is_it_role('QA Engineer', 'QA/QC Engineer', ('test design', 'postman'))
    assert is_it_role('QA Engineer', 'QA/QC Engineer (mobile app)', ())
    assert is_it_role('QA Engineer', 'QA Engineer', ())
    for title in ('QA/QC Engineer', 'Quality Assurance Engineer', 'QA Automation Engineer'):
        assert profession_for_title(title) == 'QA Engineer'


@pytest.mark.parametrize('title, profession', [
    ('Entry-Level Remote Job - Generative AI Content Reviewer', None),
    ('Malay AI Evaluation Specialist (Singaporean Dialect)', None),
    ('AI Language Specialist | Danish L2 Expertise', None),
    ('LLM Evaluation Engineer', 'Machine Learning Engineer'),
    ('AI Specialist', 'Machine Learning Engineer'),
    ('Generative AI Engineer', 'Machine Learning Engineer'),
])
def test_raters_of_model_answers_are_not_ml_engineers(title, profession):
    assert profession_for_title(title) == profession
