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


def sections(*lines, title='Разработчик'):
    required, nice = extract_skill_sections(title, ''.join(f'<p>{line}</p>' for line in lines))
    return set(required), set(nice)


@pytest.mark.parametrize('heading', [
    'Будет преимуществом', 'Будет плюсом', 'Большим плюсом будет', 'Плюсом будет, если вы', 'Как преимущество:', 'Желательно',
    'Nice to have', '<strong>Желательные навыки</strong>', '<strong>Conocimientos Muy Valorables</strong>',
])
def test_a_nice_heading_needs_no_colon_or_bold(heading):
    assert sections('Требования', 'Python', heading, 'Docker', 'Kafka') == ({'python'}, {'docker', 'kafka'})


def test_the_next_section_ends_the_nice_one():
    assert sections('Будет плюсом', 'Docker', 'Обязанности', 'Писать на Python') == ({'python'}, {'docker'})
    assert sections('Python', 'Будет плюсом', 'Docker', 'Условия', 'Курсы по Kafka') == ({'python'}, {'docker'})


@pytest.mark.parametrize('line', [
    'Требования: Python. Будет плюсом: Docker, Kafka.', 'Python; желательно: Docker, Kafka', 'Python. Знание Docker и Kafka будет плюсом.',
    'Знание Docker, Kafka будет преимуществом. Уверенный Python.', 'Python. Docker и Kafka. Будет плюсом.',
    'Python is a must. Docker and Kafka are a plus.', 'Python. Плюсом будут Docker и Kafka.', 'Python. Docker и Kafka будут плюсом.',
    'Python, желательно Docker, Kafka', 'Python (желательно знание Docker, Kafka', 'Уверенный Python; опыт с Docker и Kafka — преимущество',
])
def test_a_marker_covers_only_its_own_part_of_the_line(line):
    assert sections(line) == ({'python'}, {'docker', 'kafka'})


def test_the_preceding_requirement_stays_when_the_marker_is_in_brackets():
    assert sections('SQL (желательно PostgreSQL). Python') == ({'sql', 'python'}, {'postgresql'})


@pytest.mark.parametrize('line', ['Пишем на Go, не дорабатываем ядро на PHP', 'Не используем PHP. Пишем на Go.', "We don't use PHP, only Go"])
def test_what_the_posting_does_not_do_is_not_a_skill(line):
    assert sections(line) == ({'go'}, set())


def test_a_negation_ends_with_its_clause():
    assert sections('Не только Python, но и Docker')[0] == {'python', 'docker'}
    assert sections('Не работаем по выходным, пишем на Python')[0] == {'python'}


def test_certificates_an_employer_pays_for_are_not_skills():
    assert sections('Python', '<strong>We invest in your growth</strong>', 'Cloud Certifications: GCP, Azure and AWS', title='Engineer') == ({'python'}, set())
    assert sections('Python', 'Certification compensation (AWS, PMP, etc)', title='Engineer') == ({'python'}, set())


def test_a_skill_of_the_duties_that_is_listed_as_a_plus_is_a_plus():
    assert sections('Обязанности:', 'Сервисы на Python и Go', 'Требования:', 'Python', 'Будет плюсом:', 'Go') == ({'python'}, {'go'})
    assert sections('Обязанности:', 'Сервисы на Go', 'Требования:', 'Python') == ({'python', 'go'}, set())
    assert sections('Требования:', 'Go', 'Будет плюсом:', 'Go') == ({'go'}, set())


@pytest.mark.parametrize('text, skill', [
    ('Protection against SQL Injection and XSS', 'sql'), ('Защита от SQL-инъекций', 'sql'), ('No SQL databases', 'sql'),
    ('Knowledge of star/snowflake schema', 'snowflake'), ('Star and snowflake schemas', 'snowflake'), ('snowflake / star schema', 'snowflake'),
    ('Part-time | Php 30,000 – 40,000/month', 'php'), ('AWS D1.1 welding code', 'aws'),
    ('Предложения по оптимизации бизнес-процессов', 'bpmn'), ('Find high-value AI use cases', 'requirements'),
    ('Превращать прототипы моделей в production-сервисы', 'prototyping'), ('Build prototypes to test assumptions early', 'prototyping'),
    ('Настройка DHCP и VLAN', 'vpn'), ('Present to teams and management stakeholders', 'stakeholder management'),
])
def test_words_that_only_look_like_a_skill(text, skill):
    assert skill not in extract_skills(text)


@pytest.mark.parametrize('text, skill', [
    ('SQL', 'sql'), ('T-SQL, NoSQL', 'sql'), ('PostgreSQL and SQL', 'sql'), ('Snowflake, dbt', 'snowflake'), ('Snowflake or Redshift', 'snowflake'),
    ('star/snowflake schema', 'data modeling'), ('Star and snowflake schemas', 'data modeling'), ('PHP 8, Laravel', 'php'), ('PHP 8.3', 'php'), ('AWS, GCP', 'aws'),
    ('Моделирование бизнес-процессов', 'bpmn'), ('BPMN 2.0', 'bpmn'), ('Writing use cases', 'requirements'), ('User stories', 'requirements'),
    ('Прототипирование в Figma', 'prototyping'), ('Создание интерактивных прототипов', 'prototyping'), ('Макеты и прототипы', 'prototyping'), ('Create prototypes, mock-ups', 'prototyping'),
    ('Настройка DHCP и VLAN', 'networking'), ('Настройка VPN', 'vpn'), ('Manage stakeholders', 'stakeholder management'),
    ('Сервисы на GO', 'go'), ('Стек: Oracle, Airflow', 'oracle'), ('Хорошее знание Oracle', 'oracle'), ('Arquitecturas basadas en microservicios', 'microservices'),
    ('Strong background in monitoring tools', 'monitoring'), ('Настройка мониторинга и логирования', 'monitoring'),
    ('Знание классического ML, статистики', 'statistics'), ('Проектирование моделей данных', 'data modeling'), ('Automation testing', 'test automation'),
])
def test_the_skill_itself_is_still_found(text, skill):
    assert skill in extract_skills(text)


@pytest.mark.parametrize('text', ['Ведение статистики', 'Мониторинг цен конкурентов', 'Настройка мониторинга цен'])
def test_reporting_and_watching_prices_are_not_technical_skills(text):
    assert not set(extract_skills(text)) & {'statistics', 'monitoring'}


@pytest.mark.parametrize('title, level', [
    ('CISO / Руководитель направления', 'Senior'), ('Руководитель группы разработки', 'Senior'), ('Начальник отдела тестирования', 'Senior'),
    ('Руководитель внедрения ИИ', 'Senior'), ('Руководитель проектов', 'Mid-level'), ('Руководитель IT-проектов', 'Mid-level'),
    ('Руководитель цифровых проектов', 'Mid-level'), ('Руководитель продукта', 'Mid-level'), ('Помощник руководителя', 'Mid-level'),
])
def test_heads_of_teams_are_senior_whatever_the_experience(title, level):
    assert stated_level(title, 'Mid-level') == level


@pytest.mark.parametrize('skill, texts', [
    ('ai agents', ('Building AI agents', 'Agentic workflows', 'Разработка ИИ-агентов', 'Function calling, RAG', 'Мультиагентные системы')),
    ('ai coding tools', ('Claude Code or Cursor', 'GitHub Copilot', 'Опыт работы с Cursor')),
    ('vector databases', ('Vector databases', 'Qdrant, Redis', 'Векторные базы данных', 'pgvector')),
    ('unit testing', ('Unit tests', 'unit-testing', 'Модульное тестирование', 'Юнит-тесты', 'JUnit 5, Mockito', 'Jest')),
    ('code review', ('Code reviews', 'Участие в код-ревью', 'Ревью кода')),
    ('oop', ('OOP', 'Знание ООП', 'Принципы SOLID', 'Design patterns', 'Паттерны проектирования', 'Object-oriented programming')),
])
def test_skills_added_after_the_audit(skill, texts):
    for text in texts:
        assert skill in extract_skills(text), text


@pytest.mark.parametrize('text', [
    'Агентские договоры, страховой агент, support agents', 'Database cursors and a cursor in PL/SQL', 'Cursor pagination', 'Vector graphics, векторная графика',
    'Business unit, test environment', 'Review of documents, peer review', 'Solid experience, solid knowledge', 'We jest a lot', 'Design systems and patterns',
])
def test_words_close_to_the_added_skills(text):
    assert not set(extract_skills(text)) & {'ai agents', 'ai coding tools', 'vector databases', 'unit testing', 'code review', 'oop'}
