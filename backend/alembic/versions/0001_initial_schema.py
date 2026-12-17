"""initial schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-17 00:00:00.000000+00:00

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create all initial Blunderproof tables."""
    op.create_table(
        "settings",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )

    op.create_table(
        "games",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("external_id", sa.String(length=255), nullable=True),
        sa.Column("url", sa.String(length=512), nullable=True),
        sa.Column("played_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("time_class", sa.String(length=32), nullable=True),
        sa.Column("time_control", sa.String(length=64), nullable=True),
        sa.Column("base_seconds", sa.Integer(), nullable=True),
        sa.Column("increment", sa.Integer(), nullable=True),
        sa.Column("rated", sa.Boolean(), nullable=True),
        sa.Column("my_color", sa.String(length=5), nullable=True),
        sa.Column("my_username", sa.String(length=64), nullable=True),
        sa.Column("opponent_username", sa.String(length=64), nullable=True),
        sa.Column("my_rating", sa.Integer(), nullable=True),
        sa.Column("opponent_rating", sa.Integer(), nullable=True),
        sa.Column("result", sa.String(length=8), nullable=True),
        sa.Column("termination", sa.String(length=128), nullable=True),
        sa.Column("eco", sa.String(length=16), nullable=True),
        sa.Column("opening_name", sa.String(length=255), nullable=True),
        sa.Column("pgn", sa.Text(), nullable=False),
        sa.Column("num_plies", sa.Integer(), nullable=False),
        sa.Column("analysis_status", sa.String(length=20), nullable=False),
        sa.Column("accuracy_me", sa.Float(), nullable=True),
        sa.Column("accuracy_opp", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("external_id"),
    )
    op.create_index("ix_games_analysis_status", "games", ["analysis_status"])
    op.create_index("ix_games_my_color", "games", ["my_color"])
    op.create_index("ix_games_played_at", "games", ["played_at"])
    op.create_index("ix_games_result", "games", ["result"])
    op.create_index("ix_games_time_class", "games", ["time_class"])

    op.create_table(
        "moves",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("ply", sa.Integer(), nullable=False),
        sa.Column("san", sa.String(length=32), nullable=False),
        sa.Column("uci", sa.String(length=10), nullable=False),
        sa.Column("fen_before", sa.String(length=128), nullable=False),
        sa.Column("fen_after", sa.String(length=128), nullable=False),
        sa.Column("color", sa.String(length=5), nullable=False),
        sa.Column("clock_remaining_ms", sa.Integer(), nullable=True),
        sa.Column("time_spent_ms", sa.Integer(), nullable=True),
        sa.Column("is_book", sa.Boolean(), nullable=False),
        sa.Column("eval_before_cp", sa.Integer(), nullable=True),
        sa.Column("eval_after_cp", sa.Integer(), nullable=True),
        sa.Column("mate_before", sa.Integer(), nullable=True),
        sa.Column("mate_after", sa.Integer(), nullable=True),
        sa.Column("win_pct_before", sa.Float(), nullable=True),
        sa.Column("win_pct_after", sa.Float(), nullable=True),
        sa.Column("best_uci", sa.String(length=10), nullable=True),
        sa.Column("best_san", sa.String(length=32), nullable=True),
        sa.Column("best_line_json", sa.Text(), nullable=True),
        sa.Column("classification", sa.String(length=20), nullable=True),
        sa.Column("missed_win", sa.Boolean(), nullable=False),
        sa.Column("accuracy", sa.Float(), nullable=True),
        sa.Column("phase", sa.String(length=16), nullable=True),
        sa.Column("blunder_category", sa.String(length=32), nullable=True),
        sa.Column("facts_json", sa.Text(), nullable=True),
        sa.Column("template_text", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["game_id"], ["games.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("game_id", "ply", name="uq_moves_game_ply"),
    )
    op.create_index("ix_moves_game_id", "moves", ["game_id"])

    op.create_table(
        "positions",
        sa.Column("fen", sa.String(length=128), nullable=False),
        sa.Column("depth", sa.Integer(), nullable=False),
        sa.Column("multipv_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("fen", "depth"),
    )

    op.create_table(
        "explanations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=True),
        sa.Column("ply", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=True),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column("prompt_version", sa.String(length=32), nullable=False),
        sa.Column("input_hash", sa.String(length=64), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["game_id"], ["games.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("input_hash"),
    )
    op.create_index("ix_explanations_game_id", "explanations", ["game_id"])

    op.create_table(
        "analysis_jobs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("depth", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("progress", sa.Float(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["game_id"], ["games.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_analysis_jobs_game_id", "analysis_jobs", ["game_id"])

    op.create_table(
        "llm_usage",
        sa.Column("date", sa.String(length=10), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("requests", sa.Integer(), nullable=False),
        sa.Column("tokens_in", sa.Integer(), nullable=False),
        sa.Column("tokens_out", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("date", "provider"),
    )

    op.create_table(
        "drills",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("ply", sa.Integer(), nullable=False),
        sa.Column("fen", sa.String(length=128), nullable=False),
        sa.Column("side_to_move", sa.String(length=5), nullable=False),
        sa.Column("solution_json", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["game_id"], ["games.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_drills_game_id", "drills", ["game_id"])

    op.create_table(
        "drill_reviews",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("drill_id", sa.Integer(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("box", sa.Integer(), nullable=False),
        sa.Column("last_result", sa.String(length=16), nullable=True),
        sa.Column("last_time_ms", sa.Integer(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("successes", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["drill_id"], ["drills.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("drill_id"),
    )

    op.create_table(
        "opening_progress",
        sa.Column("line_id", sa.String(length=128), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("box", sa.Integer(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("successes", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("line_id"),
    )

    op.create_table(
        "eco",
        sa.Column("code", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("pgn", sa.Text(), nullable=False),
        sa.Column("epd", sa.String(length=128), nullable=False),
        sa.PrimaryKeyConstraint("epd"),
    )
    op.create_index("ix_eco_code", "eco", ["code"])


def downgrade() -> None:
    """Drop all Blunderproof tables."""
    op.drop_index("ix_eco_code", table_name="eco")
    op.drop_table("eco")
    op.drop_table("opening_progress")
    op.drop_table("drill_reviews")
    op.drop_index("ix_drills_game_id", table_name="drills")
    op.drop_table("drills")
    op.drop_table("llm_usage")
    op.drop_index("ix_analysis_jobs_game_id", table_name="analysis_jobs")
    op.drop_table("analysis_jobs")
    op.drop_index("ix_explanations_game_id", table_name="explanations")
    op.drop_table("explanations")
    op.drop_table("positions")
    op.drop_index("ix_moves_game_id", table_name="moves")
    op.drop_table("moves")
    op.drop_index("ix_games_time_class", table_name="games")
    op.drop_index("ix_games_result", table_name="games")
    op.drop_index("ix_games_played_at", table_name="games")
    op.drop_index("ix_games_my_color", table_name="games")
    op.drop_index("ix_games_analysis_status", table_name="games")
    op.drop_table("games")
    op.drop_table("settings")
