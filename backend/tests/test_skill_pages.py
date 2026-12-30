import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from api.routes import site, vacancies
from application.profession_pages import profession_slug
from application.seo_summary import summary
from application.skill_pages import SKILL_PAGES, SKILLS_BY_SLUG, resolve_skill, skill_overview, skills_overview
from domain.skill_labels import LOCAL_SKILLS, skill_label
from ingestion.classify import SKILL_PATTERNS

NOW = datetime(2026, 12, 24, 6, tzinfo=timezone.utc)
FRONTEND = Path(__file__).resolve().parents[2] / 'frontend/src'


def posting(number, skills, profession='Data Analyst', **extra):
    return {'title': f'Job {number}', 'company': f'Company {number}', 'url': f'https://example.org/{number}', 'source': 'freehire', 'source_id': str(number),
            'profession': profession, 'skills': skills, 'nice_skills': [], 'location_country': 'KZ', 'location_city': None, 'seniority': None,
            'experience': None, 'work_format': 'office', 'is_remote': False, 'worldwide': False, 'eligible_countries': ['KZ'],
            'published_at': NOW, 'first_seen_at': NOW, 'last_seen_at': NOW,
            'salary_min': None, 'salary_max': None, 'salary_currency': None, 'salary_period': None, **extra}


@pytest.fixture
def postings(monkeypatch):
    rows = [posting(1, ['sql', 'python'], seniority='Entry-level'), posting(2, ['sql', 'excel'], first_seen_at=NOW - timedelta(days=20)),
            posting(3, ['sql', 'docker'], 'Backend Developer', location_country=None), posting(4, ['java'], 'Backend Developer')]
    monkeypatch.setattr(vacancies.market_vacancies, 'load', lambda profession: [row for row in rows if profession in (None, row['profession'])])
    monkeypatch.setattr(vacancies.market_vacancies, '_cache', {})
    return rows


def test_the_site_and_the_server_have_pages_for_the_same_skills():
    source = (FRONTEND / 'data/skillPages.js').read_text(encoding='utf8')
    listed = re.search(r'export const SKILL_PAGES = \[([^]]*)]', source)
    assert listed and re.findall(r"'([^']+)'", listed[1]) == list(SKILL_PAGES)
    assert set(SKILL_PAGES) <= set(SKILL_PATTERNS) and len(SKILLS_BY_SLUG) == len(SKILL_PAGES)
    assert {f'{lang}skills/{slug}' for slug in SKILLS_BY_SLUG for lang in ('', 'ru/', 'kk/')} <= site.PUBLIC_PAGES


def test_the_site_writes_the_name_of_every_skill_as_the_server_does():
    """The address of a skill's page is made of the name, so two spellings would be two addresses."""
    source = (FRONTEND / 'data/skillLabels.js').read_text(encoding='utf8')
    labels = {quoted or plain: label for quoted, plain, label in re.findall(r"(?:'([^']+)'|(\w+)): '([^']+)'", source.split('LOCAL_SKILLS')[0])}
    named = {skill: labels.get(skill, skill[:1].upper() + skill[1:]) for skill in SKILL_PATTERNS}
    assert named == {skill: skill_label(skill) for skill in SKILL_PATTERNS}


def test_a_translated_skill_reads_the_same_everywhere_and_is_understood_when_typed():
    from application.vacancy_matches import canonical_skills
    source = (FRONTEND / 'data/skillLabels.js').read_text(encoding='utf8')
    for lang, names in LOCAL_SKILLS.items():
        block = source.split(f'\n  {lang}: {{', 1)[1].split('\n  },', 1)[0]
        assert dict(re.findall(r"'([^']+)': '([^']+)'", block)) == names
        assert set(names) <= set(SKILL_PATTERNS)
        for skill, name in names.items():
            assert canonical_skills([name]) == {skill}, name
            assert skill_label(skill, lang) == name != skill_label(skill)


def test_a_skill_is_found_by_its_name_synonym_and_address():
    assert {resolve_skill(raw) for raw in ('PostgreSQL', 'postgres', ' postgresql ')} == {'postgresql'}
    assert resolve_skill('ci-cd') == 'ci/cd' and resolve_skill('Power BI') == resolve_skill('power-bi') == 'powerbi'
    assert resolve_skill('quantum gardening') is None


def test_networking_has_a_page_with_sentences_that_read_well(postings):
    """/market lists it among the most wanted skills, and it was the one without a link."""
    assert resolve_skill('Сети') == SKILLS_BY_SLUG['networking'] == 'networking'
    postings.append(posting(5, ['networking', 'linux'], 'System Administrator'))
    page, _ = summary('ru/skills/networking', postings)
    assert 'навык «Сети» требуют 1 из 5' in page and 'Что просят вместе с навыком «Сети»' in page


def test_overview_of_a_skill_counts_who_asks_for_it_and_with_what(postings):
    found = skill_overview([*postings, {**postings[0], 'source_id': '99'}], 'sql')  # the last is a repost of the first
    assert (found['open'], found['total'], found['share'], found['in_country'], found['remote']) == (3, 4, 0.75, 2, 1)
    assert found['new_7d'] == 2 and found['junior'] == 1
    assert found['professions'] == [{'profession': 'Data Analyst', 'slug': 'data-analyst', 'open': 2, 'share': 1.0},
                                    {'profession': 'Backend Developer', 'slug': 'backend-developer', 'open': 1, 'share': 0.5}]
    assert [row['skill'] for row in found['with']] == ['docker', 'excel', 'python']
    empty = skill_overview([], 'sql')
    assert empty['open'] == 0 and empty['share'] is None and empty['professions'] == [] and empty['market_salary'] is None
    paid = [{**postings[0], 'title': f'Job {n}', 'source_id': f'p{n}', 'skills': ['sql' if n < 5 else 'go'], 'salary_min': pay, 'salary_max': pay, 'salary_currency': 'KZT', 'salary_period': 'month'}
            for n, pay in enumerate([600_000] * 5 + [400_000] * 6)]
    compared = skill_overview(paid, 'sql')
    assert (compared['groups'][0]['median'], compared['market_salary']['median'], compared['market_salary']['count']) == (600_000, 400_000, 11)


def test_skills_are_listed_from_the_most_wanted(postings):
    listed = skills_overview(postings)
    assert listed['items'][0] == {'skill': 'sql', 'slug': 'sql', 'open': 3, 'share': 0.75}
    assert len(listed['items']) == len(SKILL_PAGES)


def test_skill_endpoints(client, postings, monkeypatch):
    day = NOW.date()
    monkeypatch.setattr(vacancies.market_history, '_load', lambda profession, since: (
        [{'day': day - timedelta(days=ago), 'profession': 'Data Analyst', 'open_vacancies': 4, 'new_vacancies': 0, 'reconstructed': bool(ago)} for ago in (1, 0)],
        [{'day': day - timedelta(days=ago), 'skill': 'sql', 'open_vacancies': 3 - ago} for ago in (1, 0)], {}))
    monkeypatch.setattr(vacancies.market_history, '_load_sources', None)
    monkeypatch.setattr(vacancies.market_history, '_cache', {})
    body = client.get('/market/skill', params={'skill': 'SQL'}).json()
    assert body['skill'] == 'sql' and body['open'] == 3 and len(body['levels']) == 5
    assert [(point['open'], point['share'], point['reconstructed']) for point in body['history']['series']] == [(2, 0.5, True), (3, 0.75, False)]
    assert client.get('/market/skill', params={'skill': 'java'}).json()['history'] is None
    assert client.get('/market/skill', params={'skill': 'quantum gardening'}).status_code == 404
    assert client.get('/market/skill').status_code == 422
    assert client.get('/market/skills').json()['items'][0]['skill'] == 'sql'


def test_free_courses_for_a_skill(client, monkeypatch):
    from application import course_lookup

    def course(title, **extra):
        return {'title': title, 'platform': 'Stepik', 'language': 'ru', 'price_type': 'free', 'course_url': f'https://stepik.org/{title}', 'hours': 9, **extra}
    stored = {'ru': [course('paid', price_type='paid'), course('no address', course_url=None), course('script', course_url='javascript:alert(1)'),
                     *(course(name) for name in 'abcd')], 'kk': [], 'en': [course('english', language='en')]}
    asked = []

    def read(skills, lang):
        asked.append(lang)
        return {name: stored[lang] for name in skills}
    monkeypatch.setattr(course_lookup.content_store, 'get_skill_courses', read)
    russian = client.get('/market/skill/courses', params={'skill': 'SQL', 'lang': 'ru'}).json()
    assert russian['skill'] == 'sql' and [item['title'] for item in russian['items']] == ['a', 'b', 'c'] and asked == ['ru']
    assert russian['items'][0]['url'] == 'https://stepik.org/a' and russian['items'][0]['hours'] == 9
    # Nothing in Kazakh: a course in Russian beats none.
    assert client.get('/market/skill/courses', params={'skill': 'sql', 'lang': 'kk'}).json()['items'] == russian['items']
    assert client.get('/market/skill/courses', params={'skill': 'sql', 'lang': 'de'}).status_code == 422
    monkeypatch.setattr(course_lookup.content_store, 'get_skill_courses', lambda skills, lang: None)  # the table cannot be read
    assert client.get('/market/skill/courses', params={'skill': 'sql'}).json()['items'] == []


def test_vacancies_and_companies_are_filtered_by_a_skill(client, postings):
    def titles(**params):
        return {row['title'] for row in client.get('/market/vacancies', params=params).json()['items']}
    assert titles(skill='sql') == {'Job 1', 'Job 2', 'Job 3'}
    assert titles(skill='SQL', profession='Backend Developer') == {'Job 3'}
    assert client.get('/market/vacancies', params={'skill': 'quantum gardening'}).status_code == 404
    assert client.get('/market/companies', params={'skill': 'docker'}).json()['total'] == 1
    matched = client.post('/market/vacancies/match', json={'skills': ['sql'], 'skill': 'docker'}).json()
    assert [row['title'] for row in matched['items']] == ['Job 3']
    assert vacancies.market_vacancies.count_saved_search({'skill': 'docker'}) == (1, 0)


@pytest.mark.parametrize('lang', ['', 'ru/', 'kk/'])
def test_pages_hold_the_numbers_for_search_engines(postings, lang):
    block, dataset = summary(f'{lang}skills/sql', postings)
    prefix = f'/{lang}'.rstrip('/')
    assert f'href="{prefix}/professions/data-analyst"' in block and 'Docker' in block and 'Job 1' in block
    assert '{' not in block and 'SQL' in dataset['name']
    index, _ = summary(f'{lang}skills', postings)
    assert f'<a href="{prefix}/skills/sql">SQL</a>' in index and '75%' in index and '/skills/kotlin' not in index
    assert summary(f'{lang}skills/nothing', postings) is None


def test_slugs_have_no_signs_that_need_escaping():
    assert all(re.fullmatch(r'[a-z0-9]+(-[a-z0-9]+)*', slug) for slug in SKILLS_BY_SLUG)
    assert profession_slug(skill_label('ci/cd')) == 'ci-cd'
