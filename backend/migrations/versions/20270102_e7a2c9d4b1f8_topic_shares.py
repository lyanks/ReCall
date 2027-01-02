"""View-only links to a topic (idea №23)

Revision ID: e7a2c9d4b1f8
Revises: d2b7e4f8a1c6
Create Date: 2027-01-02 17:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e7a2c9d4b1f8'
down_revision: Union[str, None] = 'd2b7e4f8a1c6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'topic_shares',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('topic', sa.String(length=120), nullable=False),
        sa.Column('token', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('owner_id', 'topic'),
    )
    op.create_index('ix_topic_shares_owner_id', 'topic_shares', ['owner_id'])
    op.create_index('ix_topic_shares_token', 'topic_shares', ['token'], unique=True)


def downgrade() -> None:
    op.drop_index('ix_topic_shares_token', table_name='topic_shares')
    op.drop_index('ix_topic_shares_owner_id', table_name='topic_shares')
    op.drop_table('topic_shares')
