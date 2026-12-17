"""Pydantic request and response schemas for Phase 1 API endpoints."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    """Health check response payload."""

    status: str
    database: str


class SettingsOut(BaseModel):
    """Current user settings."""

    username: str
    recent_games_limit: int
    time_class: str
    my_rating_label: str


class SettingsUpdate(BaseModel):
    """Partial or full update payload for user settings."""

    username: str | None = None
    recent_games_limit: int | None = Field(default=None, ge=1, le=200)
    time_class: str | None = None
    my_rating_label: str | None = None


class SyncRequest(BaseModel):
    """Optional parameters for triggering a Chess.com sync."""

    limit: int | None = Field(default=None, ge=1, le=200)
    time_class: str | None = None


class ImportPgnRequest(BaseModel):
    """Pasted PGN import payload."""

    pgn: str = Field(..., min_length=1)
    my_username: str | None = None


class IngestResponse(BaseModel):
    """Counts and IDs returned from sync or PGN import."""

    imported: int
    duplicates: int
    skipped: int
    skipped_reasons: dict[str, int]
    game_ids: list[int]


class MoveOut(BaseModel):
    """Serialized move row."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    ply: int
    san: str
    uci: str
    fen_before: str
    fen_after: str
    color: str
    clock_remaining_ms: int | None
    time_spent_ms: int | None
    is_book: bool
    eval_before_cp: int | None
    eval_after_cp: int | None
    mate_before: int | None
    mate_after: int | None
    win_pct_before: float | None
    win_pct_after: float | None
    best_uci: str | None
    best_san: str | None
    best_line_json: str | None
    classification: str | None
    missed_win: bool
    accuracy: float | None
    phase: str | None
    blunder_category: str | None
    facts_json: str | None
    template_text: str | None


class AnalyzeRequest(BaseModel):
    """Options for queuing single-game analysis."""

    quick: bool = False


class AnalyzeRecentRequest(BaseModel):
    """Request to queue up to n recent non-analyzed games."""

    n: int = Field(default=10, ge=1, le=200)
    quick: bool = False


class AnalysisJobOut(BaseModel):
    """Serialized analysis job state."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    game_id: int
    depth: int
    status: str
    progress: float
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class AnalyzeRecentResponse(BaseModel):
    """Response when queuing recent games."""

    queued_count: int
    jobs: list[AnalysisJobOut]


class EvalRequest(BaseModel):
    """Single-position evaluation request (what-if mode)."""

    fen: str = Field(..., min_length=1)
    depth: int | None = Field(default=None, ge=1, le=30)
    multipv: int = Field(default=3, ge=1, le=5)


class EvalLineOut(BaseModel):
    """Single engine line returned by POST /api/eval."""

    move_uci: str
    cp: int | None
    mate: int | None
    pv: list[str]


class EvalResponse(BaseModel):
    """Single-position evaluation response."""

    fen: str
    depth: int
    lines: list[EvalLineOut]


class GameSummary(BaseModel):
    """Game list row summary."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    source: str
    external_id: str | None
    url: str | None
    played_at: datetime | None
    time_class: str | None
    time_control: str | None
    base_seconds: int | None
    increment: int | None
    rated: bool | None
    my_color: str | None
    my_username: str | None
    opponent_username: str | None
    my_rating: int | None
    opponent_rating: int | None
    result: str | None
    termination: str | None
    eco: str | None
    opening_name: str | None
    num_plies: int
    analysis_status: str
    accuracy_me: float | None
    accuracy_opp: float | None
    created_at: datetime


class GameListResponse(BaseModel):
    """Paginated list of games."""

    total: int
    limit: int
    offset: int
    items: list[GameSummary]


class GameDetail(GameSummary):
    """Detailed game view including full PGN and ordered moves."""

    pgn: str
    moves: list[MoveOut]
