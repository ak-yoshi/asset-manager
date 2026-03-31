"""member_group_position_as_name

Revision ID: c31a9f2b
Revises: 6b7452e6b621
Create Date: 2026-03-31 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c31a9f2b"
down_revision: Union[str, Sequence[str], None] = "6b7452e6b621"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add new nullable columns
    with op.batch_alter_table("members", schema=None) as batch_op:
        batch_op.add_column(sa.Column("group_name", sa.String(length=256), nullable=True))
        batch_op.add_column(sa.Column("position_name", sa.String(length=256), nullable=True))

    # Populate from groups / positions
    op.execute(
        """
        UPDATE members
        SET group_name = (SELECT name FROM groups WHERE groups.id = members.group_id),
            position_name = (SELECT name FROM positions WHERE positions.id = members.position_id)
    """
    )

    # Drop old columns and enforce NOT NULL
    with op.batch_alter_table("members", schema=None) as batch_op:
        batch_op.drop_column("group_id")
        batch_op.drop_column("position_id")
        batch_op.alter_column("group_name", nullable=False)
        batch_op.alter_column("position_name", nullable=False)


def downgrade() -> None:
    with op.batch_alter_table("members", schema=None) as batch_op:
        batch_op.add_column(sa.Column("group_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("position_id", sa.Integer(), nullable=True))

    op.execute(
        """
        UPDATE members
        SET group_id   = (SELECT id FROM groups    WHERE groups.name    = members.group_name),
            position_id = (SELECT id FROM positions WHERE positions.name = members.position_name)
    """
    )

    with op.batch_alter_table("members", schema=None) as batch_op:
        batch_op.drop_column("group_name")
        batch_op.drop_column("position_name")
        batch_op.alter_column("group_id", nullable=False)
        batch_op.alter_column("position_id", nullable=False)
        batch_op.create_foreign_key("fk_members_group_id", "groups", ["group_id"], ["id"])
        batch_op.create_foreign_key("fk_members_position_id", "positions", ["position_id"], ["id"])
