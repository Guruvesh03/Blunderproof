"""add highlight column to moves table

Revision ID: 0004_move_highlight
Revises: 0003_opening_practice
Create Date: 2026-12-20 15:40:00.000000+00:00

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_move_highlight"
down_revision: Union[str, Sequence[str], None] = "0003_opening_practice"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add nullable moves.highlight column (null | 'great' | 'brilliant')."""
    op.add_column(
        "moves",
        sa.Column("highlight", sa.String(length=16), nullable=True),
    )


def downgrade() -> None:
    """Drop moves.highlight column."""
    with op.batch_alter_table("moves") as batch_op:
        batch_op.drop_column("highlight")
