"""When an item went into "processing", so a lost or stuck job can be found

Revision ID: a8c3f5e19d72
Revises: f4b1d8e2a6c9
Create Date: 2026-12-28 17:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a8c3f5e19d72'
down_revision: Union[str, None] = 'f4b1d8e2a6c9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('items') as batch:
        batch.add_column(sa.Column('processing_since', sa.DateTime(timezone=True), nullable=True))
    # Items stuck in "processing" right now get one more try at the next start-up.
    op.execute(sa.text("UPDATE items SET processing_since = CURRENT_TIMESTAMP WHERE status = 'processing'"))


def downgrade() -> None:
    with op.batch_alter_table('items') as batch:
        batch.drop_column('processing_since')
