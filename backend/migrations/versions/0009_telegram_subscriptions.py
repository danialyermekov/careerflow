"""Telegram chats following one profession for the weekly digest."""
from alembic import op
import sqlalchemy as sa

revision = '0009_telegram_subscriptions'
down_revision = '0008_usage_events'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('telegram_subscriptions',
        sa.Column('chat_id', sa.BigInteger, primary_key=True),
        sa.Column('profession', sa.String(100), nullable=False),
        sa.Column('lang', sa.String(2), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_sent_at', sa.DateTime(timezone=True)),
        schema='careerflow')
    op.execute('ALTER TABLE careerflow.telegram_subscriptions ENABLE ROW LEVEL SECURITY')
    op.execute('REVOKE ALL ON TABLE careerflow.telegram_subscriptions FROM PUBLIC, anon, authenticated')


def downgrade():
    op.drop_table('telegram_subscriptions', schema='careerflow')
