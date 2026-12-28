"""Telegram bot (linked chats, one-time codes, handled updates) and review reminder counters on items

Revision ID: d2b7e4f8a1c6
Revises: c9f1a6d3e8b2
Create Date: 2026-12-28 21:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd2b7e4f8a1c6'
down_revision: Union[str, None] = 'c9f1a6d3e8b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('items') as batch:
        batch.add_column(sa.Column('review_done', sa.Integer(), nullable=False, server_default='0'))
        batch.add_column(sa.Column('review_sent', sa.Integer(), nullable=False, server_default='0'))
    op.create_table(
        'telegram_links',
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('chat_id', sa.BigInteger(), nullable=False),
        sa.Column('reminders', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_telegram_links_chat_id', 'telegram_links', ['chat_id'], unique=True)
    op.create_table(
        'telegram_codes',
        sa.Column('code_hash', sa.String(64), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_telegram_codes_user_id', 'telegram_codes', ['user_id'])
    op.create_table(
        'telegram_updates',
        sa.Column('update_id', sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_telegram_updates_received_at', 'telegram_updates', ['received_at'])


def downgrade() -> None:
    op.drop_table('telegram_updates')
    op.drop_table('telegram_codes')
    op.drop_table('telegram_links')
    with op.batch_alter_table('items') as batch:
        batch.drop_column('review_sent')
        batch.drop_column('review_done')
