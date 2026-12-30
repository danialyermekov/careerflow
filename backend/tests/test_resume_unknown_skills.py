"""What a resume lists as a skill and CareerFlow does not know is named, not dropped without a word."""
import time

import pytest

from infrastructure.resume_parser import UNKNOWN_SHOWN, parse_resume_text


@pytest.mark.parametrize('text, unknown', [
    ('Data Scientist\nНавыки: Python, SQL, SHAP, Optuna, Matplotlib', ['SHAP', 'Optuna', 'Matplotlib']),
    ('Skills\nPython\nJest\nCypress\nExperience\nAcme Corp', ['Jest']),
    ('Технический стек\n• React, Jest и Cypress\n• Zustand\nОбразование\nKBTU', ['Jest', 'Zustand']),
    ('Skills: Python, SHAP,\nOptuna, SQL\nAcme Corp', ['SHAP', 'Optuna']),  # a list of two lines
    ('Навыки\nЯзыки программирования: Python, SQL\nБиблиотеки: SHAP, Optuna\nЯзыки: English, Deutsch', ['SHAP', 'Optuna']),
    ('ML: Python, CatBoost, SHAP', ['SHAP']),  # not called skills, but most of the list is
    ('Skills: Python (Pandas, Optuna), Docker / Podman', ['Optuna', 'Podman']),
    ('Skills: Python - 3 years, SQL (advanced), shap, SHAP.', ['shap']),
])
def test_listed_skills_nobody_knows_are_named_once(text, unknown):
    assert parse_resume_text(text)['unknown'] == unknown


@pytest.mark.parametrize('text', [
    'Python, SQL, Docker',
    'Навыки: Python, ответственность, работа в команде, English B2, Teamwork',
    'Built a service for Acme, Globex and Initech in Python',
    'Almaty, Kazakhstan, me@example.com, github.com/me',
    'Skills: SQL, https://example.com, me@example.com, +7 701 000 00 00',
    'Хочу изучить: Python, SQL, Optuna',
    '',
])
def test_what_is_not_an_unknown_skill_is_left_out(text):
    assert parse_resume_text(text)['unknown'] == []


def test_the_answer_of_the_site_names_them_and_a_long_list_is_cut(client):
    listed = ', '.join(f'Tool{chr(97 + n)}{chr(97 + n)}' for n in range(26))
    response = client.post('/parse-resume', content=f'Skills: SQL, {listed}'.encode(), headers={'x-filename': 'cv.txt'})
    body = response.json()
    assert body['skills'] == ['SQL'] and len(body['unknown']) == UNKNOWN_SHOWN and body['unknown'][0] == 'Toolaa'


def test_a_huge_list_is_read_quickly():
    started = time.perf_counter()
    parse_resume_text('Skills: ' + ', '.join(f'x{n}y' for n in range(40_000)))
    parse_resume_text('\n'.join(f'a{n}, b{n}, c{n}' for n in range(15_000)))
    assert time.perf_counter() - started < 10
