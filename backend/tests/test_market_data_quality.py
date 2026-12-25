"""Market data fixes from the 18 December 2026 QA audit (docs/qa-audit-2026-12-18.md, items 1-8)."""
import pytest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from application.market_history import build
from domain.postings import distinct_postings, is_fresh, posting_key, week_change
from infrastructure import content_store
from ingestion.classify import RULES_SINCE, extract_skill_sections, is_it_role, profession_for_title, without_company_skills
from ingestion.free_courses import choose
from ingestion.sources import hh, himalayas

NOW = datetime(2026, 12, 18, 9, tzinfo=timezone.utc)


# 1. Non-IT postings inside IT professions

def test_financial_analysts_and_graphic_designers_are_not_it_professions():
    assert profession_for_title('Financial Analyst — German language') is None
    assert profession_for_title('Графический дизайнер') is None
    assert profession_for_title('Senior Motion Designer') is None
    assert profession_for_title('Social & Motion Brand Designer') is None
    # The IT ones stay.
    assert profession_for_title('Product Analyst — Fintech') == 'Data Analyst'
    assert profession_for_title('Junior UX/UI-дизайнер') == 'UI/UX Designer'
    assert profession_for_title('Web Designer') == 'UI/UX Designer'


@pytest.mark.parametrize('title, profession', [
    ('Инженер по автоматизации тестирования', 'QA Engineer'), ('Ведущий инженер тестирования/QA (веб)', 'QA Engineer'),
    ('Инженер нагрузочного тестирования (антифрод)', 'QA Engineer'), ('Стажер QA', 'QA Engineer'), ('Начальник отдела тестирования', 'QA Engineer'),
    ('Инженер‑технолог по сборке и тестированию электронных модулей', None), ('Ведущий специалист центра языкового тестирования', None),
    ('Администратор геологических баз данных/специалист QA/QC', 'System Administrator'),
    ('Cистемный аналитик', 'Business Analyst'), ('Системный-аналитик (аутстаф)', 'Business Analyst'),  # the first has a Latin C
    ('Специалист техподдержки', 'IT Support Specialist'), ('Инженер второй линии поддержки', 'IT Support Specialist'),
    ('Специалист поддержки клиентов', None), ('Инженер по безопасной разработке', 'Security Engineer'),
    ('Специалист по управлению уязвимостями', 'Security Engineer'), ('Специалист по промышленной безопасности', None),
    ('Инженер компьютерных сетей', 'System Administrator'), ('Инженер Hadoop', 'Data Engineer'), ('Senior DevOps Hadoop', 'Cloud Engineer'),
    ('Project менеджер', 'Project Manager'),
])
def test_titles_the_collection_of_25_december_left_out(title, profession):
    assert profession_for_title(title) == profession


def test_project_and_product_managers_count_only_with_a_sign_of_it_work():
    # Shop fitting, medical equipment, fridges: hh files them under the same roles.
    assert not is_it_role('Project Manager', 'Проектный менеджер по оснащению магазинов (направление Daily)',
                          ('excel', 'requirements', '1c'))
    assert not is_it_role('Project Manager', 'Менеджер проектов (комплексное оснащение медицинских учреждений)', ())
    assert not is_it_role('Project Manager', 'Project Lead, Construction & Development', ('stakeholder management',))
    assert not is_it_role('Product Manager', 'Продакт-менеджер КБТ (категория холодильники)', ('excel',))
    # IT in the title, or a technical skill asked for.
    assert is_it_role('Project Manager', 'Менеджер IT-проектов / IT Project Manager', ('requirements',))
    assert is_it_role('Project Manager', 'Project manager (веб- и мобильная разработка)', ())
    assert is_it_role('Project Manager', 'Менеджер по проектам', ('jira', 'requirements', 'confluence'))
    assert is_it_role('Product Manager', 'Product manager в Krisha.kz (Core)', ('product management',))
    assert is_it_role('Data Analyst', 'Аналитик', ())  # other professions are not checked


# 3. hh levels from the title

def test_a_level_in_the_title_wins_over_hh_experience():
    assert hh.seniority('Senior Data Analyst', 'between3And6') == 'Senior'
    assert hh.seniority('Lead DataAnalyst', 'between3And6') == 'Senior'
    assert hh.seniority('Ведущий аналитик данных', 'between1And3') == 'Senior'
    assert hh.seniority('Middle Data Analyst', 'moreThan6') == 'Mid-level'
    assert hh.seniority('Junior Data Analyst', 'between1And3') == 'Entry-level'
    assert hh.seniority('Data Analyst', 'between3And6') == 'Mid-level'
    assert hh.seniority('Data Analyst', 'between1And3') is None
    assert hh.seniority('Senior стажёр', 'noExperience') == 'Entry-level'
    # "Лидер" and "лидерство" are words, not a level.
    assert hh.seniority('Аналитик данных (лидерство приветствуется)', 'between1And3') is None


# 4. Skills from the employer's name

def test_the_employers_name_names_no_skill():
    required, _ = extract_skill_sections('Менеджер по продажам IT', '<p>RUBY MARKET — сеть магазинов. Нужен Excel.</p>',
                                         company='RUBY MARKET')
    assert 'ruby' not in required and 'excel' in required
    required, _ = extract_skill_sections('1С разработчик', '<p>Spark Логистика ищет разработчика 1С.</p>',
                                         company='ТОО «Spark Логистика»')
    assert 'spark' not in required and '1c' in required
    # Skills stored before the fix lose only what the name explains.
    assert without_company_skills(('ruby', 'excel'), 'RUBY MARKET') == ('excel',)
    assert without_company_skills(('ruby', 'excel'), None) == ('ruby', 'excel')


# 2 and 5. Duplicates and one freshness rule

def posting(source, company, title, published=NOW - timedelta(days=3)):
    return {'source': source, 'profession': 'Data Analyst', 'company': company, 'title': title,
            'published_at': published, 'first_seen_at': published, 'last_seen_at': NOW}


def test_copies_differing_in_spelling_count_once():
    rows = [posting('hh', 'BI Group', 'Аналитик данных'), posting('freehire', 'BI Group. BI Service', 'Аналитик Данных'),
            posting('hh', 'ЗАММЛЕР КАЗАХСТАН', 'Senior Oracle PL/SQL Developer'),
            posting('freehire', 'Заммлер Казахстан. ИТ Департамент', 'Senior Oracle PL/SQL Developer'),
            posting('hh', 'My Startups', '1С-разработчик'), posting('freehire', 'My Startups', '1C разработчик'),
            posting('hh', 'Lifted (an Upwork company)', 'Data Engineer'),
            posting('freehire', 'Lifted, an Upwork Company™', 'Data Engineer'),
            posting('hh', 'АО «Kcell»', 'Product Analyst'), posting('freehire', 'Kcell', 'Product Analyst')]
    assert len(distinct_postings(rows)) == 5
    # Different employers stay apart, quoted names included.
    assert posting_key(posting('hh', '«AsiaGeoCentre-kz» (АзияГеоЦентр-кз)', 'Проектный менеджер')) != \
        posting_key(posting('hh', '«Qazaq Building Project»', 'Проектный менеджер'))


def test_freshness_is_decided_by_day():
    edge = NOW.replace(hour=18) - timedelta(days=60)  # 60 days before, late in the day in Kazakhstan (23:00, UTC+5)
    row = posting('hh', 'Kcell', 'Data Analyst', published=edge)
    assert is_fresh(row, NOW) and is_fresh(row, NOW.date()) and is_fresh(row, NOW.replace(hour=18, minute=59))
    assert not is_fresh(row, NOW + timedelta(days=1))


# 8. Courses

def course(title, url):
    return {'title': title, 'course_url': url, 'platform': 'Stepik'}


def test_titles_mixing_latin_and_cyrillic_letters_are_not_offered():
    mixed = course('Data Analysis and Statistics in Ecology аnd Landscape Study', 'https://stepik.org/1')  # Cyrillic "а"
    clean = course('Introduction to Statistics', 'https://stepik.org/2')
    assert choose([{'en': [mixed, clean]}], 'en') == [clean]
    assert choose([{'ru': [course('Основы 1С и Power BI', 'https://stepik.org/3')]}], 'ru')  # digits and spaces are fine


def test_filling_a_missing_skill_never_replaces_stored_courses(isolated_db):
    stored = [{'title': 'Get started with Microsoft data analytics', 'platform': 'Microsoft Learn'}]
    content_store.upsert_skill_courses([('powerbi', 'en', stored)])
    content_store.upsert_skill_courses([('powerbi', 'en', []), ('tableau', 'en', [])], keep_existing=True)
    assert content_store.get_skill_courses(['powerbi', 'tableau'], 'en') == {'powerbi': stored, 'tableau': []}
    # The weekly refresh still rewrites.
    content_store.upsert_skill_courses([('powerbi', 'en', [])])
    assert content_store.get_skill_courses(['powerbi'], 'en') == {'powerbi': []}



# 6. The change column

def test_changes_are_not_measured_across_the_day_the_rules_changed(monkeypatch):
    """Fewer Project Managers after RULES_SINCE is a stricter count, not a shrinking market."""
    monkeypatch.setattr('application.market_history.RULES_CHANGES', (RULES_SINCE,))  # whatever changed the days before
    days = [RULES_SINCE - timedelta(days=2), RULES_SINCE - timedelta(days=1), RULES_SINCE, RULES_SINCE + timedelta(days=1)]
    totals = [{'day': day, 'profession': 'Project Manager', 'open_vacancies': open_, 'new_vacancies': 0, 'reconstructed': False}
              for day, open_ in zip(days, (310, 315, 182, 185))]
    market = build(totals, [], {}, 7)
    assert market['compared_from'] == RULES_SINCE
    assert market['professions'][0]['change'] == 3
    assert week_change(market) == 3
    assert week_change(build(totals[:3], [], {}, 7)) is None  # the rules changed on the last day
    assert week_change({**market, 'new_sources': ['hh']}) is None
    before = build(totals[:2], [], {}, 7)
    assert before['compared_from'] == days[0] and week_change(before) == 5
    assert isinstance(RULES_SINCE, date)


def test_nice_to_have_leaves_out_skills_the_user_has():
    from application.vacancy_matches import match_vacancies
    rows = [{'title': 'Data Analyst', 'skills': ['sql', 'python'], 'nice_skills': ['docker', 'tableau']}]
    job = match_vacancies(rows, ['sql', 'python', 'docker'])['ready'][0]
    assert job['nice_skills'] == ['tableau']


def test_an_offer_counts_as_reaching_an_interview():
    from application.job_applications import summary
    data = summary([{'status': 'offer', 'history': [{'status': 'applied'}]}], [])
    assert data['reached'] == {'interview': 1, 'offer': 1}


@pytest.mark.parametrize('title, profession', [
    ('.NET Developer', 'Backend Developer'),
    ('.NET Developer Trainee', 'Backend Developer'),
    ('Senior .Net Developer (SP)', 'Backend Developer'),
    ('Strong Middle Golang (Almaty)', 'Backend Developer'),
    ('Senior Java', 'Backend Developer'),
    ('Senior Java Android Developer', 'Mobile Developer'),
    ('Middle Java QA Automation', 'QA Engineer'),
    ('Senior Go-to-Market Manager', None),
])
def test_dotnet_and_grade_with_a_server_language_are_backend(title, profession):
    assert profession_for_title(title) == profession


def test_a_remote_posting_limited_to_another_country_in_its_title_is_not_open_here():
    from ingestion.eligibility import title_names_elsewhere
    for title in ('PHP Backend Developer (Laravel) - UKRAINE ONLY', 'Backend Engineer (India)', 'Data Analyst - Remote India',
                  'Project Manager (US-Based, Remote)', 'Solutions Architect - United Kingdom', 'Lead Architect (UAE, Remote)'):
        assert title_names_elsewhere(title), title
    # Working hours, customers and regions wide enough for Kazakhstan do not limit the candidate.
    for title in ('Middle Java разработчик (US Business Hours)', 'Backend Engineer - US Stocks', 'Solutions Engineer (EMEA)',
                  'Django Developer (Non-US/Non-EU Position)', 'QA Engineer (India, Kazakhstan)', 'Senior Backend Engineer'):
        assert not title_names_elsewhere(title), title
    job = {'guid': 'g', 'applicationLink': 'https://himalayas.app/x', '_searched_country': 'KZ', 'seniority': ['Mid-level']}
    assert himalayas.parse({**job, 'title': 'Backend Developer - UKRAINE ONLY'}) is None
    assert himalayas.parse({**job, 'title': 'Senior Backend Developer'}).seniority == 'Senior'


def test_the_level_in_the_title_wins_over_the_label_of_the_source():
    from ingestion.classify import stated_level
    assert stated_level('Senior Backend Developer', 'Mid-level') == 'Senior'
    assert stated_level('Junior QA Engineer', None) == 'Entry-level'
    assert stated_level('Backend Developer', 'Senior') == 'Senior'
    assert stated_level('Senior Product Manager', 'Director') == 'Director'
    assert stated_level('Member of Technical Staff, Backend', 'Mid-level') == 'Mid-level'


def test_smaller_cities_and_regions_in_brackets_are_recognised():
    from domain.postings import normalize_city
    assert normalize_city('Степногорск') == 'stepnogorsk' and normalize_city('Капчагай') == 'konaev'
    assert normalize_city('Киров (Кировская область)', 'RU') == 'kirov'
    assert normalize_city('Набережные Челны', 'RU') == 'naberezhnye-chelny'
    assert normalize_city('Тула') is None  # Russia's, not Kazakhstan's


def test_the_site_names_every_city_it_can_show():
    from domain.postings import CITY_TABLES
    names = (Path(__file__).parents[2] / 'frontend' / 'src' / 'data' / 'cities.js').read_text(encoding='utf-8')
    missing = [slug for table in CITY_TABLES.values() for slug in set(table.values())
               if f"{slug}: [" not in names and f"'{slug}': [" not in names]
    assert missing == []
