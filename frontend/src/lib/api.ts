export interface HealthResponse {
  status: string;
  database: string;
}

export interface UserSettings {
  username: string;
  recent_games_limit: number;
  time_class: string;
  my_rating_label: string;
}

export interface SettingsUpdate {
  username?: string;
  recent_games_limit?: number;
  time_class?: string;
  my_rating_label?: string;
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

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });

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

  getClockStats(last = 25): Promise<ClockStatsResponse> {
    return request<ClockStatsResponse>(`/stats/clock?last=${last}`);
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
};
