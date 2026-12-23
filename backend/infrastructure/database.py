"""Private SQLAlchemy Core persistence. Apply schema changes with Alembic."""
from collections.abc import Mapping
from contextlib import contextmanager
from datetime import date, datetime, timezone
from functools import lru_cache
import sys
from typing import Any
from uuid import UUID, uuid4
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from core.config import DATABASE_URL
from domain.postings import STALE_AFTER, day_start, distinct_postings, market_day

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

MAX_RECOMMENDATIONS = 50  # kept per user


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
    # hh postings counted from the search list before their full text was read: skills come from the snippet until a
    # later run reads them (ingestion.sources.hh.fetch). Every other field is complete.
    sa.Column('skills_partial', sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column('description', sa.Text),  # Himalayas only since December 2026 (its pages answer 403); the tracker reads other texts from the link
    sa.Column('published_at', sa.DateTime(timezone=True)),
    sa.Column('first_seen_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False))
sa.Index('ix_vacancies_profession_seen', vacancies.c.profession, vacancies.c.last_seen_at)
sa.Index('ix_vacancies_last_seen', vacancies.c.last_seen_at.desc())
# For find_vacancy, by the whole link or its beginning. Longer links do not fit an index entry (2704 bytes).
INDEXED_URL = 600
sa.Index('ix_vacancies_url', vacancies.c.url, postgresql_ops={'url': 'text_pattern_ops'},
         postgresql_where=sa.func.length(vacancies.c.url) <= INDEXED_URL)

# Market history: vacancies open on each day and first seen that day, per profession and required skill.
# Written by the ingestion job after every run; survives the 90-day purge of the vacancies table.
vacancy_daily = sa.Table('vacancy_daily', metadata,
    sa.Column('day', sa.Date, primary_key=True),
    sa.Column('country', sa.String(2), primary_key=True),
    sa.Column('profession', sa.String(100), primary_key=True),
    sa.Column('skill', sa.String(100), primary_key=True),  # '' for the profession as a whole
    sa.Column('open_vacancies', sa.Integer, nullable=False),
    sa.Column('new_vacancies', sa.Integer, nullable=False),
    # True for days filled in from vacancies still stored when history began, not counted on the day itself
    sa.Column('reconstructed', sa.Boolean, nullable=False, server_default=sa.false()))
# The rows of whole professions and places are 1 in 25 of the table, and the only ones read across all its days. Queries
# must spell the condition out as NO_SKILL: PostgreSQL does not match this index to a value sent apart from the query.
NO_SKILL = vacancy_daily.c.skill == sa.literal_column("''")
sa.Index('ix_vacancy_daily_totals', vacancy_daily.c.country, vacancy_daily.c.day,
         postgresql_include=['profession', 'open_vacancies', 'new_vacancies', 'reconstructed'], postgresql_where=NO_SKILL)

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

MAX_SAVED_SEARCHES = 10

def now():
    return datetime.now(timezone.utc)

def insert_usage_events(rows: list[dict]) -> None:
    with get_engine().begin() as conn:
        conn.execute(sa.insert(usage_events), [{'id': str(uuid4()), **row} for row in rows])

def list_usage_events(since: datetime) -> list[dict]:
    query = sa.select(usage_events.c.name, usage_events.c.visitor, usage_events.c.page, usage_events.c.detail,
                      usage_events.c.created_at).where(usage_events.c.created_at >= since)
    with get_engine().connect() as conn:
        return [dict(row._mapping) for row in conn.execute(query)]

def purge_usage_events(before: datetime, connection: sa.Connection) -> int:
    return connection.execute(sa.delete(usage_events).where(usage_events.c.created_at < before)).rowcount or 0

# Supabase's session pooler gives each connection its own server one, 15 by default. A release runs two servers for a
# minute and the collector takes one more: 7 + 7 + 1. More does not help: with 5 connections the server's own
# work, not the database, is the limit.
POOL_SIZE, POOL_OVERFLOW = 5, 2
POOL_TIMEOUT = 5  # seconds a request waits for a connection before it answers 503
# For the site only. Its slowest query takes under a second; a stuck one must not keep a connection, or a lock on a
# user's row, until the server restarts. The collector and the migrations have no such limits.
WEB_LIMITS = {'statement_timeout': '15s', 'lock_timeout': '5s', 'idle_in_transaction_session_timeout': '30s'}
_web_limits = False


def use_web_limits() -> None:
    """Called when the site starts, before its first connection."""
    global _web_limits
    _web_limits = True


@lru_cache(maxsize=1)
def get_engine():
    if not DATABASE_URL:
        raise RuntimeError('DATABASE_URL is required. Apply Alembic migrations before startup.')
    url = sa.make_url(DATABASE_URL)
    if url.get_backend_name() not in {'postgresql', 'postgres'}:
        raise RuntimeError('CareerFlow requires PostgreSQL.')
    query = dict(url.query)
    if query.get('sslmode', 'require') not in {'require', 'verify-ca', 'verify-full'}:
        raise RuntimeError('PostgreSQL SSL is required.')
    query.setdefault('sslmode', 'require')
    engine = sa.create_engine(url.set(drivername='postgresql+psycopg', query=query), pool_size=POOL_SIZE,
        max_overflow=POOL_OVERFLOW, pool_timeout=POOL_TIMEOUT, pool_pre_ping=True, pool_recycle=300, hide_parameters=True,
        connect_args={'connect_timeout': 10, 'keepalives_idle': 30, 'keepalives_interval': 10, 'keepalives_count': 3})
    if _web_limits:
        @sa.event.listens_for(engine, 'connect')
        def limit_connection(connection, _record):
            with connection.cursor() as cursor:
                for setting, value in WEB_LIMITS.items():
                    cursor.execute(f"SET {setting} = '{value}'")
            connection.commit()
    return engine

def _open_to(country: str):
    return sa.or_(vacancies.c.worldwide, vacancies.c.location_country == country,
                  sa.cast(vacancies.c.eligible_countries, sa.Text).contains(f'"{country}"'))

def _fresh(at: datetime):
    """Postings that still count on the day of `at`: published at most STALE_AFTER days before it (domain.postings)."""
    day = day_start(market_day(at))
    return sa.func.coalesce(vacancies.c.published_at, vacancies.c.first_seen_at) >= day - STALE_AFTER

def _open_now(conn: sa.Connection, country: str, since: datetime) -> list:
    """Conditions for the postings open now: listed on the latest collected day (and not before `since`) and not
    stale on that day. The market snapshot, the history's last day, vacancy matches, profession pages and the
    junior page all count this same set, so they show one number."""
    latest = conn.scalar(sa.select(sa.func.max(vacancies.c.last_seen_at)).where(_open_to(country)))
    if latest is None:
        return [sa.false()]
    start = day_start(market_day(latest))
    return [vacancies.c.last_seen_at >= max(start, since), _fresh(latest), _open_to(country)]

_OPTIONAL_VACANCY_COLUMNS = frozenset({'location_city', 'work_format', 'skills_partial'})


def _execute_vacancy_select(conn: sa.Connection, columns: list, build_query):
    """Run a vacancy SELECT, falling back without newly added optional columns if migration 0017 is not yet applied."""
    try:
        return conn.execute(build_query(columns)).all()
    except (sa.exc.ProgrammingError, sa.exc.OperationalError) as error:
        msg = str(error).lower()
        if not any(col in msg for col in _OPTIONAL_VACANCY_COLUMNS):
            raise
        conn.rollback()
        safe_columns = [c for c in columns if c.name not in _OPTIONAL_VACANCY_COLUMNS]
        return conn.execute(build_query(safe_columns)).all()


_EMPTY_TUPLE: tuple[str, ...] = ()
_ELIGIBLE_CACHE: dict[tuple[str, ...], tuple[str, ...]] = {}


def _intern_str(value: Any) -> Any:
    return sys.intern(value) if isinstance(value, str) else value


def _intern_tuple(values: Any, *, cache_tuple: bool = False) -> tuple[str, ...]:
    if not values:
        return _EMPTY_TUPLE
    result = tuple(sys.intern(item) if isinstance(item, str) else item for item in values)
    if cache_tuple:
        cached = _ELIGIBLE_CACHE.get(result)
        if cached is not None:
            return cached
        if len(_ELIGIBLE_CACHE) < 64:
            _ELIGIBLE_CACHE[result] = result
    return result


class _SlotRow(Mapping[str, Any]):
    """Read-only Mapping backed by __slots__ to avoid per-row Python dict overhead."""

    __slots__ = ()
    _FIELDS: tuple[str, ...] = ()
    _FIELD_SET: frozenset[str] = frozenset()

    def __getitem__(self, key: str) -> Any:
        if key in self._FIELD_SET:
            return getattr(self, key)
        raise KeyError(key)

    def get(self, key: str, default: Any = None) -> Any:
        if key in self._FIELD_SET:
            return getattr(self, key)
        return default

    def __iter__(self):
        return iter(self._FIELDS)

    def __len__(self) -> int:
        return len(self._FIELDS)

    def __contains__(self, key: object) -> bool:
        return key in self._FIELD_SET


class VacancyRow(_SlotRow):
    _FIELDS = (
        'source', 'source_id', 'title', 'company', 'url', 'profession',
        'skills', 'nice_skills', 'location_country', 'location_city',
        'work_format', 'is_remote', 'worldwide', 'eligible_countries',
        'seniority', 'experience', 'salary_min', 'salary_max',
        'salary_currency', 'salary_period', 'published_at', 'first_seen_at', 'last_seen_at',
    )
    _FIELD_SET = frozenset(_FIELDS)
    __slots__ = _FIELDS

    def __init__(self, mapping: Mapping[str, Any]) -> None:
        self.source = _intern_str(mapping['source'])
        self.source_id = mapping['source_id']
        self.title = mapping['title']
        self.company = _intern_str(mapping['company'])
        self.url = mapping['url']
        self.profession = _intern_str(mapping['profession'])
        self.skills = _intern_tuple(mapping['skills'])
        self.nice_skills = _intern_tuple(mapping['nice_skills'])
        self.location_country = _intern_str(mapping['location_country'])
        self.location_city = _intern_str(mapping.get('location_city'))
        self.work_format = _intern_str(mapping.get('work_format'))
        self.is_remote = mapping['is_remote']
        self.worldwide = mapping['worldwide']
        self.eligible_countries = _intern_tuple(mapping['eligible_countries'], cache_tuple=True)
        self.seniority = _intern_str(mapping['seniority'])
        self.experience = _intern_str(mapping['experience'])
        self.salary_min = mapping['salary_min']
        self.salary_max = mapping['salary_max']
        self.salary_currency = _intern_str(mapping['salary_currency'])
        self.salary_period = _intern_str(mapping['salary_period'])
        self.published_at = mapping['published_at']
        self.first_seen_at = mapping['first_seen_at']
        self.last_seen_at = mapping['last_seen_at']


class MarketPostingRow(_SlotRow):
    _FIELDS = (
        'source', 'profession', 'skills', 'company', 'title',
        'seniority', 'experience', 'location_country',
        'published_at', 'first_seen_at', 'last_seen_at',
    )
    _FIELD_SET = frozenset(_FIELDS)
    __slots__ = _FIELDS

    def __init__(self, mapping: Mapping[str, Any]) -> None:
        self.source = _intern_str(mapping['source'])
        self.profession = _intern_str(mapping['profession'])
        self.skills = _intern_tuple(mapping['skills'])
        self.company = _intern_str(mapping['company'])
        self.title = mapping['title']
        self.seniority = _intern_str(mapping['seniority'])
        self.experience = _intern_str(mapping['experience'])
        self.location_country = _intern_str(mapping['location_country'])
        self.published_at = mapping['published_at']
        self.first_seen_at = mapping['first_seen_at']
        self.last_seen_at = mapping['last_seen_at']


_EXCLUDED_RECENT_COLUMNS = frozenset({'description', 'skills_partial'})


def list_recent_vacancies(profession: str | None, country: str, since: datetime) -> list[Any]:
    """Postings of a profession (every profession for None) open now (`_open_now`) that a resident of `country`
    can apply to.

    Stale postings are left out and reposts of one company and title count once (domain.postings)."""
    with get_engine().connect() as conn:
        conditions = _open_now(conn, country, since)
        if profession is not None:
            conditions.append(vacancies.c.profession == profession)
        columns = [column for column in vacancies.c if column.name not in _EXCLUDED_RECENT_COLUMNS]
        rows = _execute_vacancy_select(
            conn,
            columns,
            lambda cols: sa.select(*cols).where(*conditions)
            .order_by(vacancies.c.published_at.desc().nulls_last()).limit(8000 if profession else 40000),
        )
        return distinct_postings(VacancyRow(row._mapping) for row in rows)

def list_vacancy_skills(country: str, since: datetime) -> list[dict]:
    """Profession and required skills of every posting open now (`_open_now`) that a resident of `country` can apply to."""
    with get_engine().connect() as conn:
        query = sa.select(vacancies.c.profession, vacancies.c.skills, vacancies.c.company, vacancies.c.title,
                          vacancies.c.published_at, vacancies.c.first_seen_at).where(*_open_now(conn, country, since))
        return [{'profession': row['profession'], 'skills': row['skills']}
                for row in distinct_postings(dict(row._mapping) for row in conn.execute(query))]


def get_skill_courses(skills: list[str] | set[str] | tuple[str, ...], lang: str) -> dict[str, list] | None:
    """Courses stored for `skills` in `lang`, or None when the table is not migrated or unreachable."""
    unique = list(dict.fromkeys(skills))
    if not unique:
        return {}
    query = sa.select(skill_courses.c.skill, skill_courses.c.courses_json).where(
        skill_courses.c.lang == lang, skill_courses.c.skill.in_(unique))
    try:
        with get_engine().connect() as conn:
            return {row.skill: row.courses_json for row in conn.execute(query)}
    except (SQLAlchemyError, RuntimeError):
        return None


def upsert_skill_courses(entries: list[tuple[str, str, list]], connection: sa.Connection | None = None,
                         updated_at: datetime | None = None, keep_existing: bool = False) -> int:
    """Store `(skill, lang, courses)` rows, updating existing ones. Returns rows written.

    With `keep_existing`, a row already stored is left as it is: fills of missing skills (at request time from
    the older catalog, or the daily backfill) must never replace the weekly free-course choice, as they did on
    17 December 2026 when nine English rows (Power BI, Tableau, Excel...) were overwritten with empty lists."""
    if not entries:
        return 0
    stamp = updated_at or now()
    rows = [{'skill': skill, 'lang': lang, 'courses_json': courses, 'updated_at': stamp}
            for skill, lang, courses in entries]
    stmt = insert(skill_courses)
    upsert_stmt = stmt.on_conflict_do_nothing(
        index_elements=[skill_courses.c.skill, skill_courses.c.lang],
    ) if keep_existing else stmt.on_conflict_do_update(
        index_elements=[skill_courses.c.skill, skill_courses.c.lang],
        set_={'courses_json': stmt.excluded.courses_json, 'updated_at': stmt.excluded.updated_at},
    )
    if connection is not None:
        connection.execute(upsert_stmt, rows)
        return len(rows)
    try:
        with get_connection() as conn:
            conn.execute(upsert_stmt, rows)
        return len(rows)
    except (SQLAlchemyError, RuntimeError):
        return 0

def get_og_image(slug: str) -> bytes | None:
    """Stored 1200x630 OG PNG for `slug`, or None when missing or the table is not migrated."""
    query = sa.select(og_images.c.png).where(og_images.c.slug == slug)
    try:
        with get_engine().connect() as conn:
            data = conn.scalar(query)
        return bytes(data) if data is not None else None
    except (SQLAlchemyError, RuntimeError):
        return None


def upsert_og_images(entries: list[tuple[str, bytes]], updated_at: datetime | None = None) -> int:
    """Store `(slug, png)` preview images, updating existing rows. Returns rows written."""
    if not entries:
        return 0
    stamp = updated_at or now()
    rows = [{'slug': slug, 'png': png, 'updated_at': stamp} for slug, png in entries]
    stmt = insert(og_images)
    upsert_stmt = stmt.on_conflict_do_update(
        index_elements=[og_images.c.slug],
        set_={'png': stmt.excluded.png, 'updated_at': stmt.excluded.updated_at},
    )
    with get_connection() as conn:
        conn.execute(upsert_stmt, rows)
    return len(rows)


def list_source_first_seen(country: str) -> dict[str, datetime]:
    """Earliest first_seen_at per source among postings open to `country`."""
    query = (sa.select(vacancies.c.source, sa.func.min(vacancies.c.first_seen_at).label('first_seen_at'))
             .where(_open_to(country))
             .group_by(vacancies.c.source))
    with get_engine().connect() as conn:
        return {row['source']: _aware(row['first_seen_at'])
                for row in conn.execute(query).mappings() if row['first_seen_at'] is not None}


def list_open_by_place(since: date) -> list[dict]:
    """Open postings of both markets on each day from `since`, by place (PLACE_CODES)."""
    places = {code: place for place, code in PLACE_CODES.items()}
    query = sa.select(vacancy_daily.c.day, vacancy_daily.c.country, vacancy_daily.c.open_vacancies,
                      vacancy_daily.c.reconstructed).where(
        vacancy_daily.c.country.in_(places), NO_SKILL, vacancy_daily.c.day >= since)
    days: dict[date, dict] = {}
    with get_engine().connect() as conn:
        for row in conn.execute(query):
            day = row.day.date() if isinstance(row.day, datetime) else row.day
            point = days.setdefault(day, {'day': day, **dict.fromkeys(PLACE_CODES, 0), 'reconstructed': False})
            point[places[row.country]] = row.open_vacancies
            point['reconstructed'] = point['reconstructed'] or bool(row.reconstructed)
    return [days[day] for day in sorted(days)]


def list_place_postings(countries: tuple[str, ...], conn: sa.Connection | None = None) -> list[dict]:
    """Every stored posting open to one of `countries`, with the fields that decide the days and the place it counts in."""
    query = sa.select(vacancies.c.profession, vacancies.c.company, vacancies.c.title, vacancies.c.location_country,
                      vacancies.c.published_at, vacancies.c.first_seen_at, vacancies.c.last_seen_at).where(
        sa.or_(*(_open_to(country) for country in countries)))
    if conn is not None:
        return [dict(row._mapping) for row in conn.execute(query)]
    with get_engine().connect() as own:
        return [dict(row._mapping) for row in own.execute(query)]


def market_data_version(country: str) -> tuple:
    """A value that changes whenever the collector writes or deletes postings of `country`, or writes its daily counts."""
    postings = sa.select(sa.func.max(vacancies.c.last_seen_at), sa.func.count()).where(_open_to(country))
    daily = sa.select(sa.func.max(vacancy_daily.c.day), sa.func.sum(vacancy_daily.c.open_vacancies)).where(
        vacancy_daily.c.country.in_((country, *PLACE_CODES.values())), NO_SKILL)
    with get_engine().connect() as conn:
        return (*conn.execute(postings).one(), *conn.execute(daily).one())


def list_market_postings(country: str, since: datetime) -> list[Any]:
    """Every stored posting listed since `since` that a resident of `country` can apply to, with the fields the
    market page filters and counts by. Stale postings are kept: whether one counts depends on the day."""
    columns = [
        vacancies.c.source, vacancies.c.profession, vacancies.c.skills, vacancies.c.company,
        vacancies.c.title, vacancies.c.seniority, vacancies.c.experience, vacancies.c.location_country,
        vacancies.c.published_at, vacancies.c.first_seen_at, vacancies.c.last_seen_at,
    ]
    with get_engine().connect() as conn:
        rows = conn.execute(sa.select(*columns).where(vacancies.c.last_seen_at >= since, _open_to(country))).all()
        return [MarketPostingRow(row._mapping) for row in rows]

def list_market(country: str, profession: str | None, since) -> tuple[list[dict], list[dict], dict]:
    """Market history from `since` (a date) for the market page: per-profession daily totals, per-skill daily open
    counts (summed over professions) and a snapshot of the vacancies open on the latest collected day."""
    totals_query = sa.select(vacancy_daily.c.day, vacancy_daily.c.profession, vacancy_daily.c.open_vacancies,
                             vacancy_daily.c.new_vacancies, vacancy_daily.c.reconstructed).where(
        vacancy_daily.c.country == country, NO_SKILL, vacancy_daily.c.day >= since)
    skills_query = sa.select(vacancy_daily.c.day, vacancy_daily.c.skill,
                             sa.func.sum(vacancy_daily.c.open_vacancies).label('open_vacancies')).where(
        vacancy_daily.c.country == country, vacancy_daily.c.skill != '', vacancy_daily.c.day >= since)
    open_vacancies = [_open_to(country)]
    if profession:
        totals_query = totals_query.where(vacancy_daily.c.profession == profession)
        skills_query = skills_query.where(vacancy_daily.c.profession == profession)
        open_vacancies.append(vacancies.c.profession == profession)
    skills_query = skills_query.group_by(vacancy_daily.c.day, vacancy_daily.c.skill)
    with get_engine().connect() as conn:
        totals = [dict(row._mapping) for row in conn.execute(totals_query)]
        skills = [dict(row._mapping) for row in conn.execute(skills_query)]
        latest = conn.scalar(sa.select(sa.func.max(vacancies.c.last_seen_at)).where(_open_to(country)))
        snapshot = {'open': 0, 'country': 0, 'remote': 0, 'sources': {}}
        if latest is not None:
            start = day_start(market_day(latest))
            rows = conn.execute(sa.select(vacancies.c.location_country, vacancies.c.source, vacancies.c.profession,
                                          vacancies.c.company, vacancies.c.title, vacancies.c.published_at,
                                          vacancies.c.first_seen_at)
                                .where(*open_vacancies, vacancies.c.last_seen_at >= start, _fresh(latest)))
            for row in distinct_postings(dict(row._mapping) for row in rows):
                snapshot['open'] += 1
                snapshot['country' if row['location_country'] == country else 'remote'] += 1
                snapshot['sources'][row['source']] = snapshot['sources'].get(row['source'], 0) + 1
    for row in totals + skills:
        if isinstance(row['day'], datetime):
            row['day'] = row['day'].date()
    return totals, skills, snapshot


def _normalize_date(value: Any) -> date:
    return value.date() if isinstance(value, datetime) else value


def list_analytics_postings(country: str, conn: sa.Connection | None = None) -> list[dict]:
    """Stored postings open to `country` with every column needed for daily/weekly analytics snapshots."""
    query = sa.select(
        vacancies.c.source, vacancies.c.source_id, vacancies.c.profession, vacancies.c.company, vacancies.c.title,
        vacancies.c.location_country, vacancies.c.location_city, vacancies.c.work_format,
        vacancies.c.is_remote, vacancies.c.worldwide, vacancies.c.eligible_countries,
        vacancies.c.seniority, vacancies.c.experience,
        vacancies.c.salary_min, vacancies.c.salary_max, vacancies.c.salary_currency, vacancies.c.salary_period,
        vacancies.c.published_at, vacancies.c.first_seen_at, vacancies.c.last_seen_at,
    ).where(_open_to(country))
    if conn is not None:
        return [dict(row._mapping) for row in conn.execute(query)]
    with get_engine().connect() as own:
        return [dict(row._mapping) for row in own.execute(query)]


def list_salary_daily(
    country: str,
    profession: str,
    level: str,
    since: date,
    currency: str | None = None,
) -> list[dict]:
    """Daily salary snapshot rows from `since` for one `(country, profession, level)` segment."""
    query = sa.select(salary_daily).where(
        salary_daily.c.country == country,
        salary_daily.c.profession == profession,
        salary_daily.c.level == level,
        salary_daily.c.day >= since,
    ).order_by(salary_daily.c.day.asc(), salary_daily.c.currency.asc())
    if currency:
        query = query.where(salary_daily.c.currency.in_(('', currency.upper())))
    with get_engine().connect() as conn:
        rows = [dict(row._mapping) for row in conn.execute(query)]
    for row in rows:
        row['day'] = _normalize_date(row['day'])
    return rows


def list_market_breakdown_daily(
    country: str,
    dimension: str,
    profession: str,
    since: date,
) -> list[dict]:
    """Daily market breakdown rows from `since` for one `(country, dimension, profession)` slice."""
    query = sa.select(market_breakdown_daily).where(
        market_breakdown_daily.c.country == country,
        market_breakdown_daily.c.dimension == dimension,
        market_breakdown_daily.c.profession == profession,
        market_breakdown_daily.c.day >= since,
    ).order_by(market_breakdown_daily.c.day.asc(), market_breakdown_daily.c.value.asc())
    with get_engine().connect() as conn:
        rows = [dict(row._mapping) for row in conn.execute(query)]
    for row in rows:
        row['day'] = _normalize_date(row['day'])
    return rows


def list_profession_metrics_daily(country: str, profession: str, since: date) -> list[dict]:
    """Daily velocity and employer-breadth rows from `since` for one `(country, profession)` slice."""
    query = sa.select(profession_metrics_daily).where(
        profession_metrics_daily.c.country == country,
        profession_metrics_daily.c.profession == profession,
        profession_metrics_daily.c.day >= since,
    ).order_by(profession_metrics_daily.c.day.asc())
    with get_engine().connect() as conn:
        rows = [dict(row._mapping) for row in conn.execute(query)]
    for row in rows:
        row['day'] = _normalize_date(row['day'])
    return rows


def list_company_weekly(country: str, since_week: date) -> list[dict]:
    """Weekly top-hiring-company snapshot rows from `since_week` for `country`."""
    query = sa.select(company_weekly).where(
        company_weekly.c.country == country,
        company_weekly.c.week_start >= since_week,
    ).order_by(company_weekly.c.week_start.asc(), company_weekly.c.open_vacancies.desc(), company_weekly.c.company.asc())
    with get_engine().connect() as conn:
        rows = [dict(row._mapping) for row in conn.execute(query)]
    for row in rows:
        row['week_start'] = _normalize_date(row['week_start'])
    return rows

@contextmanager
def get_connection():
    with get_engine().begin() as conn:
        yield conn

def ensure_user(identity: dict) -> bool:
    """Create the user's row or update their name, when needed. Returns whether the account is being deleted."""
    with get_connection() as conn:
        row = conn.execute(sa.select(users.c.display_name, users.c.deletion_pending).where(users.c.id == identity['id'])).first()
        if row is not None and row.display_name == identity['display_name']:
            return bool(row.deletion_pending)
        stmt = insert(users).values(id=identity['id'], display_name=identity['display_name'], created_at=now(), updated_at=now())
        conn.execute(stmt.on_conflict_do_update(index_elements=[users.c.id], set_={'display_name': identity['display_name'], 'updated_at': now()}))
        return bool(row is not None and row.deletion_pending)

def is_deleting(user_id):
    with get_connection() as conn:
        return bool(conn.scalar(sa.select(users.c.deletion_pending).where(users.c.id == user_id)))

def _owned(conn, session_id, user_id, lock=False):
    """The user's result; with `lock`, only its id and progress, for a change: the whole of it is 65 KB."""
    try:
        session_id = str(UUID(session_id))
    except ValueError:
        return None
    columns = (sessions.c.id, sessions.c.progress_json) if lock else (sessions,)
    query = sa.select(*columns).where(sessions.c.id == session_id, sessions.c.user_id == user_id)
    return conn.execute(query.with_for_update() if lock else query).mappings().first()

def save_recommendation_session(*, session_id, user_id, profile, result_payload):
    """One row: the whole result is in `result_json`. The oldest results of a user over MAX_RECOMMENDATIONS go."""
    stamp = now()
    with get_connection() as conn:
        conn.execute(sessions.insert().values(
            id=session_id, user_id=user_id, top_profession=result_payload['top_profession'],
            alternative_profession=result_payload.get('alternative_profession'), profile_json=profile,
            result_json=result_payload, context='', progress_json={}, created_at=stamp, updated_at=stamp))
        latest = (sa.select(sessions.c.id).where(sessions.c.user_id == user_id)
                  .order_by(sessions.c.updated_at.desc()).limit(MAX_RECOMMENDATIONS))
        conn.execute(sessions.delete().where(sessions.c.user_id == user_id, sessions.c.id.not_in(latest.scalar_subquery())))

def list_recommendation_history(user_id, limit=12):
    """What a list of results shows. Whole results, 20-30 KB each, are read one at a time (get_recommendation_state)."""
    columns = [getattr(sessions.c, name) for name in ('id', 'top_profession', 'profile_json', 'progress_json', 'created_at', 'updated_at')]
    query = (sa.select(*columns, sessions.c.result_json['final_scores'].label('final_scores'))
             .where(sessions.c.user_id == user_id).order_by(sessions.c.updated_at.desc()).limit(limit))
    with get_connection() as conn:
        rows = conn.execute(query).mappings().all()
    return [{'id': row['id'], 'createdAt': row['created_at'].isoformat(), 'updatedAt': row['updated_at'].isoformat(),
        'top_profession': row['top_profession'], 'selectedProfession': row['progress_json'].get('selectedProfession') or row['top_profession'],
        'skillsCount': len((row['profile_json'] or {}).get('skills') or []),
        'results': {'session_id': row['id'], 'top_profession': row['top_profession'], 'final_scores': row['final_scores'] or {},
                    '_formData': row['profile_json'] or {}},
        'progress': {'done': row['progress_json'].get('doneSkills', []),
        'categoryOrder': row['progress_json'].get('categoryOrder', []), 'skillOrders': row['progress_json'].get('skillOrders', {})}} for row in rows]

def latest_profile(user_id) -> dict | None:
    """Profession and skills of the user's most recently updated result: form skills plus roadmap skills marked done."""
    with get_connection() as conn:
        row = conn.execute(sa.select(sessions.c.top_profession, sessions.c.profile_json, sessions.c.progress_json)
                           .where(sessions.c.user_id == user_id).order_by(sessions.c.updated_at.desc()).limit(1)).mappings().first()
    if row is None:
        return None
    progress = row['progress_json'] or {}
    skills = [*((row['profile_json'] or {}).get('skills') or []), *(progress.get('doneSkills') or [])]
    return {'profession': progress.get('selectedProfession') or row['top_profession'],
            'skills': [str(skill) for skill in dict.fromkeys(skills)]}

def get_recommendation_state(session_id, user_id):
    with get_connection() as conn:
        row = _owned(conn, session_id, user_id)
        if row is None:
            return None
        filters = conn.scalar(sa.select(preferences.c.filters_json).where(preferences.c.session_id == row['id']))
        return {'results': row['result_json'], 'progress': row['progress_json'], 'filters': filters or {}}

PLAN_DEFAULTS = {'priority': [], 'weeklyHours': None, 'remindWeekly': False}


def update_recommendation_progress(*, session_id, user_id, done_skills, category_order, skill_orders, selected_profession=None,
                                   plan: dict | None = None):
    """Saves the progress. Plan settings (PLAN_DEFAULTS keys) missing from `plan` keep their stored values: a client
    that does not know them, such as an older CLI, must not reset the pace or turn the weekly reminder off."""
    with get_connection() as conn:
        owned = _owned(conn, session_id, user_id, lock=True)
        if owned is None:
            return {'saved': False}
        previous = owned['progress_json'] or {}
        settings = {key: (plan or {}).get(key, previous.get(key, default)) for key, default in PLAN_DEFAULTS.items()}
        progress = dict(doneSkills=done_skills, categoryOrder=category_order, skillOrders=skill_orders,
                        selectedProfession=selected_profession, **settings)
        # The last weekly plan reminder is the server's to keep: the page does not send it back.
        reminded = previous.get(PLAN_REMINDED_KEY)
        stored = {**progress, PLAN_REMINDED_KEY: reminded} if reminded else progress
        conn.execute(sessions.update().where(sessions.c.id == session_id, sessions.c.user_id == user_id).values(progress_json=stored, updated_at=now()))
    return {'saved': True, 'progress': progress}

def save_course_filter_preferences(*, session_id, user_id, filters):
    with get_connection() as conn:
        if _owned(conn, session_id, user_id, lock=True) is None:
            return {'saved': False}
        conn.execute(preferences.delete().where(preferences.c.session_id == session_id))
        conn.execute(preferences.insert().values(session_id=session_id, filters_json=filters))
    return {'saved': True, 'filters': filters}

def delete_recommendation_history(user_id):
    with get_connection() as conn:
        conn.execute(sessions.delete().where(sessions.c.user_id == user_id))
    return {'deleted': True}

def delete_recommendation_session(session_id: str, user_id: str) -> bool:
    try:
        session_id = str(UUID(session_id))
    except ValueError:
        return False
    with get_connection() as conn:
        result = conn.execute(sessions.delete().where(sessions.c.id == session_id, sessions.c.user_id == user_id))
    return bool(result.rowcount)

def save_feedback(payload, user_id=None):
    from core.config import DEVELOPER_USER_IDS
    kind = payload['type']
    with get_connection() as conn:
        conn.execute(feedback.insert().values(id=str(uuid4()), user_id=user_id, created_at=now(), updated_at=now(),
            category={'review': 'general', 'feature': 'suggestion', 'bug': 'bug'}[kind],
            origin='developer' if user_id in DEVELOPER_USER_IDS else 'unverified',
            development_status='suggested' if kind == 'feature' else None, **payload))


def _public_feedback():
    return sa.and_(feedback.c.public_consent.is_(True), feedback.c.moderation_status == 'approved',
        feedback.c.type.in_(['review', 'feature']), feedback.c.origin.in_(['community', 'developer']))


def list_public_feedback(kind, user_id=None, offset=0, limit=20, roadmap_only=False):
    vote_count = sa.select(sa.func.count()).where(feedback_votes.c.feedback_id == feedback.c.id).scalar_subquery()
    voted = sa.exists().where(feedback_votes.c.feedback_id == feedback.c.id, feedback_votes.c.user_id == user_id) if user_id else sa.false()
    # Public identity is deliberately Anonymous; publication consent covers the text, not account metadata.
    query = sa.select(feedback.c.id, feedback.c.type, feedback.c.title, feedback.c.message, feedback.c.rating,
        feedback.c.created_at, feedback.c.development_status, feedback.c.roadmap_key,
        (feedback.c.origin == 'developer').label('developer_feedback'), vote_count.label('votes'), voted.label('voted'))
    query = query.where(_public_feedback(), feedback.c.type == kind)
    if roadmap_only:
        query = query.where(feedback.c.roadmap_key.is_not(None))
    with get_connection() as conn:
        rows = conn.execute(query.order_by(feedback.c.created_at.desc(), feedback.c.id).offset(offset).limit(limit + 1)).mappings().all()
    return {'items': [dict(row, display_name='Anonymous') for row in rows[:limit]], 'has_more': len(rows) > limit}


def set_feedback_vote(feedback_id, user_id, voted):
    with get_connection() as conn:
        row = conn.execute(sa.select(feedback.c.id).where(feedback.c.id == feedback_id, _public_feedback(),
            feedback.c.type == 'feature').with_for_update()).first()
        if row is None:
            return None
        if voted:
            conn.execute(insert(feedback_votes).values(id=str(uuid4()), feedback_id=feedback_id, user_id=user_id, created_at=now())
                .on_conflict_do_nothing(index_elements=['feedback_id', 'user_id']))
        else:
            conn.execute(feedback_votes.delete().where(feedback_votes.c.feedback_id == feedback_id, feedback_votes.c.user_id == user_id))
        count = conn.scalar(sa.select(sa.func.count()).select_from(feedback_votes).where(feedback_votes.c.feedback_id == feedback_id))
    return {'votes': count, 'voted': voted}


def moderate_feedback(feedback_id, action, *, origin=None, status=None, roadmap_key=None, note=''):
    from core.config import DEVELOPER_USER_IDS
    with get_connection() as conn:
        row = conn.execute(sa.select(feedback).where(feedback.c.id == feedback_id).with_for_update()).mappings().first()
        if row is None:
            raise ValueError('Feedback not found.')
        values = {'updated_at': now()}
        if action == 'approve':
            if not row['type'] or not row['public_consent'] or row['type'] == 'bug':
                raise ValueError('Only typed reviews/features with publication consent may be approved.')
            if origin not in {'community', 'developer', 'test'} or not note.strip():
                raise ValueError('Explicit origin and a moderation note are required.')
            if (row['user_id'] in DEVELOPER_USER_IDS or row['origin'] in {'developer', 'test'}) and origin == 'community':
                raise ValueError('Developer/test feedback cannot be relabeled as community feedback.')
            values.update(moderation_status='approved', origin=origin, moderation_note=note[:2000])
        elif action in {'reject', 'remove'}:
            values['moderation_status'] = 'rejected'
        elif action == 'status':
            if row['type'] != 'feature' or status not in {'suggested', 'planned', 'in_progress', 'released'} or not note.strip():
                raise ValueError('Feature status requires a valid status and verification note.')
            values.update(development_status=status, moderation_note=note[:2000])
        elif action == 'link':
            if row['type'] != 'feature' or roadmap_key not in ROADMAP_KEYS:
                raise ValueError('Use a known roadmap key for a feature suggestion.')
            values['roadmap_key'] = roadmap_key
        else:
            raise ValueError('Unknown moderation action.')
        conn.execute(feedback.update().where(feedback.c.id == feedback_id).values(**values))

def begin_account_deletion(user_id):
    with get_connection() as conn:
        conn.execute(users.update().where(users.c.id == user_id).values(deletion_pending=True, updated_at=now()))

def delete_application_user(user_id):
    with get_connection() as conn:
        conn.execute(users.delete().where(users.c.id == user_id))


def save_telegram_subscription(chat_id: int, profession: str, lang: str) -> None:
    """Follow one profession from a Telegram chat; following another replaces it."""
    values = {'chat_id': chat_id, 'profession': profession, 'lang': lang, 'created_at': now()}
    with get_engine().begin() as conn:
        if conn.execute(sa.update(telegram_subscriptions).where(telegram_subscriptions.c.chat_id == chat_id)
                        .values(profession=profession, lang=lang)).rowcount == 0:
            conn.execute(sa.insert(telegram_subscriptions).values(**values))


def delete_telegram_subscription(chat_id: int) -> bool:
    with get_engine().begin() as conn:
        return conn.execute(sa.delete(telegram_subscriptions).where(telegram_subscriptions.c.chat_id == chat_id)).rowcount > 0


def get_telegram_subscription(chat_id: int) -> dict | None:
    with get_engine().connect() as conn:
        row = conn.execute(sa.select(telegram_subscriptions).where(telegram_subscriptions.c.chat_id == chat_id)).first()
    return dict(row._mapping) if row else None


def list_telegram_subscriptions() -> list[dict]:
    with get_engine().connect() as conn:
        return [dict(row._mapping) for row in conn.execute(sa.select(telegram_subscriptions).order_by(telegram_subscriptions.c.chat_id))]


def mark_telegram_sent(chat_id: int, at: datetime) -> None:
    with get_engine().begin() as conn:
        conn.execute(sa.update(telegram_subscriptions).where(telegram_subscriptions.c.chat_id == chat_id).values(last_sent_at=at))


MAX_APPLICATIONS = 1000  # per user


def get_vacancy(source: str, source_id: str) -> dict | None:
    with get_connection() as conn:
        row = conn.execute(sa.select(vacancies).where(vacancies.c.source == source, vacancies.c.source_id == source_id)).mappings().first()
    return dict(row) if row else None


def find_vacancy(url: str, hh_id: str | None = None) -> dict | None:
    """A collected posting by its link, with or without the query string, or by its hh id."""
    base = url.split('#')[0].split('?')[0]
    match = sa.and_(sa.func.length(vacancies.c.url) <= INDEXED_URL,
                    sa.or_(vacancies.c.url == url, vacancies.c.url == base, vacancies.c.url.startswith(base + '?', autoescape=True)))
    if hh_id:
        match = sa.or_(match, sa.and_(vacancies.c.source == 'hh', vacancies.c.source_id == hh_id))
    with get_connection() as conn:
        row = conn.execute(sa.select(vacancies).where(match).limit(1)).mappings().first()
    return dict(row) if row else None


def latest_profile_skills(user_id: str) -> list[str]:
    """Skills of the user's most recent analysis, as entered."""
    with get_connection() as conn:
        profile = conn.scalar(sa.select(sessions.c.profile_json).where(sessions.c.user_id == user_id)
                              .order_by(sessions.c.updated_at.desc()).limit(1))
    return [str(skill) for skill in (profile or {}).get('skills') or [] if skill]


def _application_out(row, events: list[dict]) -> dict:
    data = dict(row)
    data.pop('user_id', None)
    for key in ('applied_at', 'created_at', 'updated_at'):
        data[key] = data[key].isoformat()
    data['published_at'] = data['published_at'].isoformat() if data.get('published_at') else None
    data.pop('reminded_at', None)
    data['skills'] = list(data['skills'] or [])
    data['history'] = [{'status': event['status'], 'at': event['created_at'].isoformat()} for event in events]
    return data


def list_job_applications(user_id: str) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(sa.select(job_applications).where(job_applications.c.user_id == user_id)
                            .order_by(job_applications.c.updated_at.desc())).mappings().all()
        ids = [row['id'] for row in rows]
        events = conn.execute(sa.select(job_application_events).where(job_application_events.c.application_id.in_(ids))
                              .order_by(job_application_events.c.created_at)).mappings().all() if ids else []
    by_application: dict[str, list[dict]] = {}
    for event in events:
        by_application.setdefault(event['application_id'], []).append(dict(event))
    return [_application_out(row, by_application.get(row['id'], [])) for row in rows]


def list_application_outcomes(user_id: str) -> list[dict]:
    """What the tracker's summary counts, without titles, links and descriptions."""
    with get_connection() as conn:
        rows = conn.execute(sa.select(job_applications.c.id, job_applications.c.status, job_applications.c.reason, job_applications.c.skills)
                            .where(job_applications.c.user_id == user_id)).mappings().all()
        events = conn.execute(sa.select(job_application_events.c.application_id, job_application_events.c.status)
                              .join(job_applications, job_applications.c.id == job_application_events.c.application_id)
                              .where(job_applications.c.user_id == user_id)).all()
    history: dict[str, list[dict]] = {}
    for application_id, status in events:
        history.setdefault(application_id, []).append({'status': status})
    return [{**row, 'history': history.get(row['id'], [])} for row in rows]


def create_job_application(user_id: str, values: dict) -> tuple[dict | None, bool]:
    """(application, created). An application for a posting the user already tracks is returned as it is; None when
    the user reached MAX_APPLICATIONS."""
    with get_connection() as conn:
        if values.get('source'):
            existing = conn.execute(sa.select(job_applications.c.id).where(
                job_applications.c.user_id == user_id, job_applications.c.source == values['source'],
                job_applications.c.source_id == values['source_id'])).scalar()
            if existing:
                return _get_application(conn, existing), False
        count = conn.scalar(sa.select(sa.func.count()).select_from(job_applications).where(job_applications.c.user_id == user_id))
        if (count or 0) >= MAX_APPLICATIONS:
            return None, False
        at = now()
        application_id = str(uuid4())
        conn.execute(job_applications.insert().values(id=application_id, user_id=user_id, created_at=at, updated_at=at,
                                                       **{'applied_at': at, **values}))
        conn.execute(job_application_events.insert().values(id=str(uuid4()), application_id=application_id,
                                                            status=values['status'], created_at=at))
        return _get_application(conn, application_id), True


def _get_application(conn, application_id: str) -> dict | None:
    row = conn.execute(sa.select(job_applications).where(job_applications.c.id == application_id)).mappings().first()
    if not row:
        return None
    events = conn.execute(sa.select(job_application_events).where(job_application_events.c.application_id == application_id)
                          .order_by(job_application_events.c.created_at)).mappings().all()
    return _application_out(row, [dict(event) for event in events])


def _owned_application(conn, application_id: str, user_id: str):
    try:
        application_id = str(UUID(application_id))
    except ValueError:
        return None
    return conn.execute(sa.select(job_applications).where(job_applications.c.id == application_id,
                                                          job_applications.c.user_id == user_id).with_for_update()).mappings().first()


def update_job_application(application_id: str, user_id: str, changes: dict) -> dict | None:
    """Apply `changes` (status, reason, note, applied_at) to one of the user's applications; a new status is recorded
    in its history. None when the application is not the user's."""
    with get_connection() as conn:
        row = _owned_application(conn, application_id, user_id)
        if not row:
            return None
        at = now()
        if changes.get('status') and changes['status'] != row['status']:
            conn.execute(job_application_events.insert().values(id=str(uuid4()), application_id=row['id'],
                                                                status=changes['status'], created_at=at))
        if changes.get('status', row['status']) != 'rejected':
            changes = {**changes, 'reason': None}  # a reason belongs to a rejection only
        conn.execute(job_applications.update().where(job_applications.c.id == row['id']).values(updated_at=at, **changes))
        return _get_application(conn, row['id'])


def create_telegram_link_code(user_id: str, code_hash: str, expires_at: datetime) -> None:
    """A new code replaces the user's earlier ones."""
    with get_connection() as conn:
        conn.execute(telegram_link_codes.delete().where(telegram_link_codes.c.user_id == user_id))
        conn.execute(telegram_link_codes.insert().values(code_hash=code_hash, user_id=user_id, expires_at=expires_at))


def redeem_telegram_link_code(code_hash: str, chat_id: int, lang: str) -> str | None:
    """Link the chat to the code's user and spend the code; the user id, or None for an unknown or expired code.
    The chat leaves any account it was linked to before, and the user any chat."""
    at = now()
    with get_connection() as conn:
        row = conn.execute(sa.select(telegram_link_codes).where(telegram_link_codes.c.code_hash == code_hash)).mappings().first()
        conn.execute(telegram_link_codes.delete().where(sa.or_(telegram_link_codes.c.code_hash == code_hash,
                                                               telegram_link_codes.c.expires_at <= at)))
        if not row or _aware(row['expires_at']) <= at:
            return None
        conn.execute(telegram_links.delete().where(sa.or_(telegram_links.c.chat_id == chat_id,
                                                          telegram_links.c.user_id == row['user_id'])))
        conn.execute(telegram_links.insert().values(user_id=row['user_id'], chat_id=chat_id, lang=lang, linked_at=at))
        return row['user_id']


def get_telegram_link(user_id: str) -> dict | None:
    with get_connection() as conn:
        row = conn.execute(sa.select(telegram_links).where(telegram_links.c.user_id == user_id)).mappings().first()
    return dict(row) if row else None


def telegram_link_user(chat_id: int) -> str | None:
    with get_connection() as conn:
        return conn.scalar(sa.select(telegram_links.c.user_id).where(telegram_links.c.chat_id == chat_id))


def list_telegram_links() -> list[dict]:
    with get_connection() as conn:
        return [dict(row) for row in conn.execute(sa.select(telegram_links).order_by(telegram_links.c.linked_at)).mappings()]


def delete_telegram_link(user_id: str | None = None, chat_id: int | None = None) -> bool:
    column, value = (telegram_links.c.user_id, user_id) if user_id is not None else (telegram_links.c.chat_id, chat_id)
    with get_connection() as conn:
        return conn.execute(telegram_links.delete().where(column == value)).rowcount > 0


PLAN_REMINDED_KEY = 'planRemindedAt'


def _plan_steps(result: dict, profession: str, progress: dict) -> list[dict]:
    """The roadmap of `profession` in the order the user gave it, with what they marked as done."""
    plan = (result.get('roadmaps_by_profession') or {}).get(profession, {}).get('roadmap_with_courses')
    if plan is None:
        plan = result.get('roadmap_with_courses') if profession == result.get('top_profession') else None
    done = set(progress.get('doneSkills') or [])

    def ordered(names, chosen) -> list[str]:
        names, places = list(names), {name: place for place, name in enumerate(chosen or [])}
        return sorted(names, key=lambda name: places.get(name, names.index(name)))
    return [{'category': category, 'skill': skill, 'is_done': f'{category}::{skill}' in done}
            for category in ordered(plan or {}, progress.get('categoryOrder'))
            for skill in ordered(plan[category], (progress.get('skillOrders') or {}).get(category))]


def list_weekly_plans(user_ids: list[str]) -> list[dict]:
    """For each of `user_ids`, the latest saved analysis whose plan asks for a weekly Telegram reminder: the profession
    picked in it, the profile's skills, the plan's steps for that profession and the progress saved with it."""
    if not user_ids:
        return []
    plans = {}
    with get_connection() as conn:
        rows = conn.execute(sa.select(sessions.c.id, sessions.c.user_id, sessions.c.top_profession, sessions.c.profile_json,
                                      sessions.c.progress_json).where(
                                sessions.c.user_id.in_(user_ids), sessions.c.progress_json['remindWeekly'].as_boolean())
                            .order_by(sessions.c.updated_at.desc())).mappings().all()
        for row in rows:
            progress = row['progress_json'] or {}
            user_id = str(row['user_id'])
            if user_id in plans:
                continue
            profession = progress.get('selectedProfession') or row['top_profession']
            result = conn.scalar(sa.select(sessions.c.result_json).where(sessions.c.id == row['id'])) or {}
            plans[user_id] = {
                'user_id': user_id, 'session_id': str(row['id']), 'profession': profession,
                'skills': list((row['profile_json'] or {}).get('skills') or []),
                'steps': _plan_steps(result, profession, progress), 'priority': list(progress.get('priority') or []),
                'weekly_hours': progress.get('weeklyHours'), 'reminded_at': progress.get(PLAN_REMINDED_KEY),
            }
    return list(plans.values())


def mark_plan_reminded(session_id: str, at: datetime) -> None:
    with get_connection() as conn:
        progress = conn.scalar(sa.select(sessions.c.progress_json).where(sessions.c.id == session_id).with_for_update())
        if progress is not None:
            conn.execute(sessions.update().where(sessions.c.id == session_id)
                         .values(progress_json={**progress, PLAN_REMINDED_KEY: at.isoformat()}))


def mark_application_reminded(application_id: str, at: datetime) -> None:
    with get_connection() as conn:
        conn.execute(job_applications.update().where(job_applications.c.id == application_id).values(reminded_at=at))


def list_applications_for_reminders(user_id: str) -> list[dict]:
    """The user's applications with the time of their last reminder, which the site's list leaves out."""
    reminded = dict(_reminded_at(user_id))
    return [{**item, 'reminded_at': reminded.get(item['id'])} for item in list_job_applications(user_id)]


def _reminded_at(user_id: str):
    with get_connection() as conn:
        for row in conn.execute(sa.select(job_applications.c.id, job_applications.c.reminded_at)
                                .where(job_applications.c.user_id == user_id)):
            yield row[0], _aware(row[1]) if row[1] else None


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)  # SQLite drops the zone


def delete_job_application(application_id: str, user_id: str) -> bool:
    with get_connection() as conn:
        row = _owned_application(conn, application_id, user_id)
        if not row:
            return False
        conn.execute(job_applications.delete().where(job_applications.c.id == row['id']))
        return True


def _saved_search_out(row) -> dict:
    return {
        'id': str(row['id']),
        'user_id': str(row['user_id']),
        'name': row['name'],
        'filters': dict(row['filters'] or {}),
        'notify_telegram': bool(row['notify_telegram']),
        'last_seen_at': _aware(row['last_seen_at']),
        'last_notified_at': _aware(row['last_notified_at']) if row['last_notified_at'] else None,
        'created_at': _aware(row['created_at']),
    }


def _owned_saved_search(conn, search_id: str, user_id: str):
    try:
        search_id = str(UUID(search_id))
    except ValueError:
        return None
    return conn.execute(
        sa.select(saved_searches).where(saved_searches.c.id == search_id, saved_searches.c.user_id == user_id)
    ).mappings().first()


def list_saved_searches(user_id: str) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            sa.select(saved_searches).where(saved_searches.c.user_id == user_id)
            .order_by(saved_searches.c.created_at.desc())
        ).mappings().all()
    return [_saved_search_out(row) for row in rows]


def create_saved_search(user_id: str, name: str, filters: dict, notify_telegram: bool = False) -> tuple[dict | None, str | None]:
    with get_connection() as conn:
        count = conn.scalar(sa.select(sa.func.count()).select_from(saved_searches).where(saved_searches.c.user_id == user_id))
        if (count or 0) >= MAX_SAVED_SEARCHES:
            return None, 'limit'
        duplicate = conn.scalar(
            sa.select(saved_searches.c.id).where(saved_searches.c.user_id == user_id, saved_searches.c.name == name)
        )
        if duplicate:
            return None, 'duplicate'
        at = now()
        search_id = str(uuid4())
        conn.execute(saved_searches.insert().values(
            id=search_id, user_id=user_id, name=name, filters=filters,
            notify_telegram=bool(notify_telegram), last_seen_at=at, last_notified_at=None, created_at=at,
        ))
        row = conn.execute(sa.select(saved_searches).where(saved_searches.c.id == search_id)).mappings().first()
    return (_saved_search_out(row), None) if row else (None, 'error')


def update_saved_search(search_id: str, user_id: str, changes: dict) -> tuple[dict | None, str | None]:
    with get_connection() as conn:
        row = _owned_saved_search(conn, search_id, user_id)
        if not row:
            return None, 'not_found'
        if 'name' in changes and changes['name'] != row['name']:
            duplicate = conn.scalar(
                sa.select(saved_searches.c.id).where(
                    saved_searches.c.user_id == user_id,
                    saved_searches.c.name == changes['name'],
                    saved_searches.c.id != row['id'],
                )
            )
            if duplicate:
                return None, 'duplicate'
        if changes:
            conn.execute(saved_searches.update().where(saved_searches.c.id == row['id']).values(**changes))
        updated = conn.execute(sa.select(saved_searches).where(saved_searches.c.id == row['id'])).mappings().first()
    return (_saved_search_out(updated), None) if updated else (None, 'not_found')


def delete_saved_search(search_id: str, user_id: str) -> bool:
    with get_connection() as conn:
        row = _owned_saved_search(conn, search_id, user_id)
        if not row:
            return False
        conn.execute(saved_searches.delete().where(saved_searches.c.id == row['id']))
        return True


def mark_saved_search_seen(search_id: str, user_id: str, at: datetime | None = None) -> dict | None:
    with get_connection() as conn:
        row = _owned_saved_search(conn, search_id, user_id)
        if not row:
            return None
        seen_at = at or now()
        conn.execute(saved_searches.update().where(saved_searches.c.id == row['id']).values(last_seen_at=seen_at))
        updated = conn.execute(sa.select(saved_searches).where(saved_searches.c.id == row['id'])).mappings().first()
    return _saved_search_out(updated) if updated else None


def list_notifiable_saved_searches(user_ids: list[str]) -> list[dict]:
    if not user_ids:
        return []
    with get_connection() as conn:
        rows = conn.execute(
            sa.select(saved_searches).where(
                saved_searches.c.user_id.in_(user_ids),
                saved_searches.c.notify_telegram.is_(True),
            ).order_by(saved_searches.c.created_at)
        ).mappings().all()
    return [_saved_search_out(row) for row in rows]


def mark_saved_search_notified(search_id: str, at: datetime) -> None:
    with get_connection() as conn:
        conn.execute(saved_searches.update().where(saved_searches.c.id == search_id).values(last_notified_at=at))
