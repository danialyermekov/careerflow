"""The posting's description and publication date on a tracked application, filled when it is added by its link."""
from alembic import op
import sqlalchemy as sa

revision = '0014_application_details'
down_revision = '0013_og_images'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('job_applications', sa.Column('description', sa.Text), schema='careerflow')
    op.add_column('job_applications', sa.Column('published_at', sa.DateTime(timezone=True)), schema='careerflow')


def downgrade():
    op.drop_column('job_applications', 'published_at', schema='careerflow')
    op.drop_column('job_applications', 'description', schema='careerflow')
