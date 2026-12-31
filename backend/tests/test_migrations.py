from io import StringIO
from alembic import command
from alembic.config import Config
from pathlib import Path

def test_initial_migration_is_additive_private_and_auth_linked():
    output = StringIO()
    config = Config(str(Path(__file__).parents[1] / 'alembic.ini'), output_buffer=output)
    command.upgrade(config, '0001_public_beta', sql=True)
    sql = output.getvalue()
    assert sql.index('CREATE SCHEMA IF NOT EXISTS careerflow') < sql.index('CREATE TABLE careerflow.alembic_version')
    assert 'REFERENCES auth.users (id) ON DELETE CASCADE' in sql
    assert sql.count('ENABLE ROW LEVEL SECURITY') == 8
    assert 'REVOKE ALL ON SCHEMA careerflow FROM PUBLIC, anon, authenticated' in sql
    assert 'DROP TABLE' not in sql

def test_public_feedback_migration_preserves_private_rows_and_secures_votes():
    output = StringIO()
    config = Config(str(Path(__file__).parents[1] / 'alembic.ini'), output_buffer=output)
    command.upgrade(config, 'head', sql=True)
    sql = output.getvalue()
    assert 'CREATE TABLE careerflow.feedback_votes' in sql
    assert 'CONSTRAINT uq_feedback_vote_user UNIQUE (feedback_id, user_id)' in sql
    assert 'ADD COLUMN public_consent BOOLEAN DEFAULT false NOT NULL' in sql
    assert sql.count('ENABLE ROW LEVEL SECURITY') == 30
    for name in ('ai_trial_usage', 'ai_trial_budget', 'ai_trial_ip', 'vacancies', 'vacancy_daily', 'vacancy_days', 'skill_courses',
                 'usage_events', 'telegram_subscriptions', 'job_applications', 'job_application_events',
                 'telegram_links', 'telegram_link_codes', 'og_images', 'cli_device_codes', 'cli_tokens',
                 'saved_searches', 'salary_daily', 'market_breakdown_daily', 'profession_metrics_daily',
                 'company_weekly'):
        assert f'CREATE TABLE careerflow.{name}' in sql
        assert f'REVOKE ALL ON TABLE careerflow.{name} FROM PUBLIC, anon, authenticated' in sql
    assert 'DROP TABLE' not in sql
    assert 'UPDATE careerflow.feedback SET updated_at = created_at' in sql


def test_job_applications_migration_is_private_and_cascades_with_the_user():
    output = StringIO()
    config = Config(str(Path(__file__).parents[1] / 'alembic.ini'), output_buffer=output)
    command.upgrade(config, '0009_telegram_subscriptions:0010_job_applications', sql=True)
    sql = output.getvalue()
    assert 'REFERENCES careerflow.users (id) ON DELETE CASCADE' in sql
    assert 'REFERENCES careerflow.job_applications (id) ON DELETE CASCADE' in sql
    assert 'CONSTRAINT uq_job_application_posting UNIQUE (user_id, source, source_id)' in sql
    assert 'DROP TABLE' not in sql


def test_telegram_links_migration_is_private_and_cascades_with_the_user():
    output = StringIO()
    config = Config(str(Path(__file__).parents[1] / 'alembic.ini'), output_buffer=output)
    command.upgrade(config, '0010_job_applications:0011_telegram_links', sql=True)
    sql = output.getvalue()
    assert sql.count('REFERENCES careerflow.users (id) ON DELETE CASCADE') == 2
    assert 'CONSTRAINT uq_telegram_link_chat UNIQUE (chat_id)' in sql
    assert 'ALTER TABLE careerflow.job_applications ADD COLUMN reminded_at TIMESTAMP WITH TIME ZONE' in sql
    assert sql.count('ENABLE ROW LEVEL SECURITY') == 2
    assert 'DROP TABLE' not in sql


def test_vacancy_experience_migration_only_adds_a_column():
    output = StringIO()
    config = Config(str(Path(__file__).parents[1] / 'alembic.ini'), output_buffer=output)
    command.upgrade(config, '0011_telegram_links:0012_vacancy_experience', sql=True)
    sql = output.getvalue()
    assert 'ALTER TABLE careerflow.vacancies ADD COLUMN experience VARCHAR(10)' in sql
    assert 'DROP' not in sql


def test_og_images_migration_is_additive_and_locked_down():
    output = StringIO()
    config = Config(str(Path(__file__).parents[1] / 'alembic.ini'), output_buffer=output)
    command.upgrade(config, '0012_vacancy_experience:0013_og_images', sql=True)
    sql = output.getvalue()
    assert 'CREATE TABLE careerflow.og_images' in sql
    assert 'ENABLE ROW LEVEL SECURITY' in sql
    assert 'REVOKE ALL ON TABLE careerflow.og_images FROM PUBLIC, anon, authenticated' in sql
    assert 'DROP' not in sql


def test_application_details_migration_only_adds_columns():
    output = StringIO()
    config = Config(str(Path(__file__).parents[1] / 'alembic.ini'), output_buffer=output)
    command.upgrade(config, '0013_og_images:0014_application_details', sql=True)
    sql = output.getvalue()
    assert 'ALTER TABLE careerflow.job_applications ADD COLUMN description TEXT' in sql
    assert 'ALTER TABLE careerflow.job_applications ADD COLUMN published_at TIMESTAMP WITH TIME ZONE' in sql
    assert 'DROP' not in sql


def test_cli_auth_migration_is_private_and_cascades_with_the_user():
    output = StringIO()
    config = Config(str(Path(__file__).parents[1] / 'alembic.ini'), output_buffer=output)
    command.upgrade(config, '0015_vacancy_description:0016_cli_auth', sql=True)
    sql = output.getvalue()
    assert sql.count('REFERENCES careerflow.users (id) ON DELETE CASCADE') == 2
    assert 'CREATE TABLE careerflow.cli_device_codes' in sql
    assert 'CREATE TABLE careerflow.cli_tokens' in sql
    assert 'CONSTRAINT uq_cli_device_user_code UNIQUE (user_code)' in sql
    assert 'CONSTRAINT uq_cli_token_hash UNIQUE (token_hash)' in sql
    assert sql.count('ENABLE ROW LEVEL SECURITY') == 2
    assert 'DROP TABLE' not in sql


def test_vacancy_city_and_format_migration_only_adds_columns():
    output = StringIO()
    config = Config(str(Path(__file__).parents[1] / 'alembic.ini'), output_buffer=output)
    command.upgrade(config, '0016_cli_auth:0017_vacancy_city_and_format', sql=True)
    sql = output.getvalue()
    assert 'ALTER TABLE careerflow.vacancies ADD COLUMN location_city VARCHAR(60)' in sql
    assert 'ALTER TABLE careerflow.vacancies ADD COLUMN work_format VARCHAR(16)' in sql
    assert 'DROP' not in sql


def test_saved_searches_migration_is_private_and_cascades_with_the_user():
    output = StringIO()
    config = Config(str(Path(__file__).parents[1] / 'alembic.ini'), output_buffer=output)
    command.upgrade(config, '0017_vacancy_city_and_format:0018_saved_searches', sql=True)
    sql = output.getvalue()
    assert 'CREATE TABLE careerflow.saved_searches' in sql
    assert 'REFERENCES careerflow.users (id) ON DELETE CASCADE' in sql
    assert 'CONSTRAINT uq_saved_search_user_name UNIQUE (user_id, name)' in sql
    assert 'ENABLE ROW LEVEL SECURITY' in sql
    assert 'REVOKE ALL ON TABLE careerflow.saved_searches FROM PUBLIC, anon, authenticated' in sql
    assert 'DROP TABLE' not in sql


def test_skills_partial_migration_only_adds_a_column_with_a_default():
    output = StringIO()
    config = Config(str(Path(__file__).parents[1] / 'alembic.ini'), output_buffer=output)
    command.upgrade(config, '0018_saved_searches:0019_skills_partial', sql=True)
    sql = output.getvalue()
    assert 'ALTER TABLE careerflow.vacancies ADD COLUMN skills_partial BOOLEAN DEFAULT false NOT NULL' in sql
    assert 'DROP' not in sql


def test_vacancies_last_seen_index_migration_is_additive():
    output = StringIO()
    config = Config(str(Path(__file__).parents[1] / 'alembic.ini'), output_buffer=output)
    command.upgrade(config, '0019_skills_partial:0020_vacancies_last_seen_index', sql=True)
    sql = output.getvalue()
    assert 'CREATE INDEX ix_vacancies_last_seen ON careerflow.vacancies (last_seen_at DESC)' in sql
    assert 'DROP' not in sql


def test_market_analytics_snapshots_migration_is_additive_and_locked_down():
    output = StringIO()
    config = Config(str(Path(__file__).parents[1] / 'alembic.ini'), output_buffer=output)
    command.upgrade(config, '0020_vacancies_last_seen_index:0021_market_analytics_snapshots', sql=True)
    sql = output.getvalue()
    for name in ('salary_daily', 'market_breakdown_daily', 'profession_metrics_daily', 'company_weekly'):
        assert f'CREATE TABLE careerflow.{name}' in sql
        assert f'ALTER TABLE careerflow.{name} ENABLE ROW LEVEL SECURITY' in sql
        assert f'REVOKE ALL ON TABLE careerflow.{name} FROM PUBLIC, anon, authenticated' in sql
    assert sql.count('ENABLE ROW LEVEL SECURITY') == 4
    assert 'DROP' not in sql


def test_daily_totals_index_migration_only_adds_indexes():
    output = StringIO()
    config = Config(str(Path(__file__).parents[1] / 'alembic.ini'), output_buffer=output)
    command.upgrade(config, '0022_vacancies_url_index:0023_daily_totals_index', sql=True)
    sql = output.getvalue()
    assert ("CREATE INDEX ix_vacancy_daily_totals ON careerflow.vacancy_daily (country, day) "
            "INCLUDE (profession, open_vacancies, new_vacancies, reconstructed) WHERE skill = ''") in sql
    assert sql.count('CREATE INDEX') == 5
    assert 'DROP' not in sql


def test_compact_history_migration_copies_the_days_and_keeps_the_old_table():
    output = StringIO()
    config = Config(str(Path(__file__).parents[1] / 'alembic.ini'), output_buffer=output)
    command.upgrade(config, '0023_daily_totals_index:0024_vacancy_days', sql=True)
    sql = output.getvalue()
    assert 'CREATE TABLE careerflow.vacancy_days' in sql
    assert 'ALTER TABLE careerflow.vacancy_days ENABLE ROW LEVEL SECURITY' in sql
    assert 'REVOKE ALL ON TABLE careerflow.vacancy_days FROM PUBLIC, anon, authenticated' in sql
    assert 'FROM careerflow.vacancy_daily GROUP BY country, day, profession' in sql
    assert 'DROP' not in sql and 'DELETE' not in sql


def test_salary_gross_migration_only_adds_nullable_column():
    output = StringIO()
    config = Config(str(Path(__file__).parents[1] / 'alembic.ini'), output_buffer=output)
    command.upgrade(config, '0024_vacancy_days:0025_vacancy_salary_gross', sql=True)
    sql = output.getvalue()
    assert 'ALTER TABLE careerflow.vacancies ADD COLUMN salary_gross BOOLEAN' in sql
    assert 'NOT NULL' not in sql and 'UPDATE careerflow.vacancies' not in sql and 'DROP' not in sql

