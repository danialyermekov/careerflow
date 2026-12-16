"""Anonymous usage events for the product funnel."""
from alembic import op
import sqlalchemy as sa

revision = '0008_usage_events'
down_revision = '0007_skill_courses'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('usage_events',
        sa.Column('id', sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column('name', sa.String(40), nullable=False),
        sa.Column('visitor', sa.String(16), nullable=False),
        sa.Column('page', sa.String(40)),
        sa.Column('detail', sa.String(100)),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        schema='careerflow')
    op.create_index('ix_usage_events_created', 'usage_events', ['created_at'], schema='careerflow')
    op.execute('ALTER TABLE careerflow.usage_events ENABLE ROW LEVEL SECURITY')
    op.execute('REVOKE ALL ON TABLE careerflow.usage_events FROM PUBLIC, anon, authenticated')


def downgrade():
    op.drop_table('usage_events', schema='careerflow')
