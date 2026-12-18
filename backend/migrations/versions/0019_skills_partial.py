"""Mark hh postings whose skills were read from the search snippet only, until a later run reads them in full."""
from alembic import op
import sqlalchemy as sa

revision = '0019_skills_partial'
down_revision = '0018_saved_searches'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('vacancies', sa.Column('skills_partial', sa.Boolean, nullable=False, server_default=sa.false()),
                  schema='careerflow')


def downgrade():
    op.drop_column('vacancies', 'skills_partial', schema='careerflow')
