"""Vacancy collection: classification and source parsing, without network or database."""
from datetime import datetime, timezone

import pytest

from ingestion import run
from ingestion.classify import ai_or_ml, extract_skills, profession_for_title
from ingestion.record import Vacancy
from ingestion.sources import freehire, himalayas, remoteok
from ingestion.store import merge_duplicates


@pytest.mark.parametrize(('title', 'expected'), [
    ('Senior Machine Learning Engineer', 'Machine Learning Engineer'),
    ('ML Engineer (Edge / On-Device SLM)', 'Machine Learning Engineer'),
    ('Data Scientist (Masters)', 'Data Scientist'),
    ('Analytics Engineer', 'Data Engineer'),
    ('Senior Data Analyst - SQL, R Shiny and Snowflake', 'Data Analyst'),
    ('Business Analyst', 'Business Analyst'),
    ('Системный аналитик', 'System Analyst'),
    ('Аналитик данных', 'Data Analyst'),
    ('Senior Site Reliability Engineer - Public Cloud', 'Cloud Engineer'),
    ("Senior DevOp's Engineer", 'Cloud Engineer'),
    ('Backend Engineer', 'Backend Developer'),
    ('Senior Java разработчик', 'Backend Developer'),
    ('Senior Software Engineer', 'Software Engineer'),
    ('QA Engineer', 'QA Engineer'),
    ('Developer Relations Lead', None),
    ('Cloud & Strategic Partnerships Manager (EMEA, Remote)', None),
    ('VP, Software Engineering', None),
    ('Account Executive', None),
    ('AI Trainer (Life Sciences), Remote', None),
    ('Mechanical Design Engineer', None),
    ('Системный администратор', 'System Administrator'),
    ('Junior Database Administrator (PostgreSQL)', 'System Administrator'),
    ('Senior JavaScript Test Automation Engineer', 'QA Engineer'),
    ('QA-инженер (Middle)', 'QA Engineer'),
    ('Desarrollador/a Java Senior', 'Backend Developer'),
    ('Senior Android Developer (Kotlin)', 'Mobile Developer'),
    ('Frontend Developer (React)', 'Frontend Developer'),
    ('Fullstack-разработчик', 'Full-stack Developer'),
    ('Программист 1С', '1C Developer'),
    ('Senior Product Manager', 'Product Manager'),
    ('Scrum Master', 'Project Manager'),
    ('UX/UI Designer', 'UI/UX Designer'),
    ('Interior Designer', None),
    ('Cyber Security Engineer', 'Security Engineer'),
    ('IT Support Specialist', 'IT Support Specialist'),
    ('Senior Solutions Architect', 'Solutions Architect'),
    ('Business Process Analyst', 'Business Analyst'),
    ('Records Processing Specialist (Medical Records QA)', None),
    ('Project Manager (веб- и мобильная разработка)', 'Project Manager'),
    ('Customer Support Agent', None),
    # Russian titles as hh.kz writes them
    ('Проектный менеджер', 'Project Manager'),
    ('Менеджер по проектам', 'Project Manager'),
    ('Специалист службы поддержки (со знанием казахского языка)', 'IT Support Specialist'),
    ('IT cпециалист', 'IT Support Specialist'),
    ('Технический специалист (IT)', 'IT Support Specialist'),
    ('Системный инженер', 'System Administrator'),
    ('Инженер по администрированию баз данных Oracle', 'System Administrator'),
    ('Data-аналитик', 'Data Analyst'),
    ('Стажер по анализу данных и геоаналитике', 'Data Analyst'),
    ('AI-инженер / Forward Deployed Engineer', 'AI Engineer'),
    ('Pre-sale инженер', 'Solutions Architect'),
    ('Senior Backend-разработчик (Node.js / TypeScript, интеграции и AI-агенты)', 'Backend Developer'),
    ('Инженер по внедрению AI-агентов и CRM', 'AI Engineer'),
    ('Team Lead QA / Руководитель команды тестирования', 'QA Engineer'),
    ('Инженер встраиваемых систем (Embedded Linux / NVIDIA Jetson)', 'Embedded Engineer'),
    ('Специалист поддержки клиентов банка', None),
    ('Специалист службы заботы о клиентах', None),
    ('Сервисный инженер', 'IT Support Specialist'),
    ('Сервисный инженер по кондиционерам', None),
    ('Специалист по работе с клиентами и внедрению IT-продукта (Customer Success / Support & QA)', 'IT Support Specialist'),
    ('Customer Success Manager', None),
    ('JavaScript Trainee', 'Frontend Developer'),
    ('Quality Assurance Trainee Program', 'QA Engineer'),
    ('Java Sustaining Engineer (Java FX)', 'Backend Developer'),
    ('Менеджер по продукту', 'Product Manager'),
    ('Сетевой инженер', 'System Administrator'),
    ('Инженер по сетям', 'System Administrator'),
    ('Junior Facility Engineer (ЦОД)', 'System Administrator'),
    ('Инженер IBM', 'System Administrator'),
    ('Специалист по речевой аналитике', 'Data Analyst'),
    ('Node.js Developer', 'Backend Developer'),
    ('Senior Full Stack JS Engineer', 'Full-stack Developer'),
    ('Менеджер по логистике, проект по строительству нового блока', None),
    ('Project Manager / Координатор проектирования и строительства', None),
    ('Проектный менеджер в дизайн-студию интерьера', None),
    ('Дизайнер мебели', None),
    ('Дизайнер интерьеров', None),
    ('Менеджер по развитию проектов', None),
    ('Аналитик продаж', None),
    ('Флорист', None),
])
def test_profession_comes_from_the_title(title, expected):
    assert profession_for_title(title) == expected


def test_skills_are_canonical_and_avoid_false_positives():
    text = '<p>We use Python, PostgreSQL &amp; Power BI. JavaScript and C++ help; Spring Boot APIs on K8s.</p>'
    assert set(extract_skills(text)) == {'python', 'postgresql', 'powerbi', 'javascript', 'c++', 'spring', 'kubernetes'}
    assert extract_skills('Go to market, java script, R&D, spring season') == ()


HIMALAYAS_JOB = {
    'title': 'Senior Data Engineer', 'companyName': 'Acme', 'guid': 'https://himalayas.app/companies/acme/jobs/1',
    'applicationLink': 'https://himalayas.app/companies/acme/jobs/1?utm_source=api',
    'locationRestrictions': ['Kazakhstan', 'Poland'], 'seniority': ['Senior'], 'minSalary': 60000,
    'maxSalary': 80000, 'currency': 'EUR', 'salaryPeriod': 'annual', 'pubDate': 1797105031,
    'description': '<p>Airflow, dbt and Snowflake.</p>', '_searched_country': 'KZ',
}


def test_himalayas_job_maps_to_vacancy():
    item = himalayas.parse(HIMALAYAS_JOB)
    assert item == Vacancy(
        source='himalayas', source_id=HIMALAYAS_JOB['guid'], title='Senior Data Engineer', company='Acme',
        url=HIMALAYAS_JOB['applicationLink'], profession='Data Engineer', skills=('airflow', 'snowflake', 'dbt'),
        is_remote=True, worldwide=False, work_format='remote', eligible_countries=('KZ',), seniority='Senior', salary_min=60000,
        salary_max=80000, salary_currency='EUR', salary_period='annual',
        published_at=datetime.fromtimestamp(1797105031, timezone.utc),
        description='Airflow, dbt and Snowflake.',
    )
    assert himalayas.parse({**HIMALAYAS_JOB, 'locationRestrictions': []}).worldwide is True
    assert himalayas.parse({**HIMALAYAS_JOB, 'title': 'Truck Dispatcher'}) is None


def test_remoteok_job_maps_to_vacancy():
    job = {'id': '1138948', 'position': 'DevOps Engineer', 'company': 'Acme', 'tags': ['aws', 'terraform'],
           'location': 'Worldwide', 'salary_min': 90000, 'salary_max': 0, 'date': '2026-12-14T18:20:21+00:00',
           'url': 'https://remoteOK.com/remote-jobs/1138948', 'description': ''}
    item = remoteok.parse(job)
    assert item is not None
    assert (item.profession, item.skills, item.worldwide, item.eligible_countries) == (
        'Cloud Engineer', ('aws', 'terraform'), True, ())
    assert (item.salary_min, item.salary_max, item.salary_currency) == (90000, None, 'USD')
    assert remoteok.parse({**job, 'location': 'US Only'}).worldwide is False


def test_duplicates_from_several_country_searches_merge_countries():
    first = himalayas.parse(HIMALAYAS_JOB)
    second = himalayas.parse({**HIMALAYAS_JOB, '_searched_country': 'PL'})
    assert first and second
    assert [item.eligible_countries for item in merge_duplicates([first, second])] == [('KZ', 'PL')]


class FailingClient:
    def get(self, *args, **kwargs):
        import httpx
        raise httpx.ConnectError('down')


def test_a_failing_source_is_reported_not_fatal(monkeypatch):
    monkeypatch.setattr(remoteok, 'fetch', lambda client: iter([
        {'id': '1', 'position': 'Data Scientist', 'url': 'https://remoteok.com/1', 'location': ''}]))
    jobs, stats, failures = run.collect(FailingClient(), {'himalayas', 'remoteok'})
    assert [job.profession for job in jobs] == ['Data Scientist']
    assert failures and failures[0].startswith('himalayas')


class RecordingConnection:
    def __init__(self):
        self.calls = []

    def execute(self, statement, rows=None):
        from sqlalchemy.dialects import postgresql
        self.calls.append((str(statement.compile(dialect=postgresql.dialect())), rows))

    def begin_nested(self):
        from contextlib import nullcontext
        return nullcontext()


def test_a_posting_the_database_refuses_does_not_lose_the_run(capsys):
    from sqlalchemy.exc import DataError
    from dataclasses import replace
    from ingestion.store import upsert
    item = himalayas.parse(HIMALAYAS_JOB)
    assert item

    class Refusing(RecordingConnection):
        def execute(self, statement, rows=None):
            if any(row['source_id'] == 'bad' for row in rows or ()):
                raise DataError('INSERT', {}, Exception('value too long for type character varying(200)'))
            super().execute(statement, rows)

    connection = Refusing()
    jobs = [replace(item, source_id=key) for key in ('a', 'bad', 'b')]
    assert upsert(connection, jobs, datetime(2026, 12, 19, tzinfo=timezone.utc)) == 2  # type: ignore[arg-type]
    assert [row['source_id'] for _, rows in connection.calls for row in rows] == ['a', 'b']
    assert 'skipped himalayas bad: value too long' in capsys.readouterr().err


def test_a_long_freehire_slug_gets_a_stable_id_that_fits_and_keeps_its_link():
    slug = 'sistemnyi-administrator-' + 'x' * 380
    first, again, other = (freehire.parse({**FREEHIRE_JOB, 'public_slug': value}) for value in (slug, slug, slug + 'y'))
    assert first and again and other
    assert len(first.source_id) == 200 and first.source_id == again.source_id != other.source_id
    assert first.url.endswith(slug)


def test_upsert_keeps_first_seen_and_refreshes_the_rest():
    from ingestion.store import upsert
    item = himalayas.parse(HIMALAYAS_JOB)
    assert item
    connection = RecordingConnection()
    seen = datetime(2026, 12, 15, tzinfo=timezone.utc)
    assert upsert(connection, [item] * 3, seen) == 3  # type: ignore[arg-type]
    sql, rows = connection.calls[0]
    assert 'ON CONFLICT (source, source_id) DO UPDATE' in sql
    assert 'first_seen_at = excluded.first_seen_at' not in sql and 'last_seen_at = excluded.last_seen_at' in sql
    assert rows[0]['skills'] == ['airflow', 'snowflake', 'dbt'] and rows[0]['first_seen_at'] == seen
    # Only Himalayas keeps its text (its pages answer the tracker 403); other sources store none and clear an old one.
    assert rows[0]['description'] == 'Airflow, dbt and Snowflake.' and 'description = excluded.description' in sql
    assert freehire.parse(FREEHIRE_JOB).description is None  # type: ignore[union-attr]


def test_skill_sections_split_required_and_nice_to_have():
    from ingestion.classify import extract_skill_sections
    description = (
        '<h3>About us</h3><p>Backed by Spark Capital. We love Python courses for staff.</p>'
        '<h3>Requirements</h3><ul><li>3+ years with Go and PostgreSQL</li><li>REST APIs, CI/CD</li>'
        '<li>Experience with Kafka is a plus</li></ul>'
        '<p><strong>Nice to have:</strong></p><ul><li>Kubernetes, Terraform</li><li>PostgreSQL tuning</li></ul>'
        '<h3>What we offer</h3><ul><li>Docker swag and Linux laptops</li></ul>')
    required, nice = extract_skill_sections('Backend Engineer', description)
    assert set(required) == {'go', 'postgresql', 'rest api', 'ci/cd'}
    assert set(nice) == {'kafka', 'kubernetes', 'terraform'}


def test_skill_sections_handle_russian_headings_and_plain_text():
    from ingestion.classify import extract_skill_sections
    required, nice = extract_skill_sections(
        'Аналитик данных', '<p>Требования:</p><ul><li>SQL, Excel</li></ul><p>Будет плюсом:</p><ul><li>Python, Airflow</li></ul>')
    assert set(required) == {'sql', 'excel'} and set(nice) == {'python', 'airflow'}
    assert extract_skill_sections('Data Engineer', 'Spark, dbt and Snowflake every day.') == (('spark', 'snowflake', 'dbt'), ())


def test_ambiguous_skill_words_need_context():
    from ingestion.classify import extract_skills
    assert extract_skills('Go beyond the obvious. Meet C-level clients. Objective-C apps. Spark Capital.') == ()
    assert extract_skills('Payments over local rails, SWIFT or stablecoins with swift action.') == ()
    assert set(extract_skills('Python, Go, C or Rust; Swift and Rails; React Native.')) == {
        'python', 'go', 'c', 'rust', 'swift', 'ruby on rails', 'react native'}
    assert set(extract_skills('Ubuntu, TCP/IP, GitHub Actions, HTML/CSS, RESTful services')) == {
        'linux', 'networking', 'ci/cd', 'html', 'css', 'rest api', 'git'}


def test_nice_marker_in_parentheses_only_covers_the_aside():
    from ingestion.classify import extract_skill_sections
    required, nice = extract_skill_sections('Backend Engineer', (
        '<ul><li>Building RESTful APIs (bonus if you have used Redis)</li><li>Azure DevOps (preferred) or Jira</li>'
        '<li>AWS is desired but not required</li></ul>'))
    assert set(required) == {'rest api', 'azure', 'jira'} and set(nice) == {'redis', 'aws'}


def test_r_ml_and_github_need_the_right_context():
    from ingestion.classify import extract_skills
    assert set(extract_skills('Proficient in R for statistics; Shiny apps in R/Shiny; ML engineering')) == {
        'r', 'statistics', 'machine learning'}
    assert extract_skills('R&D budget. Send your GitHub username.') == ()


def test_a_plus_without_verb_and_sales_titles():
    from ingestion.classify import extract_skill_sections, profession_for_title
    required, nice = extract_skill_sections('ML Engineer', '<ul><li>PyTorch (JAX or TensorFlow a plus)</li></ul>')
    assert set(required) == {'pytorch', 'machine learning'} and nice == ('tensorflow',)
    assert profession_for_title('Inside Business Developer') is None


FREEHIRE_JOB = {
    'public_slug': 'data-engineer-acme-ab12', 'source': 'hh', 'title': 'Data Engineer (Middle)', 'company': 'Acme KZ',
    'description': '<p>Требования:</p><ul><li>Python, SQL, Airflow</li></ul><p>Будет плюсом:</p><ul><li>Kafka</li></ul>',
    'countries': ['kz'], 'work_mode': 'onsite', 'skills': ['python'], 'closed_at': None,
    'posted_at': '2026-12-15T15:00:38Z', 'experience_level': 'middle',
    'enrichment': {'salary_min': 900000, 'salary_max': 1200000, 'salary_currency': 'kzt', 'salary_period': 'month'},
    '_searched_country': 'KZ',
}


def test_freehire_job_maps_to_vacancy():
    item = freehire.parse(FREEHIRE_JOB)
    assert item == Vacancy(
        source='freehire', source_id='data-engineer-acme-ab12', title='Data Engineer (Middle)', company='Acme KZ',
        url='https://freehire.me/jobs/data-engineer-acme-ab12', profession='Data Engineer',
        skills=('python', 'sql', 'airflow'), nice_skills=('kafka',), is_remote=False, worldwide=False,
        location_country='KZ', location_city=None, work_format='office', eligible_countries=('KZ',), seniority='Mid-level', salary_min=900000,
        salary_max=1200000, salary_currency='KZT', salary_period='month',
        published_at=datetime(2026, 12, 15, 15, 0, 38, tzinfo=timezone.utc))
    hybrid = freehire.parse({**FREEHIRE_JOB, 'work_mode': 'hybrid', 'cities': ['Astana'], 'location': 'Астана'})
    assert hybrid is not None and hybrid.work_format == 'hybrid' and hybrid.location_city == 'astana' and not hybrid.is_remote


def test_freehire_skips_closed_directly_collected_and_fills_short_postings():
    assert freehire.parse({**FREEHIRE_JOB, 'closed_at': '2026-12-16T00:00:00Z'}) is None
    assert freehire.parse({**FREEHIRE_JOB, 'source': 'himalayas'}) is None
    short = freehire.parse({**FREEHIRE_JOB, 'description': '<p>Data Engineer в Алматы</p>', 'skills': ['python', 'go', 'Apache Spark'],
                            'work_mode': 'remote', 'countries': ['kz', 'uz']})
    assert short.skills == ('python', 'go', 'spark') and short.is_remote and short.location_country is None


class FreehireClient:
    """Two categories; the first spans two pages. Records every request."""

    def __init__(self):
        self.requests = []

    def get(self, url, params=None):
        import httpx
        self.requests.append((url, dict(params or {})))
        if url == freehire.FACETS_URL:
            body = {'data': {'facets': {'category': {'backend': 101, 'qa': 1}}}}
        elif params['category'] == 'backend':
            count = 100 if params['offset'] == 0 else 1
            body = {'data': [{'public_slug': f"b{params['offset'] + i}"} for i in range(count)]}
        else:
            body = {'data': [{'public_slug': 'b0'}, {'public_slug': 'q1'}]}  # b0 also listed under backend
        return httpx.Response(200, json=body, request=httpx.Request('GET', url))


def test_freehire_reads_each_category_once_without_repeats():
    client = FreehireClient()
    jobs = list(freehire.fetch(client, 'KZ', pause=0))
    assert len(jobs) == 102 and len({job['public_slug'] for job in jobs}) == 102
    searches = [params for url, params in client.requests if url == freehire.SEARCH_URL]
    assert [(p['category'], p['offset']) for p in searches] == [('backend', 0), ('backend', 100), ('qa', 0)]
    assert all(p['countries'] == 'KZ' and p['is_tech'] == 'tech' and p['limit'] == 100 for p in searches)


def test_daily_history_counts_open_and_new_vacancies_per_skill():
    from datetime import date
    from ingestion.history import TOTAL, daily_counts
    day = lambda d: datetime(2026, 12, d, 8, tzinfo=timezone.utc)  # noqa: E731
    rows = [
        {'profession': 'Data Engineer', 'skills': ['sql', 'airflow', 'sql'], 'first_seen_at': day(10), 'last_seen_at': day(15)},
        {'profession': 'Data Engineer', 'skills': ['sql'], 'first_seen_at': day(14), 'last_seen_at': day(16)},
        {'profession': 'QA Engineer', 'skills': [], 'first_seen_at': day(1), 'last_seen_at': day(9)},
    ]
    counts = daily_counts(rows, date(2026, 12, 14))
    assert counts == {('Data Engineer', TOTAL): (2, 1), ('Data Engineer', 'sql'): (2, 1), ('Data Engineer', 'airflow'): (1, 0)}
    assert daily_counts(rows, date(2026, 12, 16)) == {('Data Engineer', TOTAL): (1, 0), ('Data Engineer', 'sql'): (1, 0)}
    assert daily_counts(rows, date(2026, 12, 9)) == {('QA Engineer', TOTAL): (1, 0)}


def test_history_rewrites_today_and_reconstructs_only_missing_days():
    from datetime import date
    from ingestion import history

    class Result(list):
        pass

    class Connection:
        def __init__(self):
            self.written: list[tuple] = []
            self.selects = 0
            self.dialect = type('Dialect', (), {'name': 'sqlite'})

        def execute(self, statement, rows=None):
            sql = str(statement)
            if sql.startswith('SELECT careerflow.vacancies'):
                return [type('R', (), {'_mapping': {'profession': 'QA Engineer', 'skills': ['jira'],
                        'first_seen_at': datetime(2026, 12, 13, tzinfo=timezone.utc),
                        'last_seen_at': datetime(2026, 12, 16, tzinfo=timezone.utc)}})()]
            if sql.startswith('SELECT DISTINCT'):
                return [type('R', (), {'day': date(2026, 12, 14)})(), type('R', (), {'day': date(2026, 12, 16)})()]
            if rows is not None:
                self.written += [(row['day'], row['reconstructed']) for row in rows]
            return Result()

    connection = Connection()
    history.record(connection, ['KZ'], datetime(2026, 12, 16, 3, tzinfo=timezone.utc))  # type: ignore[arg-type]
    assert sorted(set(connection.written)) == [(date(2026, 12, 13), True), (date(2026, 12, 15), True), (date(2026, 12, 16), False)]


def test_russian_bonus_lines_spring_microservices_and_oracle():
    from ingestion.classify import extract_skill_sections, extract_skills
    required, nice = extract_skill_sections('Backend разработчик', (
        '<ul><li>программировать на Go больше 3 лет</li><li>понимать микросервисную архитектуру</li>'
        '<li>бонусом будет знание Python (Django/FastApi)</li><li>опыт с Kafka приветствуется</li></ul>'))
    assert set(required) == {'go', 'microservices'} and set(nice) == {'python', 'django', 'fastapi', 'kafka'}
    assert set(extract_skills('Опыт работы с фреймворком Spring; Spring / Vert.x')) == {'spring'}
    assert extract_skills('Spring 2027 internship, spring semester, Spring Break') == ()
    assert set(extract_skills('PostgreSQL / Oracle, SQL')) == {'postgresql', 'oracle', 'sql'}
    assert set(extract_skills('СУБД – ORACLE, MSSQL Server')) == {'oracle', 'sql', 'ms sql server'}
    assert 'oracle' not in extract_skills('Linux (RHEL/Oracle Linux), Oracle Cloud Infrastructure')


def test_freehire_tags_with_hyphens_map_to_our_skills():
    assert set(freehire._canonical(['ci-cd', 'csharp', 'cpp', 'windows-server', 'machine-learning', 'plsql'])) == {
        'ci/cd', 'c#', 'c++', 'windows server', 'machine learning', 'oracle'}


REMOTE_JOB = {**FREEHIRE_JOB, 'source': 'jobgether', 'work_mode': 'remote', 'countries': ['kz', 'in', 'ae'],
              'description': '<p>Python, SQL and Airflow.</p>'}


@pytest.mark.parametrize('location,description,expected', [
    ('Warsaw, Poland', '', 'no'),
    ('Remote - India', '', 'no'),
    ('Uzbekistan', '', 'no'),
    ('', 'This is a fully remote job, the offer is available from: Asia, South Asia, APAC, India', 'no'),
    ('', 'This is a fully remote job, the offer is available from: Anywhere', 'anywhere'),
    ('Remote - Global', '', 'anywhere'),
    ('Armenia, Georgia, Kazakhstan, Uzbekistan', '', 'listed'),
    ('Алматы', '', 'listed'),
    ('Грузия, Сербия, Армения, Казахстан', '', 'listed'),
    ('Asia', '', 'listed'),
    ('', '', 'listed'),
    ('Remote', 'Candidates must be located in the United States.', 'no'),
    ('', 'US-only role, paid in USD.', 'no'),
    ('', 'You must be based in Kazakhstan, Georgia or Armenia.', 'listed'),
    ('Doral, FL', '', 'no'),  # "Oral" is a city of Kazakhstan, "Doral" is not
    ('Oral, Kazakhstan', '', 'listed'),
    ('Oral', '', 'listed'),
    ('', 'US-only role. Oral communication in English.', 'no'),
])
def test_freehire_reads_who_may_apply_from_the_posting(location, description, expected):
    assert freehire.open_to_searched({'location': location}, description) == expected
    item = freehire.parse({**REMOTE_JOB, 'location': location, 'description': f'<p>Python, SQL. {description}</p>'})
    assert item is not None
    assert (item.worldwide, item.eligible_countries) == {
        'anywhere': (True, ()), 'listed': (False, ('KZ',)), 'no': (False, ())}[expected]


def test_freehire_office_job_elsewhere_is_not_counted_for_kazakhstan():
    item = freehire.parse({**FREEHIRE_JOB, 'source': 'linkedin', 'countries': ['kz', 'pl'], 'location': 'Warsaw, Poland'})
    assert item is not None and item.eligible_countries == () and item.location_country is None
    local = freehire.parse({**FREEHIRE_JOB, 'source': 'linkedin', 'location': 'Астана'})
    assert local is not None and local.location_country == 'KZ' and local.eligible_countries == ('KZ',)


@pytest.mark.parametrize('location,description,expected', [
    ('Permanent, London', '', 'no'), ('Manufacturing, Ohio', '', 'no'), ('Perm', '', 'listed'), ('Moscow', '', 'listed'),
    ('', 'Perm role. US-only, paid in USD.', 'no'),
])
def test_freehire_reads_russian_cities_as_whole_words(location, description, expected):
    assert freehire.open_to_searched({'location': location}, description, 'RU') == expected


def test_a_source_that_answers_with_a_page_instead_of_json_fails_alone(monkeypatch):
    import httpx

    def stub(request):
        return httpx.Response(200, text='<html>maintenance</html>')
    with httpx.Client(transport=httpx.MockTransport(stub)) as client:
        jobs, _, failures = run.collect(client, {'himalayas', 'remoteok', 'freehire'})
    assert jobs == [] and sorted(failure.split(':')[0] for failure in failures) == ['freehire', 'himalayas', 'remoteok']


def test_a_posting_that_cannot_be_read_costs_only_itself(monkeypatch):
    good = {'position': 'Data Scientist', 'location': ''}
    raw = [{**good, 'id': str(n), 'url': f'https://remoteok.com/{n}'} for n in range(30)]
    monkeypatch.setattr(remoteok, 'fetch', lambda client: iter([*raw, ['not', 'a', 'dict']]))
    jobs, stats, failures = run.collect(FailingClient(), {'remoteok'})
    assert stats['remoteok']['unreadable'] == 1 and jobs and failures == []
    monkeypatch.setattr(remoteok, 'fetch', lambda client: iter([raw[0], ['not', 'a', 'dict']]))
    assert run.collect(FailingClient(), {'remoteok'})[2] == ['remoteok: 1 of 2 postings could not be read']


def test_a_run_with_a_failed_source_keeps_the_rest_and_ends_red(monkeypatch):
    monkeypatch.setattr(run, 'collect', lambda *args, **kwargs: ([], {}, ['remoteok: ReadTimeout: slow']))
    assert run.main(['--dry-run', '--sources', 'remoteok']) == 1
    monkeypatch.setattr(run, 'collect', lambda *args, **kwargs: ([], {}, []))
    assert run.main(['--dry-run', '--sources', 'remoteok']) == 0


def test_a_posting_whose_link_would_run_a_script_is_not_stored():
    for link in ('javascript:alert(1)', ' https://acme.example/jobs/1', 'data:text/html,x', '//acme.example'):
        with pytest.raises(ValueError):
            himalayas.parse({**HIMALAYAS_JOB, 'applicationLink': link})


@pytest.mark.parametrize('title, expected', [
    # 1C names the product, not the job
    ('Аналитик 1С', 'Business Analyst'),
    ('1C Analyst', 'Business Analyst'),
    ('Программист-аналитик 1С', '1C Developer'),
    ('Консультант 1С', '1C Developer'),
    ('Администратор 1С', 'System Administrator'),
    ('Специалист технической поддержки 1С', 'IT Support Specialist'),
    ('Инженер тестирования 1С (Middle)', 'QA Engineer'),
    ('Оператор 1С', None),
    ('Бухгалтер 1С', None),
    ('Программист 1С (Бухгалтерия)', '1C Developer'),
    ('технический писатель 1С', None),
    # the language after the role, and a hyphen
    ('Разработчик Java', 'Backend Developer'),
    ('Программист разработчик (Python)', 'Backend Developer'),
    ('Kotlin-разработчик', 'Backend Developer'),
    ('Программист JavaScript', 'Frontend Developer'),
    ('Разработчик мобильных приложений', 'Mobile Developer'),
    ('C++ Developer', 'Software Engineer'),
    ('Программист С++', 'Software Engineer'),
    ('C++ Engineer', 'Software Engineer'),
    # the broader rule used to come first
    ('Full-Stack JavaScript Developer', 'Full-stack Developer'),
    ('Frontend-разработчик с навыками UI/UX-дизайна', 'Frontend Developer'),
    ('Senior Frontend QA Engineer', 'QA Engineer'),
    ('ML Product Manager', 'Product Manager'),
    ('Технический менеджер проектов Big Data', 'Project Manager'),
    ('Penetration Tester', 'Security Engineer'),
    ('AQA Java Engineer', 'QA Engineer'),
    ('Software Development Engineer in Test II', 'QA Engineer'),
    # administrators
    ('Администратор ИТ-проектов', 'Project Manager'),
    ('Ведущий системный администратор / Руководитель IT-отдела', 'System Administrator'),
    ('ИТ-специалист / Системный администратор в Фитнес-клуб', 'System Administrator'),
    ('Администратор компьютерного клуба', None),
    # missed before
    ('Руководитель ИТ проектов', 'Project Manager'),
    ('ИТ-специалист', 'IT Support Specialist'),
    ('Инженер по нагрузочному тестированию', 'QA Engineer'),
    # not IT
    ('Инженер-программист станков с ЧПУ', None),
    ('Инженер‑разработчик ВЧ/СВЧ‑устройств', None),
    ('Программист ПЛИС (FPGA)', 'Embedded Engineer'),
    ('Дизайнер-верстальщик', None),
    ('Верстальщик', 'Frontend Developer'),
    ('Специалист клиентской поддержки', None),
    ('Инженер технической поддержки по насосному оборудованию', None),
    ('Преподаватель по информационной безопасности', None),
    ('Developer Advocate', None),
    ('Ведущий архитектор по фасадам', None),
    ('Архитектор ПО (Битрикс24)', 'Solutions Architect'),
])
def test_titles_from_the_december_export(title, expected):
    assert profession_for_title(title) == expected


def test_a_bare_administrator_needs_a_sign_of_it():
    from ingestion.classify import is_it_role
    assert not is_it_role('System Administrator', 'Администратор (г. Галич)', ())
    assert is_it_role('System Administrator', 'Старший администратор', ('linux', 'docker'))
    assert is_it_role('System Administrator', 'Системный администратор', ())


@pytest.mark.parametrize('text, expected', [
    ('Опыт с REST, знание MSSQL и С#', {'rest api', 'sql', 'ms sql server', 'c#'}),
    ('Знание машинного обучения, математической статистики, XGBoost', {'machine learning', 'statistics', 'gradient boosting'}),
    ('Настройка межсетевых экранов, резервное копирование, IP-телефония', {'firewalls', 'backup', 'voip'}),
    ('Ремонт и настройка ПК, заправка картриджей, групповые политики', {'pc hardware', 'active directory'}),
    ('Требования ФСТЭК и 152-ФЗ, работа с СКЗИ, DLP', {'fstec', 'cryptography', 'dlp'}),
    ('Написание тест-кейсов, регрессионное тестирование, Swagger', {'test design', 'manual testing', 'swagger'}),
    ('Составление технических заданий и ТЗ, анализ требований', {'requirements'}),
    ('ПЛК Siemens, SCADA, STM32', {'plc', 'microcontrollers'}),
    ('Разработка на 1С-Битрикс, PHP', {'bitrix', 'php'}),
    ('1С:Предприятие 8.3, интеграция с Битрикс24', {'1c', 'bitrix'}),
    ('JS/TS, Nest.js, Redux, SCSS', {'javascript', 'typescript', 'nestjs', 'redux', 'css'}),
    ('Kafka, Oracle, Redis', {'kafka', 'oracle', 'redis'}),
])
def test_skills_in_russian_wording(text, expected):
    assert set(extract_skills(text)) == expected


@pytest.mark.parametrize('text', [
    'Разработка по ТЗ и сопровождение', 'Ведение статистики обращений', 'Помогаем бизнесу строить нейросети будущего',
    'The rest of the team, step 7: an offer', 'Unity of purpose, unreal growth', 'Работа в дружной команде', 'Oracle Cloud partner',
])
def test_russian_wording_that_names_no_skill(text):
    assert extract_skills(text) == ()


@pytest.mark.parametrize('title, expected', [
    ('Python Team Lead', 'Backend Developer'), ('Тимлид PHP', 'Backend Developer'), ('Java', 'Backend Developer'),
    ('Программист 1С-Битрикс', 'Backend Developer'), ('Разработчик Битрикс24', 'Backend Developer'), ('Программист 1С', '1C Developer'),
    ('Vue.js Middle', 'Frontend Developer'), ('React Team Lead', 'Frontend Developer'), ('React Native Developer', 'Mobile Developer'),
    ('ИИ-инженер', 'AI Engineer'), ('Промпт-инженер', 'AI Engineer'), ('Бизнес-аналитик по внедрению ИИ', 'Business Analyst'),
    ('Автоматизатор тестирования', 'QA Engineer'), ('Тест-аналитик', 'QA Engineer'), ('Lead QA', 'QA Engineer'),
    ('Linux-инженер', 'System Administrator'), ('Сисадмин', 'System Administrator'), ('Embedded Linux Engineer', 'Embedded Engineer'),
    ('ИТ-инженер', 'IT Support Specialist'), ('Техник ПК', 'IT Support Specialist'),
    ('BI-разработчик', 'Data Analyst'), ('Веб-аналитик', 'Data Analyst'), ('Аналитик бизнес-процессов', 'Business Analyst'),
    ('Менеджер ИТ-проектов', 'Project Manager'), ('Дизайнер интерфейсов', 'UI/UX Designer'), ('Инженер СЗИ', 'Security Engineer'),
    ('Инженер технической поддержки (СКЗИ)', 'IT Support Specialist'), ('Tech Lead', 'Software Engineer'),
    ('Руководитель группы разработки', 'Software Engineer'), ('Release Engineer', 'Cloud Engineer'),
    ('Аналитик продаж', None), ('Инженер по качеству', None), ('Начальник отдела ИТ', None), ('Team Lead', None), ('Дизайнер интерьера', None),
])
def test_titles_no_rule_knew_before_december_25(title, expected):
    assert profession_for_title(title) == expected


@pytest.mark.parametrize('title, skills, expected', [
    ('AI Engineer', ('pytorch', 'pandas'), 'AI Engineer'),  # one of the two in the title decides alone
    ('ML Engineer', ('llm', 'rag'), 'Machine Learning Engineer'),
    ('ML Engineer (ML/LLM, AI-агенты для MedTech)', ('llm', 'rag', 'pytorch'), 'AI Engineer'),
    ('ML-разработчик (NLP/LLM)', ('llm', 'pytorch', 'mlops'), 'Machine Learning Engineer'),
    ('AI / ML Engineer', ('llm', 'pytorch'), 'Machine Learning Engineer'),
    ('AI/ML Engineer', (), 'Machine Learning Engineer'),
    ('Data Scientist (LLM)', ('pandas', 'statistics'), 'AI Engineer'),
    ('Data Scientist', ('llm', 'rag'), 'Data Scientist'),
])
def test_ai_and_machine_learning_are_told_apart(title, skills, expected):
    assert ai_or_ml(profession_for_title(title), title, skills) == expected


@pytest.mark.parametrize('title, expected', [
    ('Системный аналитик', 'System Analyst'),
    ('Senior Systems Analyst', 'System Analyst'),
    ('Бизнес/системный аналитик', 'Business Analyst'),
    ('Системный аналитик 1С', 'Business Analyst'),
    ('Программист микроконтроллеров STM32', 'Embedded Engineer'),
    ('Firmware Developer', 'Embedded Engineer'),
    ('QA Engineer (Embedded)', 'QA Engineer'),
    ('Инженер-программист АСУ ТП', 'Software Engineer'),
])
def test_system_analysts_and_embedded_engineers_are_professions_of_their_own(title, expected):
    assert profession_for_title(title) == expected
