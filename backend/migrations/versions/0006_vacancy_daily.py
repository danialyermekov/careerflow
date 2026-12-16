"""Daily vacancy counts per profession and skill, kept after the vacancies themselves are purged."""
from alembic import op
import sqlalchemy as sa

revision = '0006_vacancy_daily'
down_revision = '0005_vacancy_nice_skills'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('vacancy_daily',
        sa.Column('day', sa.Date, primary_key=True),
        sa.Column('country', sa.String(2), primary_key=True),
        sa.Column('profession', sa.String(100), primary_key=True),
        sa.Column('skill', sa.String(100), primary_key=True),  # '' for the profession as a whole
        sa.Column('open_vacancies', sa.Integer, nullable=False),
        sa.Column('new_vacancies', sa.Integer, nullable=False),
        sa.Column('reconstructed', sa.Boolean, nullable=False, server_default=sa.false()),
        schema='careerflow')
    op.execute('ALTER TABLE careerflow.vacancy_daily ENABLE ROW LEVEL SECURITY')
    op.execute('REVOKE ALL ON TABLE careerflow.vacancy_daily FROM PUBLIC, anon, authenticated')


def downgrade():
    raise RuntimeError('Destructive downgrade disabled; daily history cannot be re-collected.')
