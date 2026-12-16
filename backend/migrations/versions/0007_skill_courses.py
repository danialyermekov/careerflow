"""Precomputed course recommendations per market skill and language."""
from alembic import op
import sqlalchemy as sa

revision = '0007_skill_courses'
down_revision = '0006_vacancy_daily'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('skill_courses',
        sa.Column('skill', sa.String(200), primary_key=True),
        sa.Column('lang', sa.String(10), primary_key=True),
        sa.Column('courses_json', sa.JSON, nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        schema='careerflow')
    op.execute('ALTER TABLE careerflow.skill_courses ENABLE ROW LEVEL SECURITY')
    op.execute('REVOKE ALL ON TABLE careerflow.skill_courses FROM PUBLIC, anon, authenticated')


def downgrade():
    raise RuntimeError('Destructive downgrade disabled; skill courses are rebuilt by the ingestion job.')
