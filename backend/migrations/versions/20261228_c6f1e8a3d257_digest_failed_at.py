"""When the AI digest of an item last failed, so start-up retries it at most once a day

Revision ID: c6f1e8a3d257
Revises: b4e7d2a9c1f3
Create Date: 2026-12-28 20:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c6f1e8a3d257'
down_revision: Union[str, None] = 'b4e7d2a9c1f3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('items') as batch:
        batch.add_column(sa.Column('digest_failed_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('items') as batch:
        batch.drop_column('digest_failed_at')
