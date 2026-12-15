"""Keep the skills a vacancy lists only as nice to have apart from the required ones."""
from alembic import op
import sqlalchemy as sa

revision = '0005_vacancy_nice_skills'
down_revision = '0004_vacancies'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('vacancies', sa.Column('nice_skills', sa.JSON, nullable=False, server_default='[]'), schema='careerflow')


def downgrade():
    op.drop_column('vacancies', 'nice_skills', schema='careerflow')
