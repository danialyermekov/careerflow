"""Vacancies collected daily from job sources, in one shape for every source."""
from alembic import op
import sqlalchemy as sa

revision = '0004_vacancies'
down_revision = '0003_ai_trial'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('vacancies',
        sa.Column('source', sa.String(30), primary_key=True),
        sa.Column('source_id', sa.String(200), primary_key=True),
        sa.Column('title', sa.Text, nullable=False),
        sa.Column('company', sa.Text),
        sa.Column('url', sa.Text, nullable=False),
        sa.Column('profession', sa.String(100), nullable=False),
        sa.Column('skills', sa.JSON, nullable=False),
        sa.Column('location_country', sa.String(2)),
        sa.Column('is_remote', sa.Boolean, nullable=False),
        sa.Column('worldwide', sa.Boolean, nullable=False),
        sa.Column('eligible_countries', sa.JSON, nullable=False),
        sa.Column('seniority', sa.String(30)),
        sa.Column('salary_min', sa.Integer),
        sa.Column('salary_max', sa.Integer),
        sa.Column('salary_currency', sa.String(3)),
        sa.Column('salary_period', sa.String(10)),
        sa.Column('published_at', sa.DateTime(timezone=True)),
        sa.Column('first_seen_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
        schema='careerflow')
    op.create_index('ix_vacancies_profession_seen', 'vacancies', ['profession', 'last_seen_at'], schema='careerflow')
    op.execute('ALTER TABLE careerflow.vacancies ENABLE ROW LEVEL SECURITY')
    op.execute('REVOKE ALL ON TABLE careerflow.vacancies FROM PUBLIC, anon, authenticated')


def downgrade():
    raise RuntimeError('Destructive downgrade disabled; vacancies are re-collected by the ingestion job.')
