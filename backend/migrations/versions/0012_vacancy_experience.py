"""Required work experience as hh.kz states it ('none', '1-3', '3-6', '6+'), for the junior market page."""
from alembic import op
import sqlalchemy as sa

revision = '0012_vacancy_experience'
down_revision = '0011_telegram_links'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('vacancies', sa.Column('experience', sa.String(10)), schema='careerflow')


def downgrade():
    op.drop_column('vacancies', 'experience', schema='careerflow')
