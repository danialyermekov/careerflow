"""Pre-rendered 1200x630 Open Graph preview PNGs for /juniors and profession pages."""
from alembic import op
import sqlalchemy as sa

revision = '0013_og_images'
down_revision = '0012_vacancy_experience'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('og_images',
        sa.Column('slug', sa.String(100), primary_key=True),
        sa.Column('png', sa.LargeBinary, nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        schema='careerflow')
    op.execute('ALTER TABLE careerflow.og_images ENABLE ROW LEVEL SECURITY')
    op.execute('REVOKE ALL ON TABLE careerflow.og_images FROM PUBLIC, anon, authenticated')


def downgrade():
    op.drop_table('og_images', schema='careerflow')
