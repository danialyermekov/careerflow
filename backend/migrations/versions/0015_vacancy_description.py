"""Store cleaned vacancy description text so application tracking from results keeps it."""
from alembic import op
import sqlalchemy as sa

revision = '0015_vacancy_description'
down_revision = '0014_application_details'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('vacancies', sa.Column('description', sa.Text), schema='careerflow')


def downgrade():
    op.drop_column('vacancies', 'description', schema='careerflow')
