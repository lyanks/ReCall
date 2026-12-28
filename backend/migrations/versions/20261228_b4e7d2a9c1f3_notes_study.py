"""The user's own note on an item and its exam prep mark

Revision ID: b4e7d2a9c1f3
Revises: a8c3f5e19d72
Create Date: 2026-12-28 18:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b4e7d2a9c1f3'
down_revision: Union[str, None] = 'a8c3f5e19d72'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('items') as batch:
        batch.add_column(sa.Column('note', sa.Text(), server_default='', nullable=False))
        batch.add_column(sa.Column('study', sa.String(length=12), server_default='', nullable=False))
        batch.add_column(sa.Column('studied_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('items') as batch:
        batch.drop_column('studied_at')
        batch.drop_column('study')
        batch.drop_column('note')
