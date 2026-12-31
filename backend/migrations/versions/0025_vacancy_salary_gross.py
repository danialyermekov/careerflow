"""Store whether a vacancy's stated salary is before tax (gross) or take-home (net).

Strictly additive nullable column; existing rows are not rewritten and remain NULL until re-ingested.
"""
from alembic import op
import sqlalchemy as sa

revision = '0025_vacancy_salary_gross'
down_revision = '0024_vacancy_days'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('vacancies', sa.Column('salary_gross', sa.Boolean), schema='careerflow')


def downgrade():
    op.drop_column('vacancies', 'salary_gross', schema='careerflow')
