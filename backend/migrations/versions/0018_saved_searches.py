"""Saved market vacancy searches for signed-in users with optional daily Telegram alerts."""
from alembic import op
import sqlalchemy as sa

revision = '0018_saved_searches'
down_revision = '0017_vacancy_city_and_format'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'saved_searches',
        sa.Column('id', sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column('user_id', sa.Uuid(as_uuid=False), sa.ForeignKey('careerflow.users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(80), nullable=False),
        sa.Column('filters', sa.JSON, nullable=False),
        sa.Column('notify_telegram', sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_notified_at', sa.DateTime(timezone=True)),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('user_id', 'name', name='uq_saved_search_user_name'),
        schema='careerflow',
    )
    op.create_index('ix_saved_searches_user', 'saved_searches', ['user_id', 'created_at'], schema='careerflow')
    op.execute('ALTER TABLE careerflow.saved_searches ENABLE ROW LEVEL SECURITY')
    op.execute('REVOKE ALL ON TABLE careerflow.saved_searches FROM PUBLIC, anon, authenticated')


def downgrade():
    op.drop_table('saved_searches', schema='careerflow')
