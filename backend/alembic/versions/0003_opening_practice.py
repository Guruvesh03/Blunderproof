"""add practice_sessions table

Revision ID: 0003_opening_practice
Revises: 0002_openings_catalog
Create Date: 2026-12-18 17:00:00.000000+00:00

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_opening_practice"
down_revision: Union[str, Sequence[str], None] = "0002_openings_catalog"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create practice_sessions table for full-game opening practice."""
    op.create_table(
        "practice_sessions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("family_id", sa.String(length=128), nullable=False),
        sa.Column("variation_id", sa.String(length=128), nullable=False),
        sa.Column("variation_name", sa.String(length=255), nullable=False),
        sa.Column("opening_moves_json", sa.Text(), nullable=False),
        sa.Column("variation_queue_json", sa.Text(), nullable=True),
        sa.Column("user_side", sa.String(length=5), nullable=False),
        sa.Column("difficulty", sa.String(length=16), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("phase", sa.String(length=16), nullable=False),
        sa.Column("moves_json", sa.Text(), nullable=False),
        sa.Column("current_fen", sa.String(length=128), nullable=False),
        sa.Column("opening_ply_index", sa.Integer(), nullable=False),
        sa.Column("opening_completed", sa.Boolean(), nullable=False),
        sa.Column("opening_completed_fen", sa.String(length=128), nullable=True),
        sa.Column("opening_completed_at_ply", sa.Integer(), nullable=True),
        sa.Column("correct_opening_moves", sa.Integer(), nullable=False),
        sa.Column("deviation_count", sa.Integer(), nullable=False),
        sa.Column("deviations_json", sa.Text(), nullable=False),
        sa.Column("result", sa.String(length=16), nullable=True),
        sa.Column("termination", sa.String(length=64), nullable=True),
        sa.Column("state_version", sa.Integer(), nullable=False),
        sa.Column("report_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["family_id"], ["openings_catalog.family_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_practice_sessions_family_id", "practice_sessions", ["family_id"])
    op.create_index("ix_practice_sessions_status", "practice_sessions", ["status"])


def downgrade() -> None:
    """Drop practice_sessions table."""
    op.drop_index("ix_practice_sessions_status", table_name="practice_sessions")
    op.drop_index("ix_practice_sessions_family_id", table_name="practice_sessions")
    op.drop_table("practice_sessions")
