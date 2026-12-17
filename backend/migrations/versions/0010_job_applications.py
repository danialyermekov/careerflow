"""Vacancies a signed-in user applied to, and every change of their status."""
from alembic import op
import sqlalchemy as sa

revision = '0010_job_applications'
down_revision = '0009_telegram_subscriptions'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('job_applications',
        sa.Column('id', sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column('user_id', sa.Uuid(as_uuid=False), sa.ForeignKey('careerflow.users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('source', sa.String(30)),
        sa.Column('source_id', sa.String(200)),
        sa.Column('title', sa.String(300), nullable=False),
        sa.Column('company', sa.String(200)),
        sa.Column('url', sa.String(2000)),
        sa.Column('profession', sa.String(100)),
        sa.Column('skills', sa.JSON, nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('reason', sa.String(20)),
        sa.Column('note', sa.String(2000)),
        sa.Column('applied_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('user_id', 'source', 'source_id', name='uq_job_application_posting'),
        schema='careerflow')
    op.create_index('ix_job_applications_user', 'job_applications', ['user_id', 'updated_at'], schema='careerflow')
    op.create_table('job_application_events',
        sa.Column('id', sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column('application_id', sa.Uuid(as_uuid=False),
                  sa.ForeignKey('careerflow.job_applications.id', ondelete='CASCADE'), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        schema='careerflow')
    op.create_index('ix_job_application_events_application', 'job_application_events', ['application_id'], schema='careerflow')
    for table in ('job_applications', 'job_application_events'):
        op.execute(f'ALTER TABLE careerflow.{table} ENABLE ROW LEVEL SECURITY')
        op.execute(f'REVOKE ALL ON TABLE careerflow.{table} FROM PUBLIC, anon, authenticated')


def downgrade():
    op.drop_table('job_application_events', schema='careerflow')
    op.drop_table('job_applications', schema='careerflow')
