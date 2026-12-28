"""Deleted items wait a few minutes before they are removed, so "Undo" can bring them back

Revision ID: c9f1a6d3e8b2
Revises: b4e7d2a9c1f3
Create Date: 2026-12-28 20:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c9f1a6d3e8b2'
down_revision: Union[str, None] = 'b4e7d2a9c1f3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('items') as batch:
        batch.add_column(sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True))
        batch.create_index('ix_items_deleted_at', ['deleted_at'])


def downgrade() -> None:
    with op.batch_alter_table('items') as batch:
        batch.drop_index('ix_items_deleted_at')
        batch.drop_column('deleted_at')
