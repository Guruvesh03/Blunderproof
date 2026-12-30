export interface HealthResponse {
  status: string;
  database: string;
}

export interface UserSettings {
  username: string;
  recent_games_limit: number;
  time_class: string;
  my_rating_label: string;
  drill_time_seconds: number;
  preferred_style: "none" | "solid" | "balanced" | "sharp";
  theory_tolerance: "low" | "medium" | "high";
  rating_band: "beginner" | "intermediate" | "advanced";
  show_highlights: boolean;
}

export interface SettingsUpdate {
  username?: string;
  recent_games_limit?: number;
  time_class?: string;
  my_rating_label?: string;
  drill_time_seconds?: number;
  preferred_style?: "none" | "solid" | "balanced" | "sharp";
  theory_tolerance?: "low" | "medium" | "high";
  show_highlights?: boolean;
}

export interface OpeningPreferencesResponse {
  preferred_style: "none" | "solid" | "balanced" | "sharp";
  theory_tolerance: "low" | "medium" | "high";
  rating_band: "beginner" | "intermediate" | "advanced";
}

export interface IngestResponse {
  imported: number;
  duplicates: number;
  skipped: number;
  skipped_reasons: Record<string, number>;
  game_ids: number[];
}

export type MoveClassification =
  | "book"
  | "best"
  | "excellent"
  | "good"
  | "inaccuracy"
  | "mistake"
  | "blunder";

export interface MoveRecord {
  id: number;
  ply: number;
  san: string;
  uci: string;
  fen_before: string;
  fen_after: string;
  color: "white" | "black";
  clock_remaining_ms: number | null;
  time_spent_ms: number | null;
  is_book: boolean;
  eval_before_cp: number | null;
  eval_after_cp: number | null;
  mate_before: number | null;
  mate_after: number | null;
  win_pct_before: number | null;
  win_pct_after: number | null;
  best_uci: string | null;
  best_san: string | null;
  best_line_json: string | null;
  classification: MoveClassification | null;
  highlight?: "great" | "brilliant" | null;
  missed_win: boolean;
  accuracy: number | null;
  phase: string | null;
  blunder_category: string | null;
  facts_json: string | null;
  template_text: string | null;
  coach_explanation: MoveCoachNote | null;
}

export interface MoveCoachNote {
  explanation: string;
  lesson: string;
  pattern: string;
  provider: string | null;
  model: string | null;
}

export interface GameSummaryCoach {
  strengths: string[];
  recurring_problems: string[];
  practice_focus: string;
  provider: string | null;
  model: string | null;
}

export interface ExplainMoveResponse {
  source: "coach" | "template";
  explanation: string;
  lesson: string;
  pattern: string;
  provider: string | null;
  model: string | null;
  cached: boolean;
}

export interface AskResponse {
  source: "coach" | "template";
  answer: string;
  provider: string | null;
  model: string | null;
  cached: boolean;
}

export interface ProviderUsage {
  name: string;
  enabled: boolean;
  has_key: boolean;
  model: string;
  ready: boolean;
  daily_request_limit: number;
  requests_today: number;
  tokens_in_today: number;
  tokens_out_today: number;
}

export interface LlmUsageResponse {
  date: string;
  configured: boolean;
  ask_requests_today: number;
  ask_daily_limit: number;
  providers: ProviderUsage[];
}

export interface GameSummary {
  id: number;
  source: string;
  external_id: string | null;
  url: string | null;
  played_at: string | null;
  time_class: string | null;
  time_control: string | null;
  base_seconds: number | null;
  increment: number | null;
  rated: boolean | null;
  my_color: "white" | "black" | null;
  my_username: string | null;
  opponent_username: string | null;
  my_rating: number | null;
  opponent_rating: number | null;
  result: "win" | "loss" | "draw" | null;
  termination: string | null;
  eco: string | null;
  opening_name: string | null;
  num_plies: number;
  analysis_status: "not_analyzed" | "queued" | "running" | "done" | "failed";
  accuracy_me: number | null;
  accuracy_opp: number | null;
  created_at: string;
}

export interface GameListResponse {
  total: number;
  limit: number;
  offset: number;
  items: GameSummary[];
}

export interface ClockSeriesPoint {
  ply: number;
  color: "white" | "black" | null;
  san: string | null;
  phase: string | null;
  clock_remaining_ms: number | null;
  time_spent_ms: number | null;
  white_remaining_ms: number | null;
  black_remaining_ms: number | null;
}

export interface GameClockSummary {
  has_clock_data: boolean;
  base_seconds: number | null;
  increment: number | null;
  first_below_20_ply: number | null;
  first_below_10_ply: number | null;
  spent_over_15pct_in_opening: boolean;
  slow_opening_plies: number[];
  my_avg_time_ms: number | null;
  opp_avg_time_ms: number | null;
  my_avg_time_by_phase_ms: Record<string, number | null>;
  opp_avg_time_by_phase_ms: Record<string, number | null>;
  series: ClockSeriesPoint[];
}

export interface ReviewPlayerSummary {
  color: "white" | "black";
  username: string | null;
  rating: number | null;
  accuracy: number | null;
  counts: Record<string, number>;
  phase_accuracy: {
    opening: number | null;
    middlegame: number | null;
    endgame: number | null;
  };
  total_moves: number;
}

export interface ReviewSwing {
  ply: number;
  move_number: number;
  color: "white" | "black";
  is_mine: boolean;
  san: string;
  label: string;
  classification: MoveClassification | null;
  highlight: "great" | "brilliant" | null;
  win_pct_delta_white: number;
  abs_swing: number;
  eval_before_cp: number | null;
  eval_after_cp: number | null;
  mate_before: number | null;
  mate_after: number | null;
}

export interface ReviewKeyMoment {
  ply: number;
  move_number: number;
  color: "white" | "black";
  owner: "mine" | "opponent";
  san: string;
  label: string;
  classification: MoveClassification | null;
  highlight: "great" | "brilliant" | null;
  missed_win: boolean;
  abs_swing: number;
  reasons: string[];
  best_san: string | null;
}

export interface ReviewSummaryResponse {
  game_id: number;
  analysis_status: string;
  my_color: "white" | "black" | null;
  opening_name: string | null;
  eco: string | null;
  book_ended_ply: number | null;
  total_plies: number;
  me: ReviewPlayerSummary;
  opponent: ReviewPlayerSummary;
  biggest_swings: ReviewSwing[];
  key_moments: ReviewKeyMoment[];
}

export interface TryAgainResponse {
  game_id: number;
  ply: number;
  accepted: boolean;
  played_uci: string;
  played_san: string;
  best_uci: string | null;
  best_san: string | null;
  best_line: string[];
  win_pct_loss: number;
  played_win_pct: number;
  best_win_pct: number;
  reason: string;
}

export interface GameDetail extends GameSummary {
  pgn: string;
  moves: MoveRecord[];
  clock_summary: GameClockSummary;
  game_summary: GameSummaryCoach | null;
}

export interface ClockCoverage {
  requested_last: number;
  recent_games_found: number;
  analyzed_games: number;
  included_games: number;
  min_games_recommended: number;
}

export interface ClockBucketRow {
  bucket: string;
  moves: number;
  inaccuracies: number;
  mistakes: number;
  blunders: number;
  errors: number;
  error_rate_pct: number;
}

export interface ClockPhaseRow {
  phase: string;
  my_moves: number;
  my_avg_time_ms: number | null;
  opp_moves: number;
  opp_avg_time_ms: number | null;
}

export interface ClockStatsResponse {
  coverage: ClockCoverage;
  buckets: ClockBucketRow[];
  by_phase: ClockPhaseRow[];
  error_share_under_10pct: {
    errors_total: number;
    errors_under_10pct: number;
    share_pct: number;
  };
  time_trouble_games: number;
  lost_on_time_games: number;
  time_trouble_and_lost_on_time_games: number;
  slow_opening_games: number;
  time_usage_vs_opponent: {
    my_avg_time_ms: number | null;
    opp_avg_time_ms: number | null;
    ratio: number | null;
  };
  findings: string[];
}

export interface PatternsCoverage {
  requested_last: number;
  recent_games_found: number;
  analyzed_games: number;
  included_games: number;
  min_games_recommended: number;
  label: string;
}

export interface BlunderCategoryStatsRow {
  category: string;
  count: number;
  inaccuracies: number;
  mistakes: number;
  blunders: number;
  total_win_pct_lost: number;
  avg_win_pct_lost: number;
}

export interface PhaseErrorStatsRow {
  phase: string;
  moves: number;
  inaccuracies: number;
  mistakes: number;
  blunders: number;
  errors: number;
  error_rate_pct: number;
  total_win_pct_lost: number;
}

export interface ColorErrorStatsRow {
  color: string;
  games: number;
  wins: number;
  losses: number;
  draws: number;
  moves: number;
  errors: number;
  error_rate_pct: number;
  avg_accuracy: number | null;
}

export interface OpeningFamilyStatsRow {
  family: string;
  eco: string | null;
  games: number;
  wins: number;
  losses: number;
  draws: number;
  score_pct: number;
  moves: number;
  errors: number;
  inaccuracies: number;
  error_rate_pct: number;
  total_win_pct_lost: number;
}

export interface AccuracyTrendPoint {
  game_id: number;
  played_at: string | null;
  my_color: string;
  result: string | null;
  opening_name: string;
  accuracy_me: number | null;
  errors: number;
}

export interface RecurringMotif {
  kind: string;
  key: string;
  count: number;
  games_count: number;
  category: string | null;
  sentence: string;
}

export interface PatternsStatsResponse {
  coverage: PatternsCoverage;
  errors_per_game: number;
  all_errors_per_game: number;
  total_errors: number;
  total_inaccuracies: number;
  blunder_categories: BlunderCategoryStatsRow[];
  by_phase: PhaseErrorStatsRow[];
  by_color: ColorErrorStatsRow[];
  by_opening: OpeningFamilyStatsRow[];
  by_clock_bucket: ClockBucketRow[];
  clock_summary: ClockStatsResponse;
  accuracy_trend: AccuracyTrendPoint[];
  average_accuracy: number | null;
  recurring_motifs: RecurringMotif[];
}

export interface FocusEvidence {
  game_id: number;
  ply: number;
  move_number: number;
  color: string;
  san: string;
  best_san: string | null;
  classification: string | null;
  blunder_category: string | null;
  win_pct_lost: number;
  opening_name: string | null;
  played_at: string | null;
  template_text: string | null;
}

export interface FocusSecondary {
  kind: string;
  title: string;
  detail: string;
}

export interface FocusResponse {
  coverage: PatternsCoverage;
  primary_category: string | null;
  headline: string;
  reason: string;
  total_win_pct_lost: number;
  error_count: number;
  secondary: FocusSecondary | null;
  evidence: FocusEvidence[];
  coach_paragraph: string | null;
}

export interface AnalysisJob {
  id: number;
  game_id: number;
  depth: number;
  status: "queued" | "running" | "done" | "failed";
  progress: number;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface AnalyzeRecentResponse {
  queued_count: number;
  jobs: AnalysisJob[];
}

export interface EvalLine {
  move_uci: string;
  cp: number | null;
  mate: number | null;
  pv: string[];
}

export interface EvalResponse {
  fen: string;
  depth: number;
  lines: EvalLine[];
}

export interface GamesFilterParams {
  time_class?: string;
  color?: string;
  result?: string;
  status?: string;
  limit?: number;
  offset?: number;
}

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

const TOKEN_STORAGE_KEY = "blunderproof.app_token";
const API_ROOT =
  ((import.meta.env.VITE_API_BASE_URL as string | undefined) || "").replace(/\/+$/, "") +
  "/api";

type AuthListener = () => void;
const authListeners = new Set<AuthListener>();

export function getStoredAppToken(): string {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY) || "";
  } catch {
    return "";
  }
}

export function setStoredAppToken(token: string): void {
  try {
    const trimmed = token.trim();
    if (trimmed) {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, trimmed);
    } else {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage errors cleanly.
  }
}

export function subscribeAuthRequired(listener: AuthListener): () => void {
  authListeners.add(listener);
  return () => {
    authListeners.delete(listener);
  };
}

function notifyAuthRequired(): void {
  for (const fn of authListeners) {
    fn();
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getStoredAppToken();
  const authHeaders: Record<string, string> = token
    ? { Authorization: `Bearer ${token}` }
    : {};

  const response = await fetch(`${API_ROOT}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...authHeaders,
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  if (response.status === 401) {
    notifyAuthRequired();
  }

  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const body = (await response.json()) as { detail?: string };
      if (body?.detail) {
        detail = body.detail;
      }
    } catch {
      // Fall back to status text.
    }
    throw new ApiError(response.status, detail);
  }

  return (await response.json()) as T;
}

export const api = {
  health(): Promise<HealthResponse> {
    return request<HealthResponse>("/health");
  },

  getSettings(): Promise<UserSettings> {
    return request<UserSettings>("/settings");
  },

  updateSettings(payload: SettingsUpdate): Promise<UserSettings> {
    return request<UserSettings>("/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },

  syncGames(payload?: { limit?: number; time_class?: string }): Promise<IngestResponse> {
    return request<IngestResponse>("/sync", {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    });
  },

  importPgn(payload: { pgn: string; my_username?: string }): Promise<IngestResponse> {
    return request<IngestResponse>("/games/import-pgn", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  listGames(params: GamesFilterParams = {}): Promise<GameListResponse> {
    const search = new URLSearchParams();
    if (params.time_class) search.set("time_class", params.time_class);
    if (params.color) search.set("color", params.color);
    if (params.result) search.set("result", params.result);
    if (params.status) search.set("status", params.status);
    if (params.limit !== undefined) search.set("limit", String(params.limit));
    if (params.offset !== undefined) search.set("offset", String(params.offset));
    const qs = search.toString();
    return request<GameListResponse>(`/games${qs ? `?${qs}` : ""}`);
  },

  getGame(id: number): Promise<GameDetail> {
    return request<GameDetail>(`/games/${id}`);
  },

  getReviewSummary(id: number): Promise<ReviewSummaryResponse> {
    return request<ReviewSummaryResponse>(`/games/${id}/review-summary`);
  },

  tryAgainMove(
    gameId: number,
    ply: number,
    moveUci: string,
    evaluations?: PrecomputedEvalUpload[]
  ): Promise<TryAgainResponse> {
    return request<TryAgainResponse>(`/games/${gameId}/moves/${ply}/try-again`, {
      method: "POST",
      body: JSON.stringify({
        move_uci: moveUci,
        evaluations: evaluations ?? null,
      }),
    });
  },

  analyzeGame(id: number, quick = false): Promise<AnalysisJob> {
    return request<AnalysisJob>(`/games/${id}/analyze`, {
      method: "POST",
      body: JSON.stringify({ quick }),
    });
  },

  analyzeRecent(n: number, quick = false): Promise<AnalyzeRecentResponse> {
    return request<AnalyzeRecentResponse>("/analyze/recent", {
      method: "POST",
      body: JSON.stringify({ n, quick }),
    });
  },

  getJobs(): Promise<AnalysisJob[]> {
    return request<AnalysisJob[]>("/jobs");
  },

  evaluatePosition(
    fen: string,
    depth?: number,
    multipv = 3,
    signal?: AbortSignal
  ): Promise<EvalResponse> {
    return request<EvalResponse>("/eval", {
      method: "POST",
      body: JSON.stringify({ fen, depth, multipv }),
      signal,
    });
  },

  uploadGameAnalysis(
    gameId: number,
    depth: number,
    positions: Array<{ fen: string; lines: EvalLine[] }>
  ): Promise<AnalysisUploadResponse> {
    return request<AnalysisUploadResponse>(`/games/${gameId}/analysis-upload`, {
      method: "POST",
      body: JSON.stringify({ depth, positions }),
    });
  },

  async downloadExportPgn(gameId: number): Promise<void> {
    const token = getStoredAppToken();
    const headers: Record<string, string> = token
      ? { Authorization: `Bearer ${token}` }
      : {};
    const resp = await fetch(`${API_ROOT}/games/${gameId}/export.pgn`, { headers });
    if (resp.status === 401) {
      notifyAuthRequired();
      throw new ApiError(401, "Authentication required.");
    }
    if (!resp.ok) {
      throw new ApiError(resp.status, `Export failed (${resp.status})`);
    }
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `blunderproof-game-${gameId}.pgn`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  },

  getClockStats(last = 25): Promise<ClockStatsResponse> {
    return request<ClockStatsResponse>(`/stats/clock?last=${last}`);
  },

  getPatternsStats(last?: number): Promise<PatternsStatsResponse> {
    const qs = last !== undefined ? `?last=${last}` : "";
    return request<PatternsStatsResponse>(`/stats/patterns${qs}`);
  },

  getFocus(last?: number): Promise<FocusResponse> {
    const qs = last !== undefined ? `?last=${last}` : "";
    return request<FocusResponse>(`/stats/focus${qs}`);
  },

  explainMove(gameId: number, ply: number, deep = false): Promise<ExplainMoveResponse> {
    return request<ExplainMoveResponse>(`/moves/${gameId}/${ply}/explain`, {
      method: "POST",
      body: JSON.stringify({ deep }),
    });
  },

  askPosition(fen: string, question: string): Promise<AskResponse> {
    return request<AskResponse>("/ask", {
      method: "POST",
      body: JSON.stringify({ fen, question }),
    });
  },

  getLlmUsage(): Promise<LlmUsageResponse> {
    return request<LlmUsageResponse>("/llm/usage");
  },

  generateDrills(): Promise<DrillGenerateResponse> {
    return request<DrillGenerateResponse>("/drills/generate", {
      method: "POST",
    });
  },

  getNextDrill(category?: string | null, excludeIds: number[] = []): Promise<DrillNextResponse> {
    const params = new URLSearchParams();
    if (category) params.set("category", category);
    if (excludeIds.length > 0) params.set("exclude", excludeIds.join(","));
    const qs = params.toString();
    return request<DrillNextResponse>(`/drills/next${qs ? `?${qs}` : ""}`);
  },

  answerDrill(drillId: number, payload: DrillAnswerRequest): Promise<DrillAnswerResponse> {
    return request<DrillAnswerResponse>(`/drills/${drillId}/answer`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  getOpeningsReport(): Promise<OpeningsReportResponse> {
    return request<OpeningsReportResponse>("/stats/openings");
  },

  getOpeningCourses(drafts = false): Promise<OpeningCourseSummary[]> {
    return request<OpeningCourseSummary[]>(`/openings/courses${drafts ? "?drafts=1" : ""}`);
  },

  getOpeningCourse(courseId: string): Promise<OpeningCourseDetail> {
    return request<OpeningCourseDetail>(`/openings/courses/${encodeURIComponent(courseId)}`);
  },

  getOpeningProgress(): Promise<OpeningProgressItem[]> {
    return request<OpeningProgressItem[]>("/openings/progress");
  },

  submitOpeningProgress(
    lineId: string,
    correct: boolean
  ): Promise<OpeningProgressUpdateResponse> {
    return request<OpeningProgressUpdateResponse>("/openings/progress", {
      method: "POST",
      body: JSON.stringify({ line_id: lineId, correct }),
    });
  },

  getOpeningsCatalog(params: {
    tab?: string;
    q?: string;
    theory?: string;
    style?: string;
    level?: string;
    in_games?: boolean;
    has_course?: boolean;
    sort?: string;
    limit?: number;
    offset?: number;
  }): Promise<CatalogListResponse> {
    const qs = new URLSearchParams();
    if (params.tab) qs.set("tab", params.tab);
    if (params.q) qs.set("q", params.q);
    if (params.theory) qs.set("theory", params.theory);
    if (params.style) qs.set("style", params.style);
    if (params.level) qs.set("level", params.level);
    if (params.in_games !== undefined) qs.set("in_games", String(params.in_games));
    if (params.has_course !== undefined) qs.set("has_course", String(params.has_course));
    if (params.sort) qs.set("sort", params.sort);
    if (params.limit !== undefined) qs.set("limit", String(params.limit));
    if (params.offset !== undefined) qs.set("offset", String(params.offset));
    const query = qs.toString();
    return request<CatalogListResponse>(`/openings/catalog${query ? `?${query}` : ""}`);
  },

  getOpeningsSuggestion(): Promise<SuggestedRepertoireResponse> {
    return request<SuggestedRepertoireResponse>("/openings/suggestion");
  },

  getCatalogFamilyDetail(familyId: string): Promise<CatalogDetailResponse> {
    return request<CatalogDetailResponse>(
      `/openings/catalog/${encodeURIComponent(familyId)}`
    );
  },

  getCatalogFamilyTree(familyId: string): Promise<CatalogTreeResponse> {
    return request<CatalogTreeResponse>(
      `/openings/catalog/${encodeURIComponent(familyId)}/tree`
    );
  },

  generateCatalogPrimer(
    familyId: string,
    force = false
  ): Promise<CatalogPrimerResponse> {
    return request<CatalogPrimerResponse>(
      `/openings/catalog/${encodeURIComponent(familyId)}/primer${force ? "?force=1" : ""}`,
      { method: "POST" }
    );
  },

  getOpeningPreferences(): Promise<OpeningPreferencesResponse> {
    return request<OpeningPreferencesResponse>("/openings/preferences");
  },

  updateOpeningPreferences(payload: {
    preferred_style?: string;
    theory_tolerance?: string;
  }): Promise<OpeningPreferencesResponse> {
    return request<OpeningPreferencesResponse>("/openings/preferences", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },

  getPracticeDifficulties(): Promise<PracticeDifficulty[]> {
    return request<PracticeDifficulty[]>("/practice/difficulties");
  },

  getPracticeVariations(familyId: string): Promise<PracticeVariation[]> {
    return request<PracticeVariation[]>(
      `/practice/openings/${encodeURIComponent(familyId)}/variations`
    );
  },

  getPracticeRecommendations(limit = 6): Promise<PracticeRecommendationsResponse> {
    return request<PracticeRecommendationsResponse>(
      `/practice/recommendations?limit=${limit}`
    );
  },

  getPracticeHistory(familyId?: string): Promise<PracticeHistoryResponse> {
    const q = familyId ? `?family_id=${encodeURIComponent(familyId)}` : "";
    return request<PracticeHistoryResponse>(`/practice/history${q}`);
  },

  createPracticeSession(payload: PracticeCreatePayload): Promise<PracticeSession> {
    return request<PracticeSession>("/practice/sessions", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  getPracticeSession(sessionId: number, revealExpected = false): Promise<PracticeSession> {
    return request<PracticeSession>(
      `/practice/sessions/${sessionId}${revealExpected ? "?reveal_expected=1" : ""}`
    );
  },

  submitPracticeMove(
    sessionId: number,
    move: string,
    expectedVersion: number
  ): Promise<PracticeSession> {
    return request<PracticeSession>(`/practice/sessions/${sessionId}/move`, {
      method: "POST",
      body: JSON.stringify({ move, expected_version: expectedVersion }),
    });
  },

  resolvePracticeDeviation(
    sessionId: number,
    action: "retry" | "continue_free_play" | "restart",
    expectedVersion: number
  ): Promise<PracticeSession> {
    return request<PracticeSession>(`/practice/sessions/${sessionId}/resolve-deviation`, {
      method: "POST",
      body: JSON.stringify({ action, expected_version: expectedVersion }),
    });
  },

  requestPracticeEngineMove(
    sessionId: number,
    expectedVersion: number,
    browserMoveUci?: string,
    signal?: AbortSignal
  ): Promise<PracticeSession> {
    return request<PracticeSession>(`/practice/sessions/${sessionId}/engine-move`, {
      method: "POST",
      body: JSON.stringify({
        expected_version: expectedVersion,
        browser_move_uci: browserMoveUci ?? null,
      }),
      signal,
    });
  },

  undoPracticeMove(sessionId: number): Promise<PracticeSession> {
    return request<PracticeSession>(`/practice/sessions/${sessionId}/undo`, {
      method: "POST",
    });
  },

  restartPracticeSession(
    sessionId: number,
    variationId?: string
  ): Promise<PracticeSession> {
    return request<PracticeSession>(`/practice/sessions/${sessionId}/restart`, {
      method: "POST",
      body: JSON.stringify({ variation_id: variationId ?? null }),
    });
  },

  resignPracticeSession(sessionId: number): Promise<PracticeSession> {
    return request<PracticeSession>(`/practice/sessions/${sessionId}/resign`, {
      method: "POST",
    });
  },

  claimDrawPracticeSession(sessionId: number): Promise<PracticeSession> {
    return request<PracticeSession>(`/practice/sessions/${sessionId}/claim-draw`, {
      method: "POST",
    });
  },

  nextPracticeVariation(sessionId: number): Promise<PracticeSession> {
    return request<PracticeSession>(`/practice/sessions/${sessionId}/next-variation`, {
      method: "POST",
    });
  },
};

export interface OpeningBookDeparture {
  ply: number;
  move_san: string;
  label: string;
  count: number;
}

export interface OpeningOpponentReply {
  ply: number;
  san: string;
  label: string;
  count: number;
}

export interface OpeningReportRow {
  side: "white" | "black";
  family: string;
  eco: string | null;
  games: number;
  wins: number;
  draws: number;
  losses: number;
  score_pct: number;
  analyzed_games: number;
  avg_accuracy: number | null;
  avg_eval_ply20_cp: number | null;
  common_leave_book: OpeningBookDeparture | null;
  opponent_replies: OpeningOpponentReply[];
  matching_course_id: string | null;
  matching_family_id?: string | null;
}

export interface OpeningsReportResponse {
  total_games: number;
  white: OpeningReportRow[];
  black: OpeningReportRow[];
  best_opening: OpeningReportRow | null;
  worst_opening: OpeningReportRow | null;
  summary_lines: string[];
}

export interface OpeningStructure {
  name: string;
  description: string;
}

export interface OpeningLineNote {
  ply: number;
  text: string;
}

export interface OpeningTrapSpec {
  bait_ply: number;
  sucker_ply: number;
  refutation_moves: string[];
  strength?: "forced" | "practical" | null;
}

export interface OpeningLine {
  id: string;
  name: string;
  kind: "main" | "variation" | "deviation" | "trap";
  moves: string[];
  notes: OpeningLineNote[];
  side_to_benefit: "white" | "black" | null;
  trap: OpeningTrapSpec | null;
}

export interface OpeningValidationReport {
  valid: boolean;
  checked_lines: number;
  errors: string[];
  checked_at: string | null;
}

export interface OpeningCourseSummary {
  id: string;
  family_id?: string | null;
  title: string;
  side: "white" | "black";
  eco: string[];
  summary: string;
  line_count: number;
  trap_count: number;
  reviewed: boolean;
  validated: boolean;
}

export interface OpeningCourseDetail {
  id: string;
  family_id?: string | null;
  title: string;
  side: "white" | "black";
  eco: string[];
  summary: string;
  ideas: string[];
  plans: string[];
  structures: OpeningStructure[];
  mistakes_to_avoid: string[];
  lines: OpeningLine[];
  reviewed: boolean;
  validated: boolean;
  validation_report: OpeningValidationReport | null;
}

export interface CatalogEntry {
  family_id: string;
  name: string;
  eco_codes: string[];
  eco_range: string;
  entry_pgn: string;
  line_count: number;
  first_move_group: "1.e4" | "1.d4" | "1.c4" | "1.Nf3" | "other";
  chooser: "white" | "black";
  theory: "low" | "medium" | "high";
  style: "solid" | "balanced" | "sharp";
  level: "beginner" | "intermediate" | "advanced";
  tags_source: "curated" | "derived";
  rare: boolean;
  has_gambit: boolean;
  has_traps: boolean;
  primer_status: "none" | "draft" | "reviewed";
  course_status: "full_course" | "primer" | "line_only";
  course_ids: string[];
  fit_score: number;
  relevance: number;
  struggle: number;
  practicality: number;
  preference: number;
  reason: string;
  role_label: string | null;
  games_in_family: number;
  played_games: number;
  faced_games: number;
  score_pct: number;
  error_rate_pct: number | null;
}

export interface CatalogListResponse {
  items: CatalogEntry[];
  total: number;
  rating_band: string;
  preferred_style: string;
  theory_tolerance: string;
}

export interface RepertoireSlot {
  slot: "white" | "vs_e4" | "vs_d4" | "vs_other";
  label: string;
  main: CatalogEntry | null;
  backup: CatalogEntry | null;
}

export interface SuggestedRepertoireResponse {
  rating_band: string;
  preferred_style: string;
  theory_tolerance: string;
  slots: RepertoireSlot[];
}

export interface CatalogPrimerTrap {
  name: string;
  moves: string[];
  explanation: string;
}

export interface CatalogPrimerResponse {
  status: string;
  primer_status: string;
  reviewed: boolean;
  cached: boolean;
  message: string | null;
  provider: string | null;
  model: string | null;
  ideas: string[];
  plans: string[];
  structures: string[];
  mistakes: string[];
  traps: CatalogPrimerTrap[];
}

export interface CatalogGameSummary {
  id: number;
  played_at: string | null;
  my_color: "white" | "black" | null;
  opponent_username: string | null;
  result: string | null;
  accuracy_me: number | null;
  opening_name: string | null;
  analysis_status: string;
}

export interface CatalogFamilyStats {
  total_games: number;
  played_games: number;
  faced_games: number;
  wins: number;
  draws: number;
  losses: number;
  score_pct: number;
  analyzed_games: number;
  error_rate_pct: number | null;
}

export interface CatalogDetailResponse {
  entry: CatalogEntry;
  stats: CatalogFamilyStats;
  games: CatalogGameSummary[];
  courses: OpeningCourseDetail[];
  primer: CatalogPrimerResponse;
}

export interface CatalogTreeNode {
  id: string;
  ply: number;
  san: string;
  uci: string;
  fen: string;
  moves: string[];
  eco_code: string | null;
  eco_name: string | null;
  line_count: number;
  children: CatalogTreeNode[];
}

export interface CatalogTreeResponse {
  family_id: string;
  name: string;
  chooser: "white" | "black";
  starting_fen: string;
  total_nodes: number;
  total_lines: number;
  roots: CatalogTreeNode[];
}

export interface PracticeDifficulty {
  id: "beginner" | "casual" | "club" | "strong" | "master";
  label: string;
  depth: number;
  skill_level: number;
  uci_elo: number | null;
}

export interface PracticeVariation {
  id: string;
  name: string;
  eco_code: string | null;
  moves: string[];
  pgn: string;
  ply_count: number;
  final_fen: string;
  line_count: number;
  source: string;
  notes: OpeningLineNote[];
  leitner_box: number;
}

export interface PracticeCreatePayload {
  family_id: string;
  variation_mode: "specific" | "random" | "all";
  variation_id?: string | null;
  user_side: "white" | "black" | "random";
  difficulty: string;
  mode: "guided" | "challenge";
}

export interface PracticeMoveRecord {
  ply: number;
  san: string;
  uci: string;
  fen_before: string;
  fen_after: string;
  color: "white" | "black";
  source: "opening_forced" | "user_opening" | "user_deviation" | "engine" | "user_free";
  expected_san: string | null;
  is_opening_move: boolean;
}

export interface PracticePendingDeviation {
  ply: number;
  played_san: string;
  expected_san: string | null;
  expected_revealed: boolean;
}

export interface PracticeDeviationRecord {
  ply: number;
  fen_before: string;
  played_san: string;
  played_uci: string;
  expected_san: string;
  action: string;
}

export interface PracticeInaccurateMove {
  ply: number;
  san: string;
  classification: string;
  win_pct_loss: number;
  best_san: string | null;
}

export interface PracticeKeyPosition {
  ply: number;
  label: string;
  fen: string;
  note: string;
}

export interface PracticeReport {
  session_id: number;
  opening_name: string;
  family_id: string;
  eco_range: string;
  variation_id: string;
  variation_name: string;
  user_side: "white" | "black";
  difficulty: string;
  mode: "guided" | "challenge";
  opening_completed: boolean;
  opening_total_plies: number;
  correct_opening_moves: number;
  deviation_count: number;
  deviations: PracticeDeviationRecord[];
  inaccurate_opening_moves: PracticeInaccurateMove[];
  analysis_available: boolean;
  result: string | null;
  termination: string | null;
  total_plies: number;
  key_positions: PracticeKeyPosition[];
  areas_for_improvement: string[];
}

export interface PracticeSession {
  id: number;
  family_id: string;
  opening_name: string;
  eco_range: string;
  variation_id: string;
  variation_name: string;
  opening_moves: string[];
  opening_total_plies: number;
  opening_ply_index: number;
  opening_completed: boolean;
  opening_completed_fen: string | null;
  opening_completed_at_ply: number | null;
  user_side: "white" | "black";
  difficulty: string;
  difficulty_label: string;
  mode: "guided" | "challenge";
  status: "in_opening" | "deviated" | "free_play" | "completed";
  phase: "opening" | "engine" | "ended";
  current_fen: string;
  side_to_move: "white" | "black";
  is_user_turn: boolean;
  engine_turn_pending: boolean;
  can_claim_draw: boolean;
  moves: PracticeMoveRecord[];
  next_expected_san: string | null;
  pending_deviation: PracticePendingDeviation | null;
  correct_opening_moves: number;
  deviation_count: number;
  deviations: PracticeDeviationRecord[];
  opening_notes: OpeningLineNote[];
  result: string | null;
  termination: string | null;
  state_version: number;
  queue_total: number;
  queue_position: number;
  has_next_in_queue: boolean;
  report: PracticeReport | null;
  created_at: string;
  updated_at: string;
  finished_at: string | null;
}

export interface PracticeSessionSummary {
  id: number;
  family_id: string;
  opening_name: string;
  eco_range: string;
  variation_id: string;
  variation_name: string;
  user_side: string;
  difficulty: string;
  mode: string;
  status: string;
  opening_completed: boolean;
  correct_opening_moves: number;
  deviation_count: number;
  result: string | null;
  termination: string | null;
  total_plies: number;
  created_at: string;
  finished_at: string | null;
}

export interface RecentlyPracticedEntry {
  family_id: string;
  name: string;
  eco_range: string;
  last_practiced_at: string;
  last_variation_name: string;
  last_result: string | null;
}

export interface PracticeHistoryResponse {
  sessions: PracticeSessionSummary[];
  recently_practiced: RecentlyPracticedEntry[];
}

export interface PracticeRecommendation {
  family_id: string;
  name: string;
  eco_range: string;
  chooser: string;
  level: string;
  style: string;
  theory: string;
  line_count: number;
  games_in_family: number;
  played_games: number;
  faced_games: number;
  score_pct: number;
  error_rate_pct: number | null;
  practice_sessions_count: number;
  reason: string;
}

export interface PracticeRecommendationsResponse {
  has_game_history: boolean;
  recommendations: PracticeRecommendation[];
}

export interface OpeningProgressItem {
  line_id: string;
  due_at: string;
  box: number;
  attempts: number;
  successes: number;
}

export interface OpeningProgressUpdateResponse {
  line_id: string;
  due_at: string;
  box: number;
  interval_days: number;
  attempts: number;
  successes: number;
  verdict: string;
}

export interface DrillGenerateResponse {
  created: number;
  skipped_duplicates: number;
  total_drills: number;
}

export interface DrillCategoryCount {
  category: string;
  total: number;
  due: number;
}

export interface DrillRecord {
  id: number;
  game_id: number;
  ply: number;
  move_number: number;
  fen: string;
  side_to_move: "white" | "black";
  category: string;
  box: number;
  due_at: string;
  attempts: number;
  successes: number;
  last_result: string | null;
  last_time_ms: number | null;
  opening_name: string | null;
  opponent_username: string | null;
  played_at: string | null;
  played_san: string | null;
  previous_move_uci: string | null;
  previous_move_san: string | null;
}

export interface DrillNextResponse {
  drill: DrillRecord | null;
  due_count: number;
  new_count: number;
  total_count: number;
  total_all_count: number;
  next_due_at: string | null;
  categories: DrillCategoryCount[];
}

export interface PrecomputedEvalUpload {
  fen: string;
  depth?: number;
  lines: EvalLine[];
}

export interface AnalysisUploadResponse {
  game_id: number;
  analysis_status: string;
  depth: number;
  positions_cached: number;
  accuracy_me: number | null;
  accuracy_opp: number | null;
}

export interface DrillAnswerRequest {
  move_uci: string;
  time_ms: number;
  time_limit_ms?: number;
  evaluations?: PrecomputedEvalUpload[];
}

export interface DrillAnswerResponse {
  drill_id: number;
  game_id: number;
  ply: number;
  move_number: number;
  accepted: boolean;
  within_time: boolean;
  verdict: "correct" | "slow" | "wrong";
  played_uci: string;
  played_san: string;
  played_in_game_san: string | null;
  best_uci: string | null;
  best_san: string | null;
  best_line: string[];
  win_pct_loss: number;
  played_win_pct: number;
  best_win_pct: number;
  new_box: number;
  interval_days: number;
  next_due_at: string;
  time_ms: number;
  category: string;
  template_text: string | null;
  coach_explanation: MoveCoachNote | null;
}
