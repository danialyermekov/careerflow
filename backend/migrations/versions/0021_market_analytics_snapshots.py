"""Daily salary, market breakdown, profession velocity, and weekly company analytics snapshots."""
from alembic import op
import sqlalchemy as sa

revision = '0021_market_analytics_snapshots'
down_revision = '0020_vacancies_last_seen_index'
branch_labels = None
depends_on = None

NEW_TABLES = (
    'salary_daily',
    'market_breakdown_daily',
    'profession_metrics_daily',
    'company_weekly',
)


def upgrade():
    op.create_table(
        'salary_daily',
        sa.Column('day', sa.Date, primary_key=True),
        sa.Column('country', sa.String(2), primary_key=True),
        sa.Column('profession', sa.String(100), primary_key=True),
        sa.Column('level', sa.String(20), primary_key=True),
        sa.Column('currency', sa.String(3), primary_key=True),
        sa.Column('sample_count', sa.Integer, nullable=False),
        sa.Column('p25', sa.Integer),
        sa.Column('median', sa.Integer),
        sa.Column('p75', sa.Integer),
        sa.Column('hourly_count', sa.Integer, nullable=False, server_default='0'),
        sa.Column('with_salary_count', sa.Integer, nullable=False, server_default='0'),
        sa.Column('open_count', sa.Integer, nullable=False, server_default='0'),
        sa.Column('reconstructed', sa.Boolean, nullable=False, server_default=sa.false()),
        schema='careerflow',
    )
    op.create_index(
        'ix_salary_daily_country_prof_day',
        'salary_daily',
        ['country', 'profession', 'day'],
        schema='careerflow',
    )

    op.create_table(
        'market_breakdown_daily',
        sa.Column('day', sa.Date, primary_key=True),
        sa.Column('country', sa.String(2), primary_key=True),
        sa.Column('profession', sa.String(100), primary_key=True),
        sa.Column('dimension', sa.String(20), primary_key=True),
        sa.Column('value', sa.String(60), primary_key=True),
        sa.Column('open_vacancies', sa.Integer, nullable=False),
        sa.Column('new_vacancies', sa.Integer, nullable=False),
        sa.Column('reconstructed', sa.Boolean, nullable=False, server_default=sa.false()),
        schema='careerflow',
    )
    op.create_index(
        'ix_market_breakdown_daily_lookup',
        'market_breakdown_daily',
        ['country', 'dimension', 'profession', 'day'],
        schema='careerflow',
    )

    op.create_table(
        'profession_metrics_daily',
        sa.Column('day', sa.Date, primary_key=True),
        sa.Column('country', sa.String(2), primary_key=True),
        sa.Column('profession', sa.String(100), primary_key=True),
        sa.Column('open_vacancies', sa.Integer, nullable=False),
        sa.Column('new_vacancies', sa.Integer, nullable=False),
        sa.Column('closed_vacancies', sa.Integer, nullable=False),
        sa.Column('median_days_open', sa.Float),
        sa.Column('unique_companies', sa.Integer, nullable=False),
        sa.Column('reconstructed', sa.Boolean, nullable=False, server_default=sa.false()),
        schema='careerflow',
    )
    op.create_index(
        'ix_profession_metrics_daily_lookup',
        'profession_metrics_daily',
        ['country', 'profession', 'day'],
        schema='careerflow',
    )

    op.create_table(
        'company_weekly',
        sa.Column('week_start', sa.Date, primary_key=True),
        sa.Column('country', sa.String(2), primary_key=True),
        sa.Column('company', sa.String(200), primary_key=True),
        sa.Column('open_vacancies', sa.Integer, nullable=False),
        sa.Column('with_salary_count', sa.Integer, nullable=False),
        sa.Column('top_professions_json', sa.JSON, nullable=False),
        sa.Column('reconstructed', sa.Boolean, nullable=False, server_default=sa.false()),
        schema='careerflow',
    )
    op.create_index(
        'ix_company_weekly_country_week',
        'company_weekly',
        ['country', 'week_start'],
        schema='careerflow',
    )

    for table in NEW_TABLES:
        op.execute(f'ALTER TABLE careerflow.{table} ENABLE ROW LEVEL SECURITY')
        op.execute(f'REVOKE ALL ON TABLE careerflow.{table} FROM PUBLIC, anon, authenticated')


def downgrade():
    for table in reversed(NEW_TABLES):
        op.drop_table(table, schema='careerflow')
