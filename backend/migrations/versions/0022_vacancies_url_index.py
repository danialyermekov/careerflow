"""Index vacancies.url: adding an application by its link looked through the whole table."""
from alembic import op
import sqlalchemy as sa

revision = '0022_vacancies_url_index'
down_revision = '0021_market_analytics_snapshots'
branch_labels = None
depends_on = None


def upgrade():
    op.create_index('ix_vacancies_url', 'vacancies', ['url'], schema='careerflow',
                    postgresql_ops={'url': 'text_pattern_ops'}, postgresql_where=sa.text('length(url) <= 600'))


def downgrade():
    op.drop_index('ix_vacancies_url', table_name='vacancies', schema='careerflow')
