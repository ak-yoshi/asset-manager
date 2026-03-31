"""members_group_position_nullable

Revision ID: b9d1e2f3a4c5
Revises: c31a9f2b
Create Date: 2026-03-31 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'b9d1e2f3a4c5'
down_revision: Union[str, Sequence[str], None] = 'c31a9f2b'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('members', schema=None) as batch_op:
        batch_op.alter_column('group_name', existing_type=sa.String(length=256), nullable=True)
        batch_op.alter_column('position_name', existing_type=sa.String(length=256), nullable=True)


def downgrade() -> None:
    with op.batch_alter_table('members', schema=None) as batch_op:
        batch_op.alter_column('group_name', existing_type=sa.String(length=256), nullable=False)
        batch_op.alter_column('position_name', existing_type=sa.String(length=256), nullable=False)
