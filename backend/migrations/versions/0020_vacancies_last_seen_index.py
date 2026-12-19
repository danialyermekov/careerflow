"""Index vacancies by last_seen_at DESC so _open_now() and list_market() read MAX(last_seen_at) without a Seq Scan."""
from alembic import op
import sqlalchemy as sa

revision = '0020_vacancies_last_seen_index'
down_revision = '0019_skills_partial'
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        'ix_vacancies_last_seen',
        'vacancies',
        [sa.text('last_seen_at DESC')],
        schema='careerflow',
    )


def downgrade():
    op.drop_index('ix_vacancies_last_seen', table_name='vacancies', schema='careerflow')
