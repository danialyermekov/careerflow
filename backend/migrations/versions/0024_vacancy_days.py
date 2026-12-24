"""The daily history takes a row per profession instead of a row per skill: a sixth of the space.

vacancy_daily keeps its rows, unread, so the release before this one still works on this schema. Once this release has
collected for a while, a later migration drops it."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '0024_vacancy_days'
down_revision = '0023_daily_totals_index'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'vacancy_days',
        sa.Column('country', sa.String(2), primary_key=True),
        sa.Column('day', sa.Date, primary_key=True),
        sa.Column('profession', sa.String(100), primary_key=True),
        sa.Column('open_vacancies', sa.Integer, nullable=False),
        sa.Column('new_vacancies', sa.Integer, nullable=False),
        sa.Column('reconstructed', sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column('skills', JSONB, nullable=False, server_default='{}'),
        sa.Column('new_skills', JSONB, nullable=False, server_default='{}'),
        schema='careerflow',
    )
    op.execute('ALTER TABLE careerflow.vacancy_days ENABLE ROW LEVEL SECURITY')
    op.execute('REVOKE ALL ON TABLE careerflow.vacancy_days FROM PUBLIC, anon, authenticated')
    op.execute("""
        INSERT INTO careerflow.vacancy_days
            (country, day, profession, open_vacancies, new_vacancies, reconstructed, skills, new_skills)
        SELECT country, day, profession,
               coalesce(max(open_vacancies) FILTER (WHERE skill = ''), 0),
               coalesce(max(new_vacancies) FILTER (WHERE skill = ''), 0),
               bool_or(reconstructed),
               coalesce(jsonb_object_agg(skill, open_vacancies) FILTER (WHERE skill <> ''), '{}'),
               coalesce(jsonb_object_agg(skill, new_vacancies) FILTER (WHERE skill <> '' AND new_vacancies > 0), '{}')
        FROM careerflow.vacancy_daily GROUP BY country, day, profession""")
    op.create_index('ix_vacancy_days_totals', 'vacancy_days', ['country', 'day'], schema='careerflow',
                    postgresql_include=['profession', 'open_vacancies', 'new_vacancies', 'reconstructed'])


def downgrade():
    # The days collected since the upgrade go back to the old table.
    op.execute("""
        INSERT INTO careerflow.vacancy_daily
            (day, country, profession, skill, open_vacancies, new_vacancies, reconstructed)
        SELECT day, country, profession, '', open_vacancies, new_vacancies, reconstructed FROM careerflow.vacancy_days
        UNION ALL
        SELECT d.day, d.country, d.profession, s.key, s.value::int, coalesce((d.new_skills ->> s.key)::int, 0), d.reconstructed
        FROM careerflow.vacancy_days d CROSS JOIN LATERAL jsonb_each_text(d.skills) s
        ON CONFLICT DO NOTHING""")
    op.drop_table('vacancy_days', schema='careerflow')
