"""When an item last went into "processing", so a lost background job can time out

Revision ID: a8c3f5d17e02
Revises: f4b1d8e2a6c9
Create Date: 2026-12-28 17:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a8c3f5d17e02'
down_revision: Union[str, None] = 'f4b1d8e2a6c9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('items', sa.Column('processing_since', sa.DateTime(timezone=True), nullable=True))
    # items already stuck: count their wait from when they were added (start-up gives them a new try anyway)
    op.execute(sa.text("UPDATE items SET processing_since = created_at WHERE status = 'processing'"))


def downgrade() -> None:
    op.drop_column('items', 'processing_since')
