"""add opponent_elo column to practice_sessions

Revision ID: 0004_practice_opponent_elo
Revises: 0003_opening_practice
Create Date: 2026-12-20 15:30:00.000000+00:00

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_practice_opponent_elo"
down_revision: Union[str, Sequence[str], None] = "0003_opening_practice"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add nullable opponent_elo column for validated custom Stockfish UCI_Elo."""
    op.add_column(
        "practice_sessions",
        sa.Column("opponent_elo", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    """Remove opponent_elo column from practice_sessions."""
    with op.batch_alter_table("practice_sessions") as batch_op:
        batch_op.drop_column("opponent_elo")
