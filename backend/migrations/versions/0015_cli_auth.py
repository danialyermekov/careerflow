"""Device-flow sign-in codes and long-lived personal tokens for the CareerFlow CLI.

`cli_device_codes` holds short-lived device login requests (10 minutes): only the SHA-256 hash of `device_code`
is stored, while `user_code` (`XXXX-XXXX`) is shown to the user on `/cli` to confirm sign-in.
`cli_tokens` stores only the SHA-256 hash of issued `cf_cli_...` tokens (90-day lifetime, individually revocable).
"""
from alembic import op
import sqlalchemy as sa

revision = '0015_cli_auth'
down_revision = '0014_application_details'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'cli_device_codes',
        sa.Column('device_code_hash', sa.String(64), primary_key=True),
        sa.Column('user_code', sa.String(16), nullable=False),
        sa.Column('device_name', sa.String(120), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('user_id', sa.Uuid(as_uuid=False), sa.ForeignKey('careerflow.users.id', ondelete='CASCADE')),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('user_code', name='uq_cli_device_user_code'),
        sa.CheckConstraint("status IN ('pending', 'approved', 'denied', 'consumed')", name='ck_cli_device_status'),
        schema='careerflow',
    )
    op.create_index('ix_cli_device_codes_expires', 'cli_device_codes', ['expires_at'], schema='careerflow')

    op.create_table(
        'cli_tokens',
        sa.Column('id', sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column('user_id', sa.Uuid(as_uuid=False), sa.ForeignKey('careerflow.users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('token_hash', sa.String(64), nullable=False),
        sa.Column('device_name', sa.String(120), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_used_at', sa.DateTime(timezone=True)),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True)),
        sa.UniqueConstraint('token_hash', name='uq_cli_token_hash'),
        schema='careerflow',
    )
    op.create_index('ix_cli_tokens_user', 'cli_tokens', ['user_id', 'created_at'], schema='careerflow')

    for table in ('cli_device_codes', 'cli_tokens'):
        op.execute(f'ALTER TABLE careerflow.{table} ENABLE ROW LEVEL SECURITY')
        op.execute(f'REVOKE ALL ON TABLE careerflow.{table} FROM PUBLIC, anon, authenticated')


def downgrade():
    op.drop_index('ix_cli_tokens_user', table_name='cli_tokens', schema='careerflow')
    op.drop_table('cli_tokens', schema='careerflow')
    op.drop_index('ix_cli_device_codes_expires', table_name='cli_device_codes', schema='careerflow')
    op.drop_table('cli_device_codes', schema='careerflow')
