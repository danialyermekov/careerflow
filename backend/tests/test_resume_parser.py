"""Reading an uploaded resume (infrastructure.resume_parser) and the skills found in it."""
import io
import time
import zipfile

import pytest

from application.vacancy_matches import canonical_skills
from domain.skill_labels import skill_label
from infrastructure.resume_parser import parse_resume_text, resume_skills
from ingestion.classify import SKILL_PATTERNS


def docx(*paragraphs):
    body = ''.join(f'<w:p><w:r><w:t>{text}</w:t></w:r></w:p>' for text in paragraphs)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr('word/document.xml', f'<?xml version="1.0"?><w:document><w:body>{body}</w:body></w:document>')
    return buffer.getvalue()


def upload(client, name, content):
    return client.post('/parse-resume', content=content, headers={'x-filename': name})


@pytest.mark.parametrize('text, skills', [
    ('C++, C#', {'C++', 'C#'}),
    ('Опыт: питон, докер, постгрес и эксель', {'Python', 'Docker', 'PostgreSQL', 'Excel'}),
    ('Node.js, Vue.js', {'Node.js', 'Vue'}),
    ('JS, TS', {'JavaScript', 'TypeScript'}),
    ('Responsible for the rest of the team, took some rest', set()),
    ('RESTful services', {'REST API'}),
    ('Писал на джаваскрипте', {'JavaScript'}),
])
def test_skills_in_resume_text(text, skills):
    assert set(resume_skills(text)) == skills


@pytest.mark.parametrize('text, role, skills', [
    ('Иванов Иван\nЖелаемая должность и зарплата\nJava-разработчик\nОпыт: Spring Boot.\nХочу изучить Go и Kubernetes.', 'Backend Developer', {'Java', 'Spring'}),
    ('iOS Developer. Swift, UIKit.', 'Mobile Developer', {'Swift', 'iOS'}),
    ('Инженер по тестированию. Postman, Python. Опыта с Java нет.', 'QA Engineer', {'Postman', 'Python'}),
    ('Деректер аналитигі\nSQL', 'Data Analyst', {'SQL'}),
    ('Python әзірлеушісі\nDocker', 'Backend Developer', {'Python', 'Docker'}),
    ('Жүйелік әкімші\nLinux', 'System Administrator', {'Linux'}),
    ('Ақпараттық қауіпсіздік маманы\nLinux', 'Security Engineer', {'Linux'}),
    ('Java Developer\nРазработка микросервисов на Spring Boot, интеграция с Kafka. Хочу изучить Go и\nKubernetes.\nDocker', 'Backend Developer',
     {'Java', 'Microservices', 'Spring', 'Kafka', 'Docker'}),
    ('Должность: Аналитик данных\nSQL', 'Data Analyst', {'SQL'}),
    ('Student. Coursework: data structures and algorithms. Kubernetes, Docker, CI/CD', '', {'Kubernetes', 'Docker', 'CI/CD'}),
    ('Главный бухгалтер\nВедение учёта в 1С, Excel', '', {'1C', 'Excel'}),
    ('Senior .NET Developer. C#, ASP.NET Core.', 'Backend Developer', {'C#'}),
])
def test_a_resume_names_its_role_and_only_the_skills_the_person_has(text, role, skills):
    parsed = parse_resume_text(text)
    assert (parsed['role'], set(parsed['skills'])) == (role, skills)


@pytest.mark.parametrize('text', [' ' * 200_000, '\n' * 200_000, ' \n' * 100_000, ('x' * 70 + '\n') * 3_000])
def test_a_file_of_blanks_is_read_at_once(text):
    started = time.perf_counter()
    parse_resume_text(text)
    assert time.perf_counter() - started < 10


def test_every_label_is_understood_when_the_form_sends_it_back():
    lost = {skill for skill in SKILL_PATTERNS if canonical_skills([skill_label(skill)]) != {skill}}
    assert lost == set()


def test_docx_is_read_with_its_paragraphs_apart(client):
    response = upload(client, 'resume.docx', docx('Data Analyst', 'Python', 'R&amp;D: SQL'))
    assert response.status_code == 200
    body = response.json()
    assert body['skills'] == ['Python', 'SQL'] and body['role'] == 'Data Analyst'
    assert 'Data Analyst Python R&D: SQL' == body['text_preview']


def test_russian_text_in_windows_encoding_is_read(client):
    response = upload(client, 'resume.txt', 'Аналитик, знаю питон и SQL'.encode('cp1251'))
    assert response.json()['skills'] == ['Python', 'SQL']


@pytest.mark.parametrize('name, content', [
    ('resume.pdf', b'%PDF-1.4 broken'),
    ('resume.docx', b'PK\x03\x04 broken'),
    ('resume.doc', b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1' + b'\x00' * 64),
])
def test_unreadable_files_are_the_uploaders_to_fix(client, name, content):
    assert upload(client, name, content).status_code == 400
