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
    drill_time_seconds: int = 10
    preferred_style: str = "none"
    theory_tolerance: str = "medium"
    rating_band: str = "intermediate"
    show_highlights: bool = True


class SettingsUpdate(BaseModel):
    """Partial or full update payload for user settings."""

    username: str | None = None
    recent_games_limit: int | None = Field(default=None, ge=1, le=200)
    time_class: str | None = None
    my_rating_label: str | None = None
    drill_time_seconds: int | None = Field(default=None, ge=0, le=300)
    preferred_style: str | None = None
    theory_tolerance: str | None = None
    show_highlights: bool | None = None


class OpeningPreferencesOut(BaseModel):
    """Opening repertoire preferences and derived rating band."""

    preferred_style: str
    theory_tolerance: str
    rating_band: str


class OpeningPreferencesUpdate(BaseModel):
    """Update payload for opening preferences."""

    preferred_style: str | None = None
    theory_tolerance: str | None = None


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
    highlight: str | None = None
    missed_win: bool
    accuracy: float | None
    phase: str | None
    blunder_category: str | None
    facts_json: str | None
    template_text: str | None
    coach_explanation: "MoveCoachOut | None" = None


class MoveCoachOut(BaseModel):
    """Validated LLM explanation attached to a move."""

    explanation: str
    lesson: str = ""
    pattern: str = ""
    provider: str | None = None
    model: str | None = None


class GameSummaryCoachOut(BaseModel):
    """Validated LLM game-level summary."""

    strengths: list[str]
    recurring_problems: list[str]
    practice_focus: str
    provider: str | None = None
    model: str | None = None


class ExplainMoveRequest(BaseModel):
    """Request body for on-demand move explanation."""

    deep: bool = False


class ExplainMoveResponse(BaseModel):
    """Response from POST /api/moves/{game_id}/{ply}/explain."""

    source: str
    explanation: str
    lesson: str
    pattern: str
    provider: str | None
    model: str | None
    cached: bool


class AskRequest(BaseModel):
    """Request body for POST /api/ask."""

    fen: str = Field(..., min_length=1)
    question: str = Field(..., min_length=1, max_length=600)


class AskResponse(BaseModel):
    """Response from POST /api/ask."""

    source: str
    answer: str
    provider: str | None
    model: str | None
    cached: bool


class ProviderUsageOut(BaseModel):
    """Daily usage and readiness for one configured LLM provider."""

    name: str
    enabled: bool
    has_key: bool
    model: str
    ready: bool
    daily_request_limit: int
    requests_today: int
    tokens_in_today: int
    tokens_out_today: int


class LlmUsageOut(BaseModel):
    """Response for GET /api/llm/usage."""

    date: str
    configured: bool
    ask_requests_today: int
    ask_daily_limit: int
    providers: list[ProviderUsageOut]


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
    multipv: int = Field(default=3, ge=1, le=3)


class EvalLineOut(BaseModel):
    """Single engine line returned by POST /api/eval."""

    move_uci: str
    cp: int | None
    mate: int | None
    pv: list[str]


class PositionEvalUploadItem(BaseModel):
    """Per-position multi-PV lines uploaded from the browser WASM engine."""

    fen: str = Field(..., min_length=1)
    depth: int | None = Field(default=None, ge=1, le=30)
    lines: list[EvalLineOut] = Field(..., min_length=1)


class AnalysisUploadRequest(BaseModel):
    """Browser-computed Stage 1 evaluations for an entire game."""

    depth: int = Field(default=12, ge=1, le=30)
    positions: list[PositionEvalUploadItem] = Field(..., min_length=1)


class AnalysisUploadOut(BaseModel):
    """Result after processing uploaded browser evaluations through Stage 2."""

    game_id: int
    analysis_status: str
    depth: int
    positions_cached: int
    accuracy_me: float | None
    accuracy_opp: float | None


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


class ClockSeriesPoint(BaseModel):
    """Per-ply clock snapshot for both players."""

    ply: int
    color: str | None
    san: str | None
    phase: str | None
    clock_remaining_ms: int | None
    time_spent_ms: int | None
    white_remaining_ms: int | None
    black_remaining_ms: int | None


class GameClockSummaryOut(BaseModel):
    """Per-game clock analytics included in GameDetail."""

    has_clock_data: bool
    base_seconds: int | None
    increment: int | None
    first_below_20_ply: int | None
    first_below_10_ply: int | None
    spent_over_15pct_in_opening: bool
    slow_opening_plies: list[int]
    my_avg_time_ms: float | None
    opp_avg_time_ms: float | None
    my_avg_time_by_phase_ms: dict[str, float | None]
    opp_avg_time_by_phase_ms: dict[str, float | None]
    series: list[ClockSeriesPoint]


class ReviewPlayerSummaryOut(BaseModel):
    """Per-player accuracy, counts, and phase breakdown for GET /games/{id}/review-summary."""

    color: str
    username: str | None = None
    rating: int | None = None
    accuracy: float | None = None
    counts: dict[str, int]
    phase_accuracy: dict[str, float | None]
    total_moves: int


class ReviewSwingOut(BaseModel):
    """One of the five biggest evaluation swings in a game."""

    ply: int
    move_number: int
    color: str
    is_mine: bool
    san: str
    label: str
    classification: str | None = None
    highlight: str | None = None
    win_pct_delta_white: float
    abs_swing: float
    eval_before_cp: int | None = None
    eval_after_cp: int | None = None
    mate_before: int | None = None
    mate_after: int | None = None


class ReviewKeyMomentOut(BaseModel):
    """Key moment entry used for navigation and graph markers."""

    ply: int
    move_number: int
    color: str
    owner: str
    san: str
    label: str
    classification: str | None = None
    highlight: str | None = None
    missed_win: bool = False
    abs_swing: float = 0.0
    reasons: list[str]
    best_san: str | None = None


class ReviewSummaryOut(BaseModel):
    """Pure game review summary returned by GET /api/games/{id}/review-summary."""

    game_id: int
    analysis_status: str
    my_color: str | None = None
    opening_name: str | None = None
    eco: str | None = None
    book_ended_ply: int | None = None
    total_plies: int
    me: ReviewPlayerSummaryOut
    opponent: ReviewPlayerSummaryOut
    biggest_swings: list[ReviewSwingOut]
    key_moments: list[ReviewKeyMomentOut]


class TryAgainRequest(BaseModel):
    """Candidate move submitted from Review screen 'Try again' mode."""

    move_uci: str = Field(..., min_length=4, max_length=5)
    evaluations: list[PositionEvalUploadItem] | None = None


class TryAgainOut(BaseModel):
    """Drill-style grading result for a retried game mistake."""

    game_id: int
    ply: int
    accepted: bool
    played_uci: str
    played_san: str
    best_uci: str | None = None
    best_san: str | None = None
    best_line: list[str]
    win_pct_loss: float
    played_win_pct: float
    best_win_pct: float
    reason: str


class GameDetail(GameSummary):
    """Detailed game view including full PGN, ordered moves, clock analytics, and summary."""

    pgn: str
    moves: list[MoveOut]
    clock_summary: GameClockSummaryOut
    game_summary: GameSummaryCoachOut | None = None


class ClockCoverageOut(BaseModel):
    """Coverage counts for aggregate clock statistics."""

    requested_last: int
    recent_games_found: int
    analyzed_games: int
    included_games: int
    min_games_recommended: int


class ClockBucketOut(BaseModel):
    """Mistake/blunder counts and error rate for one remaining-clock bucket."""

    bucket: str
    moves: int
    inaccuracies: int
    mistakes: int
    blunders: int
    errors: int
    error_rate_pct: float


class ClockPhaseOut(BaseModel):
    """Average time per move by game phase."""

    phase: str
    my_moves: int
    my_avg_time_ms: float | None
    opp_moves: int
    opp_avg_time_ms: float | None


class ClockErrorShareOut(BaseModel):
    """Share of errors made under 10% base time remaining."""

    errors_total: int
    errors_under_10pct: int
    share_pct: float


class ClockPaceComparisonOut(BaseModel):
    """Overall average time per move compared against opponents."""

    my_avg_time_ms: float | None
    opp_avg_time_ms: float | None
    ratio: float | None


class ClockStatsOut(BaseModel):
    """Response payload for GET /api/stats/clock."""

    coverage: ClockCoverageOut
    buckets: list[ClockBucketOut]
    by_phase: list[ClockPhaseOut]
    error_share_under_10pct: ClockErrorShareOut
    time_trouble_games: int
    lost_on_time_games: int
    time_trouble_and_lost_on_time_games: int
    slow_opening_games: int
    time_usage_vs_opponent: ClockPaceComparisonOut
    findings: list[str]


class PatternsCoverageOut(BaseModel):
    """Coverage counts for patterns and focus endpoints."""

    requested_last: int
    recent_games_found: int
    analyzed_games: int
    included_games: int
    min_games_recommended: int
    label: str


class BlunderCategoryStatsOut(BaseModel):
    """Weighted blunder category breakdown."""

    category: str
    count: int
    inaccuracies: int
    mistakes: int
    blunders: int
    total_win_pct_lost: float
    avg_win_pct_lost: float


class PhaseErrorStatsOut(BaseModel):
    """Error rate by game phase."""

    phase: str
    moves: int
    inaccuracies: int
    mistakes: int
    blunders: int
    errors: int
    error_rate_pct: float
    total_win_pct_lost: float


class ColorErrorStatsOut(BaseModel):
    """Error rate and score by side color."""

    color: str
    games: int
    wins: int
    losses: int
    draws: int
    moves: int
    errors: int
    error_rate_pct: float
    avg_accuracy: float | None


class OpeningFamilyStatsOut(BaseModel):
    """Error rate and score by opening family."""

    family: str
    eco: str | None
    games: int
    wins: int
    losses: int
    draws: int
    score_pct: float
    moves: int
    errors: int
    inaccuracies: int
    error_rate_pct: float
    total_win_pct_lost: float


class AccuracyTrendPointOut(BaseModel):
    """Single game accuracy point for trend charts."""

    game_id: int
    played_at: str | None
    my_color: str
    result: str | None
    opening_name: str
    accuracy_me: float | None
    errors: int


class RecurringMotifOut(BaseModel):
    """Detected cross-game motif sentence."""

    kind: str
    key: str
    count: int
    games_count: int
    category: str | None
    sentence: str


class PatternsStatsOut(BaseModel):
    """Response payload for GET /api/stats/patterns."""

    coverage: PatternsCoverageOut
    errors_per_game: float
    all_errors_per_game: float
    total_errors: int
    total_inaccuracies: int
    blunder_categories: list[BlunderCategoryStatsOut]
    by_phase: list[PhaseErrorStatsOut]
    by_color: list[ColorErrorStatsOut]
    by_opening: list[OpeningFamilyStatsOut]
    by_clock_bucket: list[ClockBucketOut]
    clock_summary: ClockStatsOut
    accuracy_trend: list[AccuracyTrendPointOut]
    average_accuracy: float | None
    recurring_motifs: list[RecurringMotifOut]


class FocusEvidenceOut(BaseModel):
    """Example move linking to Review."""

    game_id: int
    ply: int
    move_number: int
    color: str
    san: str
    best_san: str | None
    classification: str | None
    blunder_category: str | None
    win_pct_lost: float
    opening_name: str | None
    played_at: str | None
    template_text: str | None


class FocusSecondaryOut(BaseModel):
    """Secondary focus area (time trouble or opening leak)."""

    kind: str
    title: str
    detail: str


class FocusOut(BaseModel):
    """Response payload for GET /api/stats/focus."""

    coverage: PatternsCoverageOut
    primary_category: str | None
    headline: str
    reason: str
    total_win_pct_lost: float
    error_count: int
    secondary: FocusSecondaryOut | None
    evidence: list[FocusEvidenceOut]
    coach_paragraph: str | None


class DrillGenerateOut(BaseModel):
    """Summary returned by POST /api/drills/generate."""

    created: int
    skipped_duplicates: int
    total_drills: int


class DrillCategoryCountOut(BaseModel):
    """Available drill category counts for filter chips."""

    category: str
    total: int
    due: int


class DrillOut(BaseModel):
    """Serialized drill prompt without leaking the solution."""

    id: int
    game_id: int
    ply: int
    move_number: int
    fen: str
    side_to_move: str
    category: str
    box: int
    due_at: str
    attempts: int
    successes: int
    last_result: str | None
    last_time_ms: int | None
    opening_name: str | None
    opponent_username: str | None
    played_at: str | None
    played_san: str | None
    previous_move_uci: str | None
    previous_move_san: str | None


class DrillNextOut(BaseModel):
    """Response payload for GET /api/drills/next."""

    drill: DrillOut | None
    due_count: int
    new_count: int
    total_count: int
    total_all_count: int
    next_due_at: str | None
    categories: list[DrillCategoryCountOut]


class DrillAnswerRequest(BaseModel):
    """Submitted candidate move and elapsed time for a drill."""

    move_uci: str = Field(..., min_length=4, max_length=5)
    time_ms: int = Field(..., ge=0)
    time_limit_ms: int | None = Field(default=None, ge=0)
    evaluations: list[PositionEvalUploadItem] | None = None


class DrillAnswerOut(BaseModel):
    """Grading verdict, best line, Leitner update, and original explanation."""

    drill_id: int
    game_id: int
    ply: int
    move_number: int
    accepted: bool
    within_time: bool
    verdict: str
    played_uci: str
    played_san: str
    played_in_game_san: str | None
    best_uci: str | None
    best_san: str | None
    best_line: list[str]
    win_pct_loss: float
    played_win_pct: float
    best_win_pct: float
    new_box: int
    interval_days: int
    next_due_at: str
    time_ms: int
    category: str
    template_text: str | None
    coach_explanation: MoveCoachOut | None


class OpeningBookDepartureOut(BaseModel):
    """Most frequent ply and move where I exited book theory."""

    ply: int
    move_san: str
    label: str
    count: int


class OpeningOpponentReplyOut(BaseModel):
    """Frequent opponent response in an opening family."""

    ply: int
    san: str
    label: str
    count: int


class OpeningReportRowOut(BaseModel):
    """Single row in GET /api/stats/openings grouped by side and family."""

    side: str
    family: str
    eco: str | None
    games: int
    wins: int
    draws: int
    losses: int
    score_pct: float
    analyzed_games: int
    avg_accuracy: float | None
    avg_eval_ply20_cp: float | None
    common_leave_book: OpeningBookDepartureOut | None
    opponent_replies: list[OpeningOpponentReplyOut]
    matching_course_id: str | None
    matching_family_id: str | None = None


class OpeningsReportOut(BaseModel):
    """Response payload for GET /api/stats/openings."""

    total_games: int
    white: list[OpeningReportRowOut]
    black: list[OpeningReportRowOut]
    best_opening: OpeningReportRowOut | None
    worst_opening: OpeningReportRowOut | None
    summary_lines: list[str]


class OpeningStructureOut(BaseModel):
    """Pawn structure item in an Academy course."""

    name: str
    description: str


class OpeningLineNoteOut(BaseModel):
    """Move annotation in an Academy line."""

    ply: int
    text: str


class OpeningTrapSpecOut(BaseModel):
    """Bait, sucker move, refutation sequence, and tactical strength for a trap line."""

    bait_ply: int
    sucker_ply: int
    refutation_moves: list[str]
    strength: str | None = None


class OpeningLineOut(BaseModel):
    """Detailed Academy line."""

    id: str
    name: str
    kind: str
    moves: list[str]
    notes: list[OpeningLineNoteOut]
    side_to_benefit: str | None = None
    trap: OpeningTrapSpecOut | None = None


class OpeningValidationReportOut(BaseModel):
    """Course validation status report."""

    valid: bool
    checked_lines: int
    errors: list[str]
    checked_at: str | None = None


class OpeningCourseSummaryOut(BaseModel):
    """Summary card entry for GET /api/openings/courses."""

    id: str
    family_id: str | None = None
    title: str
    side: str
    eco: list[str]
    summary: str
    line_count: int
    trap_count: int
    reviewed: bool
    validated: bool


class OpeningCourseOut(BaseModel):
    """Full Academy course payload for GET /api/openings/courses/{id}."""

    id: str
    family_id: str | None = None
    title: str
    side: str
    eco: list[str]
    summary: str
    ideas: list[str]
    plans: list[str]
    structures: list[OpeningStructureOut]
    mistakes_to_avoid: list[str]
    lines: list[OpeningLineOut]
    reviewed: bool
    validated: bool
    validation_report: OpeningValidationReportOut | None = None


class CatalogEntryOut(BaseModel):
    """Ranked ECO family entry inside GET /api/openings/catalog."""

    family_id: str
    name: str
    eco_codes: list[str]
    eco_range: str
    entry_pgn: str
    line_count: int
    first_move_group: str
    chooser: str
    theory: str
    style: str
    level: str
    tags_source: str
    rare: bool
    has_gambit: bool
    has_traps: bool = False
    primer_status: str
    course_status: str
    course_ids: list[str]
    fit_score: float
    relevance: float
    struggle: float
    practicality: float
    preference: float
    reason: str
    role_label: str | None = None
    games_in_family: int
    played_games: int
    faced_games: int
    score_pct: float
    error_rate_pct: float | None = None


class CatalogListResponse(BaseModel):
    """Response payload for GET /api/openings/catalog."""

    items: list[CatalogEntryOut]
    total: int
    rating_band: str
    preferred_style: str
    theory_tolerance: str


class RepertoireSlotOut(BaseModel):
    """Main + backup suggestion pair for one repertoire slot."""

    slot: str
    label: str
    main: CatalogEntryOut | None = None
    backup: CatalogEntryOut | None = None


class SuggestedRepertoireOut(BaseModel):
    """Response payload for GET /api/openings/suggestion."""

    rating_band: str
    preferred_style: str
    theory_tolerance: str
    slots: list[RepertoireSlotOut]


class PrimerTrapOut(BaseModel):
    """Verified trap line inside an AI-drafted catalog primer."""

    name: str
    moves: list[str]
    explanation: str


class CatalogPrimerOut(BaseModel):
    """Primer payload stored on a catalog family."""

    status: str
    primer_status: str
    reviewed: bool
    cached: bool
    message: str | None = None
    provider: str | None = None
    model: str | None = None
    ideas: list[str] = Field(default_factory=list)
    plans: list[str] = Field(default_factory=list)
    structures: list[str] = Field(default_factory=list)
    mistakes: list[str] = Field(default_factory=list)
    traps: list[PrimerTrapOut] = Field(default_factory=list)


class CatalogGameSummaryOut(BaseModel):
    """Compact game row belonging to an opening catalog family."""

    id: int
    played_at: datetime | None = None
    my_color: str | None = None
    opponent_username: str | None = None
    result: str | None = None
    accuracy_me: float | None = None
    opening_name: str | None = None
    analysis_status: str


class CatalogFamilyStatsOut(BaseModel):
    """Aggregated game record split by played vs faced for one family."""

    total_games: int
    played_games: int
    faced_games: int
    wins: int
    draws: int
    losses: int
    score_pct: float
    analyzed_games: int
    error_rate_pct: float | None = None


class CatalogDetailOut(BaseModel):
    """Full catalog entry payload for GET /api/openings/catalog/{family_id}."""

    entry: CatalogEntryOut
    stats: CatalogFamilyStatsOut
    games: list[CatalogGameSummaryOut]
    courses: list[OpeningCourseOut]
    primer: CatalogPrimerOut


class CatalogTreeNodeOut(BaseModel):
    """Single node inside the variation trie."""

    id: str
    ply: int
    san: str
    uci: str
    fen: str
    moves: list[str]
    eco_code: str | None = None
    eco_name: str | None = None
    line_count: int
    children: list["CatalogTreeNodeOut"] = Field(default_factory=list)


class CatalogTreeOut(BaseModel):
    """Variation tree payload for GET /api/openings/catalog/{family_id}/tree."""

    family_id: str
    name: str
    chooser: str
    starting_fen: str
    total_nodes: int
    total_lines: int
    roots: list[CatalogTreeNodeOut]


class PracticeDifficultyOut(BaseModel):
    """Configured engine difficulty profile."""

    id: str
    label: str
    depth: int
    skill_level: int
    uci_elo: int | None = None


class PracticeVariationNoteOut(BaseModel):
    """Guided move note attached to an opening variation."""

    ply: int
    text: str


class PracticeVariationOut(BaseModel):
    """Validated legal variation extracted from the ECO catalog/courses."""

    id: str
    name: str
    eco_code: str | None = None
    moves: list[str]
    pgn: str
    ply_count: int
    final_fen: str
    line_count: int
    source: str
    notes: list[PracticeVariationNoteOut] = Field(default_factory=list)
    leitner_box: int = 0


class PracticeCreateRequest(BaseModel):
    """Configuration payload to start a full-game opening practice session."""

    family_id: str = Field(..., min_length=1)
    variation_mode: str = "specific"
    variation_id: str | None = None
    user_side: str = "white"
    difficulty: str = "club"
    mode: str = "guided"


class PracticeMoveRequest(BaseModel):
    """Submit a user move (SAN or UCI) to an active practice session."""

    move: str = Field(..., min_length=1)
    expected_version: int | None = None


class PracticeDeviationResolveRequest(BaseModel):
    """Resolve an unexpected user move inside the opening sequence."""

    action: str = Field(..., min_length=1)
    expected_version: int | None = None


class PracticeEngineMoveRequest(BaseModel):
    """Request an engine move or submit a browser-computed engine move."""

    expected_version: int | None = None
    browser_move_uci: str | None = None


class PracticeRestartRequest(BaseModel):
    """Restart the practice session, optionally switching variation."""

    variation_id: str | None = None


class PracticeMoveRecordOut(BaseModel):
    """Single ply played inside a practice session."""

    ply: int
    san: str
    uci: str
    fen_before: str
    fen_after: str
    color: str
    source: str
    expected_san: str | None = None
    is_opening_move: bool


class PracticePendingDeviationOut(BaseModel):
    """Details of an active unresolved deviation."""

    ply: int
    played_san: str
    expected_san: str | None = None
    expected_revealed: bool


class PracticeDeviationRecordOut(BaseModel):
    """Recorded opening deviation inside a session."""

    ply: int
    fen_before: str
    played_san: str
    played_uci: str
    expected_san: str
    action: str


class PracticeInaccurateMoveOut(BaseModel):
    """Inaccurate opening move identified by engine analysis."""

    ply: int
    san: str
    classification: str
    win_pct_loss: float
    best_san: str | None = None


class PracticeKeyPositionOut(BaseModel):
    """Notable position highlighted in a practice post-game report."""

    ply: int
    label: str
    fen: str
    note: str


class PracticeReportOut(BaseModel):
    """Honest post-game practice summary."""

    session_id: int
    opening_name: str
    family_id: str
    eco_range: str
    variation_id: str
    variation_name: str
    user_side: str
    difficulty: str
    mode: str
    opening_completed: bool
    opening_total_plies: int
    correct_opening_moves: int
    deviation_count: int
    deviations: list[PracticeDeviationRecordOut] = Field(default_factory=list)
    inaccurate_opening_moves: list[PracticeInaccurateMoveOut] = Field(default_factory=list)
    analysis_available: bool
    result: str | None = None
    termination: str | None = None
    total_plies: int
    key_positions: list[PracticeKeyPositionOut] = Field(default_factory=list)
    areas_for_improvement: list[str] = Field(default_factory=list)


class PracticeSessionOut(BaseModel):
    """Full live or completed practice game session payload."""

    id: int
    family_id: str
    opening_name: str
    eco_range: str
    variation_id: str
    variation_name: str
    opening_moves: list[str] = Field(default_factory=list)
    opening_total_plies: int
    opening_ply_index: int
    opening_completed: bool
    opening_completed_fen: str | None = None
    opening_completed_at_ply: int | None = None
    user_side: str
    difficulty: str
    difficulty_label: str
    mode: str
    status: str
    phase: str
    current_fen: str
    side_to_move: str
    is_user_turn: bool
    engine_turn_pending: bool
    can_claim_draw: bool
    moves: list[PracticeMoveRecordOut] = Field(default_factory=list)
    next_expected_san: str | None = None
    pending_deviation: PracticePendingDeviationOut | None = None
    correct_opening_moves: int
    deviation_count: int
    deviations: list[PracticeDeviationRecordOut] = Field(default_factory=list)
    opening_notes: list[PracticeVariationNoteOut] = Field(default_factory=list)
    result: str | None = None
    termination: str | None = None
    state_version: int
    queue_total: int = 0
    queue_position: int = 0
    has_next_in_queue: bool = False
    report: PracticeReportOut | None = None
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None = None


class PracticeSessionSummaryOut(BaseModel):
    """Compact practice history row."""

    id: int
    family_id: str
    opening_name: str
    eco_range: str
    variation_id: str
    variation_name: str
    user_side: str
    difficulty: str
    mode: str
    status: str
    opening_completed: bool
    correct_opening_moves: int
    deviation_count: int
    result: str | None = None
    termination: str | None = None
    total_plies: int
    created_at: datetime
    finished_at: datetime | None = None


class RecentlyPracticedOut(BaseModel):
    """Recently practiced catalog opening summary."""

    family_id: str
    name: str
    eco_range: str
    last_practiced_at: datetime
    last_variation_name: str
    last_result: str | None = None


class PracticeHistoryOut(BaseModel):
    """Response payload for GET /api/practice/history."""

    sessions: list[PracticeSessionSummaryOut]
    recently_practiced: list[RecentlyPracticedOut]


class PracticeRecommendationOut(BaseModel):
    """Personalized opening recommendation backed by real game history."""

    family_id: str
    name: str
    eco_range: str
    chooser: str
    level: str
    style: str
    theory: str
    line_count: int
    games_in_family: int
    played_games: int
    faced_games: int
    score_pct: float
    error_rate_pct: float | None = None
    practice_sessions_count: int
    reason: str


class PracticeRecommendationsResponse(BaseModel):
    """Response payload for GET /api/practice/recommendations."""

    has_game_history: bool
    recommendations: list[PracticeRecommendationOut]


class OpeningProgressItemOut(BaseModel):
    """Stored spaced-repetition state for an opening line."""

    line_id: str
    due_at: str
    box: int
    attempts: int
    successes: int


class OpeningProgressRequest(BaseModel):
    """Submit drill completion result for an opening line."""

    line_id: str = Field(..., min_length=1)
    correct: bool


class OpeningProgressUpdateOut(BaseModel):
    """Updated Leitner state returned by POST /api/openings/progress."""

    line_id: str
    due_at: str
    box: int
    interval_days: int
    attempts: int
    successes: int
    verdict: str
