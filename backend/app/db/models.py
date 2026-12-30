"""SQLAlchemy 2 ORM models covering every table in docs/ARCHITECTURE.md."""

from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(UTC)


class Setting(Base):
    """Key-value persistent application settings."""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False, default="")


class Game(Base):
    """Imported chess game metadata and raw PGN."""

    __tablename__ = "games"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    played_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    time_class: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    time_control: Mapped[str | None] = mapped_column(String(64), nullable=True)
    base_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    increment: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rated: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    my_color: Mapped[str | None] = mapped_column(String(5), nullable=True, index=True)
    my_username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    opponent_username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    my_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    opponent_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    result: Mapped[str | None] = mapped_column(String(8), nullable=True, index=True)
    termination: Mapped[str | None] = mapped_column(String(128), nullable=True)
    eco: Mapped[str | None] = mapped_column(String(16), nullable=True)
    opening_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pgn: Mapped[str] = mapped_column(Text, nullable=False)
    num_plies: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    analysis_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="not_analyzed", index=True
    )
    accuracy_me: Mapped[float | None] = mapped_column(Float, nullable=True)
    accuracy_opp: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    moves: Mapped[list["Move"]] = relationship(
        back_populates="game",
        cascade="all, delete-orphan",
        order_by="Move.ply",
    )


class Move(Base):
    """Individual ply in a stored game, with clock and future analysis fields."""

    __tablename__ = "moves"
    __table_args__ = (UniqueConstraint("game_id", "ply", name="uq_moves_game_ply"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    game_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("games.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ply: Mapped[int] = mapped_column(Integer, nullable=False)
    san: Mapped[str] = mapped_column(String(32), nullable=False)
    uci: Mapped[str] = mapped_column(String(10), nullable=False)
    fen_before: Mapped[str] = mapped_column(String(128), nullable=False)
    fen_after: Mapped[str] = mapped_column(String(128), nullable=False)
    color: Mapped[str] = mapped_column(String(5), nullable=False)
    clock_remaining_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    time_spent_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_book: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    eval_before_cp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    eval_after_cp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mate_before: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mate_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    win_pct_before: Mapped[float | None] = mapped_column(Float, nullable=True)
    win_pct_after: Mapped[float | None] = mapped_column(Float, nullable=True)
    best_uci: Mapped[str | None] = mapped_column(String(10), nullable=True)
    best_san: Mapped[str | None] = mapped_column(String(32), nullable=True)
    best_line_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    classification: Mapped[str | None] = mapped_column(String(20), nullable=True)
    highlight: Mapped[str | None] = mapped_column(String(16), nullable=True)
    missed_win: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    phase: Mapped[str | None] = mapped_column(String(16), nullable=True)
    blunder_category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    facts_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    template_text: Mapped[str | None] = mapped_column(Text, nullable=True)

    game: Mapped[Game] = relationship(back_populates="moves")


class Position(Base):
    """Cached multi-PV Stockfish evaluation keyed by (fen, depth)."""

    __tablename__ = "positions"

    fen: Mapped[str] = mapped_column(String(128), primary_key=True)
    depth: Mapped[int] = mapped_column(Integer, primary_key=True)
    multipv_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class Explanation(Base):
    """Cached LLM explanations for moves, whole games, or ask-coach queries."""

    __tablename__ = "explanations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    game_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("games.id", ondelete="CASCADE"), nullable=True, index=True
    )
    ply: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False)
    input_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class AnalysisJob(Base):
    """Background analysis queue job state."""

    __tablename__ = "analysis_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    game_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("games.id", ondelete="CASCADE"), nullable=False, index=True
    )
    depth: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    progress: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LlmUsage(Base):
    """Daily token and request counters per LLM provider."""

    __tablename__ = "llm_usage"

    date: Mapped[str] = mapped_column(String(10), primary_key=True)
    provider: Mapped[str] = mapped_column(String(64), primary_key=True)
    requests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Drill(Base):
    """Tactical drill generated from a player's blunder or mistake."""

    __tablename__ = "drills"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    game_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("games.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ply: Mapped[int] = mapped_column(Integer, nullable=False)
    fen: Mapped[str] = mapped_column(String(128), nullable=False)
    side_to_move: Mapped[str] = mapped_column(String(5), nullable=False)
    solution_json: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class DrillReview(Base):
    """Leitner spaced-repetition state for a drill."""

    __tablename__ = "drill_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    drill_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("drills.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    box: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_result: Mapped[str | None] = mapped_column(String(16), nullable=True)
    last_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    successes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class OpeningProgress(Base):
    """Spaced-repetition progress for an opening academy line."""

    __tablename__ = "opening_progress"

    line_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    box: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    successes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Eco(Base):
    """Encyclopaedia of Chess Openings reference positions."""

    __tablename__ = "eco"

    code: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    pgn: Mapped[str] = mapped_column(Text, nullable=False)
    epd: Mapped[str] = mapped_column(String(128), primary_key=True)


class OpeningsCatalog(Base):
    """Catalog family entry grouped from ECO lines with curated or derived metadata."""

    __tablename__ = "openings_catalog"

    family_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    eco_codes_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    eco_range: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    entry_pgn: Mapped[str] = mapped_column(Text, nullable=False, default="")
    line_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    first_move_group: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    chooser: Mapped[str] = mapped_column(String(8), nullable=False, index=True)
    theory: Mapped[str] = mapped_column(String(16), nullable=False, default="low")
    style: Mapped[str] = mapped_column(String(16), nullable=False, default="balanced")
    level: Mapped[str] = mapped_column(String(16), nullable=False, default="intermediate")
    tags_source: Mapped[str] = mapped_column(String(16), nullable=False, default="derived")
    rare: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    has_gambit: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    primer_status: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    primer_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    primer_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    primer_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class OpeningsCatalogEco(Base):
    """Association mapping each ECO position EPD to its catalog family."""

    __tablename__ = "openings_catalog_eco"

    epd: Mapped[str] = mapped_column(
        String(128), ForeignKey("eco.epd", ondelete="CASCADE"), primary_key=True
    )
    family_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("openings_catalog.family_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )


class PracticeSession(Base):
    """Persistent full-game opening practice session against configured engine difficulty."""

    __tablename__ = "practice_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    family_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("openings_catalog.family_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    variation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    variation_name: Mapped[str] = mapped_column(String(255), nullable=False)
    opening_moves_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    variation_queue_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_side: Mapped[str] = mapped_column(String(5), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False, default="club")
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="guided")
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="in_opening", index=True
    )
    phase: Mapped[str] = mapped_column(String(16), nullable=False, default="opening")
    moves_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    current_fen: Mapped[str] = mapped_column(String(128), nullable=False)
    opening_ply_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    opening_completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    opening_completed_fen: Mapped[str | None] = mapped_column(String(128), nullable=True)
    opening_completed_at_ply: Mapped[int | None] = mapped_column(Integer, nullable=True)
    correct_opening_moves: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    deviation_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    deviations_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    result: Mapped[str | None] = mapped_column(String(16), nullable=True)
    termination: Mapped[str | None] = mapped_column(String(64), nullable=True)
    state_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    report_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
