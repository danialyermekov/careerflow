"""Add normalized city and work format columns to careerflow.vacancies."""
from alembic import op
import sqlalchemy as sa

revision = '0017_vacancy_city_and_format'
down_revision = '0016_cli_auth'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('vacancies', sa.Column('location_city', sa.String(60)), schema='careerflow')
    op.add_column('vacancies', sa.Column('work_format', sa.String(16)), schema='careerflow')


def downgrade():
    op.drop_column('vacancies', 'work_format', schema='careerflow')
    op.drop_column('vacancies', 'location_city', schema='careerflow')
