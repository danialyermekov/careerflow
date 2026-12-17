"""Telegram chats linked to accounts, for reminders about applications that got no update.

A user links a chat from the application tracker: the site issues a one-time code, the bot receives it with
/start and stores the chat for that user. Only a hash of the code is kept, and it expires after 15 minutes.
"""
from alembic import op
import sqlalchemy as sa

revision = '0011_telegram_links'
down_revision = '0010_job_applications'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('telegram_links',
        sa.Column('user_id', sa.Uuid(as_uuid=False), sa.ForeignKey('careerflow.users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('chat_id', sa.BigInteger, nullable=False),
        sa.Column('lang', sa.String(2), nullable=False),
        sa.Column('linked_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('chat_id', name='uq_telegram_link_chat'),
        schema='careerflow')
    op.create_table('telegram_link_codes',
        sa.Column('code_hash', sa.String(64), primary_key=True),
        sa.Column('user_id', sa.Uuid(as_uuid=False), sa.ForeignKey('careerflow.users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        schema='careerflow')
    op.add_column('job_applications', sa.Column('reminded_at', sa.DateTime(timezone=True)), schema='careerflow')
    for table in ('telegram_links', 'telegram_link_codes'):
        op.execute(f'ALTER TABLE careerflow.{table} ENABLE ROW LEVEL SECURITY')
        op.execute(f'REVOKE ALL ON TABLE careerflow.{table} FROM PUBLIC, anon, authenticated')


def downgrade():
    op.drop_column('job_applications', 'reminded_at', schema='careerflow')
    op.drop_table('telegram_link_codes', schema='careerflow')
    op.drop_table('telegram_links', schema='careerflow')
