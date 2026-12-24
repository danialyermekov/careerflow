"""Indexes for the daily totals and for the columns that point to a user or a result.

The site checks once a minute whether the daily counts changed. Only 1 row in 25 of vacancy_daily is a total, but
without this index the check read the whole table, which grows every day."""
from alembic import op
import sqlalchemy as sa

revision = '0023_daily_totals_index'
down_revision = '0022_vacancies_url_index'
branch_labels = None
depends_on = None

OWNERS = (
    ('ix_feedback_user', 'feedback', 'user_id'),
    ('ix_feedback_session', 'feedback', 'session_id'),
    ('ix_telegram_link_codes_user', 'telegram_link_codes', 'user_id'),
    ('ix_cli_device_codes_user', 'cli_device_codes', 'user_id'),
)


def upgrade():
    op.create_index('ix_vacancy_daily_totals', 'vacancy_daily', ['country', 'day'], schema='careerflow',
                    postgresql_include=['profession', 'open_vacancies', 'new_vacancies', 'reconstructed'],
                    postgresql_where=sa.text("skill = ''"))
    for name, table, column in OWNERS:
        op.create_index(name, table, [column], schema='careerflow')


def downgrade():
    for name, table, _ in reversed(OWNERS):
        op.drop_index(name, table_name=table, schema='careerflow')
    op.drop_index('ix_vacancy_daily_totals', table_name='vacancy_daily', schema='careerflow')
