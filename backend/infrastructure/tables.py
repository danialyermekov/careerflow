"""Every table of the site. Apply schema changes with Alembic."""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

metadata = sa.MetaData(schema='careerflow')
uuid_type = sa.Uuid(as_uuid=False)
users = sa.Table('users', metadata,
    sa.Column('id', uuid_type, primary_key=True),
    sa.Column('display_name', sa.String(200), nullable=False),
    sa.Column('deletion_pending', sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False))
sessions = sa.Table('recommendation_sessions', metadata,
    sa.Column('id', uuid_type, primary_key=True),
    sa.Column('user_id', uuid_type, sa.ForeignKey(users.c.id, ondelete='CASCADE'), nullable=False),
    sa.Column('top_profession', sa.String(100), nullable=False),
    sa.Column('alternative_profession', sa.String(100)),
    sa.Column('profile_json', sa.JSON, nullable=False),
    sa.Column('result_json', sa.JSON, nullable=False),
    sa.Column('context', sa.Text, nullable=False),  # empty since December 2026: `result_json` has it
    sa.Column('progress_json', sa.JSON, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False))
sa.Index('ix_sessions_user_updated', sessions.c.user_id, sessions.c.updated_at)


def _session_table(name, *columns, unique):
    return sa.Table(name, metadata,
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('session_id', uuid_type, sa.ForeignKey(sessions.c.id, ondelete='CASCADE'), nullable=False),
        *columns, sa.UniqueConstraint('session_id', *unique))


# The four tables below are no longer written: all of it is in
# `result_json` and `progress_json`, and one result took about 200 rows. They stay
# declared because the first migration creates every table declared here, and old results keep their rows.
scores = _session_table('specialization_scores', sa.Column('profession', sa.String(100), nullable=False),
    *[sa.Column(name, sa.Float) for name in ('final_score', 'skill_score', 'classification_score', 'trend_score', 'market_share', 'predicted_vacancies')], unique=['profession'])
gaps = _session_table('skill_gaps', sa.Column('profession', sa.String(100), nullable=False),
    sa.Column('category', sa.String(100), nullable=False), sa.Column('skill', sa.String(200), nullable=False),
    sa.Column('is_missing', sa.Boolean, nullable=False), unique=['profession', 'category', 'skill'])
roadmap = _session_table('roadmap_items', sa.Column('profession', sa.String(100), nullable=False),
    sa.Column('category', sa.String(100), nullable=False), sa.Column('skill', sa.String(200), nullable=False),
    sa.Column('category_position', sa.Integer, nullable=False), sa.Column('position', sa.Integer, nullable=False),
    sa.Column('is_done', sa.Boolean, nullable=False), sa.Column('courses_json', sa.JSON, nullable=False), unique=['profession', 'category', 'skill'])
course_progress = _session_table('course_progress', sa.Column('category', sa.String(100), nullable=False),
    sa.Column('skill', sa.String(200), nullable=False), sa.Column('course_title', sa.Text, nullable=False),
    sa.Column('platform', sa.Text, nullable=False), sa.Column('course_url', sa.Text),
    sa.Column('is_started', sa.Boolean, nullable=False), sa.Column('is_completed', sa.Boolean, nullable=False), unique=['category', 'skill', 'course_title', 'platform'])
preferences = sa.Table('course_filter_preferences', metadata,
    sa.Column('session_id', uuid_type, sa.ForeignKey(sessions.c.id, ondelete='CASCADE'), primary_key=True),
    sa.Column('filters_json', sa.JSON, nullable=False))
feedback = sa.Table('feedback', metadata,
    sa.Column('id', uuid_type, primary_key=True),
    sa.Column('user_id', uuid_type, sa.ForeignKey(users.c.id, ondelete='CASCADE')),
    sa.Column('session_id', uuid_type, sa.ForeignKey(sessions.c.id, ondelete='SET NULL')),
    sa.Column('rating', sa.Integer), sa.Column('category', sa.String(20), nullable=False),
    sa.Column('message', sa.String(4000), nullable=False), sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('rating IS NULL OR rating BETWEEN 1 AND 5'),
    sa.CheckConstraint("category IN ('suggestion', 'bug', 'general')"))
feedback.append_column(sa.Column('type', sa.String(20)))
feedback.append_column(sa.Column('title', sa.String(120)))
feedback.append_column(sa.Column('reproduction_steps', sa.String(2000), nullable=False, server_default=''))
feedback.append_column(sa.Column('public_consent', sa.Boolean, nullable=False, server_default=sa.false()))
feedback.append_column(sa.Column('moderation_status', sa.String(20), nullable=False, server_default='pending'))
feedback.append_column(sa.Column('development_status', sa.String(20)))
feedback.append_column(sa.Column('origin', sa.String(20), nullable=False, server_default='unverified'))
feedback.append_column(sa.Column('moderation_note', sa.String(2000), nullable=False, server_default=''))
feedback.append_column(sa.Column('roadmap_key', sa.String(80)))
feedback.append_column(sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False))
feedback.append_constraint(sa.CheckConstraint("type IS NULL OR type IN ('review', 'feature', 'bug')", name='ck_feedback_type'))
feedback.append_constraint(sa.CheckConstraint("moderation_status IN ('pending', 'approved', 'rejected')", name='ck_feedback_moderation'))
feedback.append_constraint(sa.CheckConstraint("origin IN ('unverified', 'community', 'developer', 'test')", name='ck_feedback_origin'))
feedback.append_constraint(sa.CheckConstraint("development_status IS NULL OR (type = 'feature' AND development_status IN ('suggested', 'planned', 'in_progress', 'released'))", name='ck_feedback_development'))
feedback.append_constraint(sa.CheckConstraint("type != 'review' OR rating IS NOT NULL", name='ck_review_rating'))
feedback.append_constraint(sa.CheckConstraint("type NOT IN ('feature', 'bug') OR title IS NOT NULL", name='ck_feedback_title'))
sa.Index('ix_feedback_created', feedback.c.created_at)
sa.Index('ix_feedback_user', feedback.c.user_id)  # these two: deleting a user or a result looks for its feedback
sa.Index('ix_feedback_session', feedback.c.session_id)
sa.Index('ix_feedback_public', feedback.c.type, feedback.c.moderation_status, feedback.c.created_at)
feedback_votes = sa.Table('feedback_votes', metadata,
    sa.Column('id', uuid_type, primary_key=True),
    sa.Column('feedback_id', uuid_type, sa.ForeignKey(feedback.c.id, ondelete='CASCADE'), nullable=False),
    sa.Column('user_id', uuid_type, sa.ForeignKey(users.c.id, ondelete='CASCADE'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.UniqueConstraint('feedback_id', 'user_id', name='uq_feedback_vote_user'))
sa.Index('ix_feedback_votes_user', feedback_votes.c.user_id)

# Items of the public roadmap (frontend/src/data/productUpdates.js) that feedback can be linked to.
ROADMAP_KEYS = {'sql-practice', 'market-filters', 'python-practice', 'return-visit', 'live-market', 'career-ranking',
                'vacancy-matches', 'learning-roadmaps', 'ai-assistant', 'private-accounts', 'guided-demo',
                'community-feedback', 'more-sources', 'kazakh-materials', 'recommendation-quality',
                'profession-pages', 'telegram-digest', 'application-tracker'}

ai_trial_usage = sa.Table('ai_trial_usage', metadata,
    sa.Column('identity', sa.String(64), primary_key=True),
    sa.Column('user_id', uuid_type, sa.ForeignKey(users.c.id, ondelete='CASCADE'), unique=True),
    sa.Column('used', sa.Integer, nullable=False, server_default='0'),
    sa.Column('reservation', sa.String(36)),
    sa.Column('lease_until', sa.DateTime(timezone=True)),
    sa.CheckConstraint('used >= 0', name='ck_ai_trial_used'))
ai_trial_budget = sa.Table('ai_trial_budget', metadata,
    sa.Column('id', sa.String(20), primary_key=True),
    sa.Column('day', sa.Date, nullable=False),
    sa.Column('attempts', sa.Integer, nullable=False))
ai_trial_ip = sa.Table('ai_trial_ip', metadata,
    sa.Column('identity', sa.String(64), primary_key=True),
    sa.Column('window', sa.DateTime(timezone=True), nullable=False),
    sa.Column('attempts', sa.Integer, nullable=False))

# Vacancies from every source in one shape; written by the ingestion job (ingestion/), read for demand.
vacancies = sa.Table('vacancies', metadata,
    sa.Column('source', sa.String(30), primary_key=True),
    sa.Column('source_id', sa.String(200), primary_key=True),
    sa.Column('title', sa.Text, nullable=False),
    sa.Column('company', sa.Text),
    sa.Column('url', sa.Text, nullable=False),
    sa.Column('profession', sa.String(100), nullable=False),
    sa.Column('skills', sa.JSON, nullable=False),  # required by the posting
    sa.Column('nice_skills', sa.JSON, nullable=False, server_default='[]'),  # listed only as nice to have
    sa.Column('location_country', sa.String(2)),
    sa.Column('location_city', sa.String(60)),
    sa.Column('work_format', sa.String(16)),
    sa.Column('is_remote', sa.Boolean, nullable=False),
    sa.Column('worldwide', sa.Boolean, nullable=False),
    sa.Column('eligible_countries', sa.JSON, nullable=False),
    sa.Column('seniority', sa.String(30)),
    sa.Column('experience', sa.String(10)),  # 'none', '1-3', '3-6', '6+' where the source states it (hh)
    sa.Column('salary_min', sa.Integer),
    sa.Column('salary_max', sa.Integer),
    sa.Column('salary_currency', sa.String(3)),
    sa.Column('salary_period', sa.String(10)),
    sa.Column('salary_gross', sa.Boolean),
    # hh postings counted from the search list before their full text was read: skills come from the snippet until a
    # later run reads them (ingestion.sources.hh.fetch). Every other field is complete.
    sa.Column('skills_partial', sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column('description', sa.Text),  # Himalayas only since December 2026 (its pages answer 403); the tracker reads other texts from the link
    sa.Column('published_at', sa.DateTime(timezone=True)),
    sa.Column('first_seen_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False))
# Of two copies of a job published at the same moment the first one read is kept (domain.postings.distinct_postings), so every
# query whose rows are merged reads them in this order: otherwise two numbers on one page can differ by such a job.
POSTING_ORDER = (vacancies.c.source, vacancies.c.source_id)
sa.Index('ix_vacancies_profession_seen', vacancies.c.profession, vacancies.c.last_seen_at)
sa.Index('ix_vacancies_last_seen', vacancies.c.last_seen_at.desc())

# For find_vacancy, by the whole link or its beginning. Longer links do not fit an index entry (2704 bytes).
INDEXED_URL = 600
sa.Index('ix_vacancies_url', vacancies.c.url, postgresql_ops={'url': 'text_pattern_ops'},
         postgresql_where=sa.func.length(vacancies.c.url) <= INDEXED_URL)

# Market history: vacancies open on each day and first seen that day, per profession, with the same counts per required
# skill inside the row. A row per skill took six times the space. Written by the ingestion job after every run; survives
# the 90-day purge of the vacancies table. Until December 2026 the history was in `vacancy_daily`, which 0024 copied here.
counts_type = sa.JSON().with_variant(JSONB(), 'postgresql')
vacancy_days = sa.Table('vacancy_days', metadata,
    sa.Column('country', sa.String(2), primary_key=True),
    sa.Column('day', sa.Date, primary_key=True),
    sa.Column('profession', sa.String(100), primary_key=True),
    sa.Column('open_vacancies', sa.Integer, nullable=False),
    sa.Column('new_vacancies', sa.Integer, nullable=False),
    # True for days filled in from vacancies still stored when history began, not counted on the day itself
    sa.Column('reconstructed', sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column('skills', counts_type, nullable=False, server_default='{}'),  # {skill: open vacancies}
    sa.Column('new_skills', counts_type, nullable=False, server_default='{}'))  # {skill: new vacancies}, without zeros
# The daily totals of every day are read once a minute (market_data_version): from the index, without the skills.
sa.Index('ix_vacancy_days_totals', vacancy_days.c.country, vacancy_days.c.day,
         postgresql_include=['profession', 'open_vacancies', 'new_vacancies', 'reconstructed'])

# Daily salary distributions and salary transparency per country, profession ('' = all), level ('' = all),
# and currency ('' = segment totals row with open_count/with_salary_count/hourly_count).
salary_daily = sa.Table('salary_daily', metadata,
    sa.Column('day', sa.Date, primary_key=True),
    sa.Column('country', sa.String(2), primary_key=True),
    sa.Column('profession', sa.String(100), primary_key=True),
    sa.Column('level', sa.String(20), primary_key=True),
    sa.Column('currency', sa.String(3), primary_key=True),
    sa.Column('sample_count', sa.Integer, nullable=False),
    sa.Column('p25', sa.Integer),
    sa.Column('median', sa.Integer),
    sa.Column('p75', sa.Integer),
    sa.Column('hourly_count', sa.Integer, nullable=False, server_default='0'),
    sa.Column('with_salary_count', sa.Integer, nullable=False, server_default='0'),
    sa.Column('open_count', sa.Integer, nullable=False, server_default='0'),
    sa.Column('reconstructed', sa.Boolean, nullable=False, server_default=sa.false()))
sa.Index('ix_salary_daily_country_prof_day', salary_daily.c.country, salary_daily.c.profession, salary_daily.c.day)

# Daily segment breakdown across level, experience, work_format, eligibility, city (top-15 + other), and source.
market_breakdown_daily = sa.Table('market_breakdown_daily', metadata,
    sa.Column('day', sa.Date, primary_key=True),
    sa.Column('country', sa.String(2), primary_key=True),
    sa.Column('profession', sa.String(100), primary_key=True),
    sa.Column('dimension', sa.String(20), primary_key=True),
    sa.Column('value', sa.String(60), primary_key=True),
    sa.Column('open_vacancies', sa.Integer, nullable=False),
    sa.Column('new_vacancies', sa.Integer, nullable=False),
    sa.Column('reconstructed', sa.Boolean, nullable=False, server_default=sa.false()))
sa.Index('ix_market_breakdown_daily_lookup',
         market_breakdown_daily.c.country, market_breakdown_daily.c.dimension,
         market_breakdown_daily.c.profession, market_breakdown_daily.c.day)

# Daily velocity & employer breadth per country and profession ('' = all-market).
profession_metrics_daily = sa.Table('profession_metrics_daily', metadata,
    sa.Column('day', sa.Date, primary_key=True),
    sa.Column('country', sa.String(2), primary_key=True),
    sa.Column('profession', sa.String(100), primary_key=True),
    sa.Column('open_vacancies', sa.Integer, nullable=False),
    sa.Column('new_vacancies', sa.Integer, nullable=False),
    sa.Column('closed_vacancies', sa.Integer, nullable=False),
    sa.Column('median_days_open', sa.Float),
    sa.Column('unique_companies', sa.Integer, nullable=False),
    sa.Column('reconstructed', sa.Boolean, nullable=False, server_default=sa.false()))
sa.Index('ix_profession_metrics_daily_lookup',
         profession_metrics_daily.c.country, profession_metrics_daily.c.profession, profession_metrics_daily.c.day)

# Weekly top-50 hiring companies per country (week_start = Monday of the ISO week).
company_weekly = sa.Table('company_weekly', metadata,
    sa.Column('week_start', sa.Date, primary_key=True),
    sa.Column('country', sa.String(2), primary_key=True),
    sa.Column('company', sa.String(200), primary_key=True),
    sa.Column('open_vacancies', sa.Integer, nullable=False),
    sa.Column('with_salary_count', sa.Integer, nullable=False),
    sa.Column('top_professions_json', sa.JSON, nullable=False),
    sa.Column('reconstructed', sa.Boolean, nullable=False, server_default=sa.false()))
sa.Index('ix_company_weekly_country_week', company_weekly.c.country, company_weekly.c.week_start)

# `country` values of the rows that count the postings of both markets once, by place: one row a day for each, with no
# profession or skill. A remote posting is open to both markets, so the markets' own rows cannot be added up.
PLACE_CODES = {'kazakhstan': '@K', 'russia': '@R', 'remote': '@-'}

# Precomputed top courses per skill and locale; populated by ingestion and filled on demand when a skill is missing.
skill_courses = sa.Table('skill_courses', metadata,
    sa.Column('skill', sa.String(200), primary_key=True),
    sa.Column('lang', sa.String(10), primary_key=True),
    sa.Column('courses_json', sa.JSON, nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False))

# Anonymous product usage: which steps visitors reach. No IP, no user agent, no free text from the visitor;
# `visitor` is a truncated hash of the guest token or account id. Rows older than USAGE_RETENTION are purged.
usage_events = sa.Table('usage_events', metadata,
    sa.Column('id', uuid_type, primary_key=True),
    sa.Column('name', sa.String(40), nullable=False),
    sa.Column('visitor', sa.String(16), nullable=False),
    sa.Column('page', sa.String(40)),
    sa.Column('detail', sa.String(100)),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
sa.Index('ix_usage_events_created', usage_events.c.created_at)

telegram_subscriptions = sa.Table('telegram_subscriptions', metadata,
    sa.Column('chat_id', sa.BigInteger, primary_key=True),
    sa.Column('profession', sa.String(100), nullable=False),
    sa.Column('lang', sa.String(2), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_sent_at', sa.DateTime(timezone=True)))

# Vacancies a signed-in user applied to (application tracker). Title, company, link and skills are copied when the
# application is added, because postings leave the vacancies table once closed.
job_applications = sa.Table('job_applications', metadata,
    sa.Column('id', uuid_type, primary_key=True),
    sa.Column('user_id', uuid_type, sa.ForeignKey(users.c.id, ondelete='CASCADE'), nullable=False),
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
    sa.Column('description', sa.Text),  # the posting's text, when it was added by its link
    sa.Column('published_at', sa.DateTime(timezone=True)),  # when the posting went up, where the site says
    sa.Column('applied_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('reminded_at', sa.DateTime(timezone=True)),  # the last Telegram reminder about it
    sa.UniqueConstraint('user_id', 'source', 'source_id', name='uq_job_application_posting'))
sa.Index('ix_job_applications_user', job_applications.c.user_id, job_applications.c.updated_at)
job_application_events = sa.Table('job_application_events', metadata,
    sa.Column('id', uuid_type, primary_key=True),
    sa.Column('application_id', uuid_type, sa.ForeignKey(job_applications.c.id, ondelete='CASCADE'), nullable=False),
    sa.Column('status', sa.String(20), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
sa.Index('ix_job_application_events_application', job_application_events.c.application_id)

# A Telegram chat linked to an account, for reminders about applications; one chat per user and per chat.
telegram_links = sa.Table('telegram_links', metadata,
    sa.Column('user_id', uuid_type, sa.ForeignKey(users.c.id, ondelete='CASCADE'), primary_key=True),
    sa.Column('chat_id', sa.BigInteger, nullable=False),
    sa.Column('lang', sa.String(2), nullable=False),
    sa.Column('linked_at', sa.DateTime(timezone=True), nullable=False),
    sa.UniqueConstraint('chat_id', name='uq_telegram_link_chat'))

# One-time codes that link a chat: only their SHA-256 is stored.
telegram_link_codes = sa.Table('telegram_link_codes', metadata,
    sa.Column('code_hash', sa.String(64), primary_key=True),
    sa.Column('user_id', uuid_type, sa.ForeignKey(users.c.id, ondelete='CASCADE'), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False))
sa.Index('ix_telegram_link_codes_user', telegram_link_codes.c.user_id)

# Pre-rendered 1200x630 Open Graph preview PNGs for /juniors and /professions/<slug>.
og_images = sa.Table('og_images', metadata,
    sa.Column('slug', sa.String(100), primary_key=True),
    sa.Column('png', sa.LargeBinary, nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False))

# Saved market vacancy searches with per-user name uniqueness and optional daily Telegram count alerts.
saved_searches = sa.Table('saved_searches', metadata,
    sa.Column('id', uuid_type, primary_key=True),
    sa.Column('user_id', uuid_type, sa.ForeignKey(users.c.id, ondelete='CASCADE'), nullable=False),
    sa.Column('name', sa.String(80), nullable=False),
    sa.Column('filters', sa.JSON, nullable=False),
    sa.Column('notify_telegram', sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_notified_at', sa.DateTime(timezone=True)),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.UniqueConstraint('user_id', 'name', name='uq_saved_search_user_name'))
sa.Index('ix_saved_searches_user', saved_searches.c.user_id, saved_searches.c.created_at)
