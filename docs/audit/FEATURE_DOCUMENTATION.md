# Blunderproof — Complete Feature Documentation

## A. Dashboard & Game List (`/games` & `/patterns`)

Blunderproof splits what is typically a home dashboard into two operational views:
- **Games Archive** ([GamesPage.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/pages/GamesPage.tsx)): Lists stored games (`25` per page via `GET /api/games`) with date, opponent + rating, color square (`white`/`black`), result, ECO + opening name, `accuracy_me`, and analysis status dot (`not_analyzed`, `queued`, `running`, `done`, `failed`). Supports filters (`time_class`, `color`, `result`, `status`), Chess.com sync, drag/paste PGN import, single-game **Analyze**, and **Analyze recent N** (`1..200`) with 1.5s live job-progress polling (`GET /api/jobs`).
- **Patterns & Focus Dashboard** ([PatternsPage.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/pages/PatternsPage.tsx)): Windowed over `Last 10 / 20 / 30` games (`GET /api/stats/patterns`, `GET /api/stats/focus`), displaying sample coverage (`"{included} of your last {found} games analyzed"`), primary blunder focus in Fraunces with 3 linked evidence positions (`/games/:id?ply=...`), mean accuracy, mistakes+blunders/game, optional cached LLM coach paragraph, horizontal loss-weighted blunder category bars (`Train this` links to `/drills?category=...`), phase error table, clock trouble & time-by-phase tables, openings breakdown, Recharts accuracy trend chart with average reference line, recurring motifs, and print-styled **Weekly summary** (`window.print()`).

---

## B. Chess Game Import & Synchronization

### Supported Sources & Workflows
1. **Chess.com Public API** ([chesscom.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/fetcher/chesscom.py), [service.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/fetcher/service.py)):
   - Triggered manually via `POST /api/sync` or CLI `python -m app.cli sync`. No automatic scheduled background polling exists.
   - Calls `GET https://api.chess.com/pub/player/{username}/games/archives` with `CHESSCOM_USER_AGENT`, walks monthly URLs in reverse chronological order (`reversed(archives)`), sorts games within each month newest-first (`end_time DESC`), and stops immediately once `limit` qualifying games are seen (default `25`, configurable up to `200`).
   - **Qualification filters**: `rules == "chess"` (`non_standard_rules` skipped), `time_class` matches requested class unless `"all"` (`wrong_time_class` skipped), non-empty PGN (`missing_pgn`), and mainline ply count `>= 8` (`too_short`).
   - **Retries & Errors**: Retries HTTP `429`, `5xx`, and `httpx.RequestError` up to `4` tries with exponential backoff (`0.5 * 2^(attempt-1)`s, honoring `Retry-After` up to 30s). Returns `404` on unknown Chess.com username.
   - **Deduplication**: Loads all existing `Game.external_id` values before fetching; matching URLs increment `duplicates` and are skipped without re-parsing.
2. **PGN Import** ([ingest.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/fetcher/ingest.py)):
   - `POST /api/games/import-pgn` or CLI `python -m app.cli import-pgn <file>`.
   - Parses single or multi-game PGN files via `chess.pgn.read_game()`, builds `Move` rows with `fen_before`, `fen_after`, `san`, `uci`, `[%clk]` `clock_remaining_ms`, and `time_spent_ms = prev_own_clock - curr_clock + increment_ms`.
   - Identifies `my_color` and perspective `result` (`win`/`loss`/`draw`) by case-insensitive comparison against configured `username` (or optional request override `my_username`). Fallback `external_id` for pasted PGNs without `Link`/`Site` URL uses SHA-256 hash of `{Event, Date, White, Black, uci_moves}`.

### Current Import Limitations
- No `new` vs `older` vs `date-range` synchronization parameters or archive cursor checkpoints.
- No asynchronous `import_jobs` table or import progress bar (sync runs synchronously inside the HTTP request).
- Hard `limit` cap of `200` on `SyncRequest.limit` and `SettingsUpdate.recent_games_limit`.
- Current local DB [chess.db](file:///d:/Coding%20Projects/Blunderproof/data/chess.db) holds `51` games (`50` Chess.com + `1` PGN).

---

## C. Chess Game Analysis Engine

Blunderproof enforces strict separation between **Import** and **Two-Stage Analysis** ([analysis/service.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/analysis/service.py), [classify.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/analysis/classify.py)):

1. **Stage 1 (Position Evaluation — Engine-Agnostic)**:
   - Evaluates `fen_before` of ply 1 and `fen_after` of all plies (`multipv=3`, default depth `14`, quick depth `10`).
   - **Native mode (`ENGINE_MODE=native`)**: Singleton `StockfishEvaluator` ([stockfish.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/engine/stockfish.py)) protected by `threading.RLock`, configured via `STOCKFISH_PATH`, `ENGINE_THREADS=2`, `ENGINE_HASH_MB=128`. Background jobs run sequentially on ONE daemon `AnalysisWorker` thread ([queue.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/analysis/queue.py)); interrupted `running` jobs automatically reset to `queued` on startup.
   - **Browser mode (`ENGINE_MODE=browser`)**: Frontend Web Worker ([wasmEngine.ts](file:///d:/Coding%20Projects/Blunderproof/frontend/src/engine/wasmEngine.ts), `stockfish-19-lite-single.wasm`, 32 MB hash, 1 thread) evaluates unique FENs sequentially and posts results to `POST /api/games/{id}/analysis-upload`.
   - **Caching**: Every `(fen, depth)` result is persisted in `positions(fen, depth, multipv_json)` via [cache.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/engine/cache.py) before running Stockfish.
2. **Stage 2 (Pure Deterministic Metrics & Explanations)**:
   - **Win%**: `50 + 50 * (2 / (1 + exp(-0.00368208 * cp)) - 1)` from mover's perspective (`mate > 0` maps to `100`, `< 0` to `0`, `mate == 0` checks side to move).
   - **Classification**: `book` (contiguous prefix matching `eco.epd`) | `best` (`played == engine top` or `loss < 0.5`) | `excellent` (`loss < 2`) | `good` (`< 5`) | `inaccuracy` (`< 10`) | `mistake` (`< 20`) | `blunder` (`>= 20`).
   - **Missed win**: `win_pct_before >= 80` and `win_pct_after <= 60` (non-book).
   - **Move Accuracy**: `clamp(103.1668 * exp(-0.04354 * max(0, loss)) - 3.1669, 0, 100)`; **Game Accuracy**: mean across non-book moves.
   - **Phase**: `endgame` if combined non-pawn material (`N=3, B=3, R=5, Q=9`) `<= 24`; else `opening` if `ply <= 20`; else `middlegame`.
   - **Facts, Taxonomy & Templates**: [facts.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/analysis/facts.py), [taxonomy.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/analysis/taxonomy.py), [templates.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/analysis/templates.py) populate `facts_json`, assign priority-ordered `blunder_category` (`missed_mate`, `hung_piece`, `ignored_threat`, `missed_capture`, `walked_into_tactic` [fork/pin/skewer/discovered_attack], `back_rank`, `king_safety`, `other`), and render deterministic hash-selected one-line explanations (`template_text`).
   - **Review Screen (`/games/:id`)** ([ReviewPage.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/pages/ReviewPage.tsx)): Syncs board, eval bar, White win% Recharts graph, dual-player clock graph, move list, blunder/time-pressure badges, coach notes, **Explore** what-if dragging (`POST /api/eval`), **Find a better move**, **Ask about this position**, and annotated **Export PGN** (`GET /api/games/{id}/export.pgn`).

### Known Analysis Limits
- No queue ETA calculation (`AnalysisJob` stores `progress` fraction `0.0..1.0` and timestamps only).
- `AnalyzeRecentRequest.n` is capped at `le=200`.

---

## D. Personalized Chess Insights & Timed Drills

- **Blunder Patterns & Focus** ([patterns.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/analysis/patterns.py)): Strictly statistical/deterministic over last `N` games (`analysis_status == "done"`): aggregates `total_win_pct_lost` by `blunder_category`, error rates by phase/color/opening family, recurring hung piece types (`>= 2` occurrences), recurring tactic subtypes (`>= 2`), recurring squares (`>= 2` across `>= 2` games), and phase clusters (`>= 45%` share). **Focus selection** picks highest win%-lost category (`top 3` worst examples), plus a secondary item (`time_trouble` if `>= 3` clock games and (`share_under_10 >= 25%` or `>= 1` time loss), else `opening_leak` if `>= 2` games and `<= 40%` score or `>= 10%` error rate). **Note**: There is only a static `min_games_recommended = 8` banner, NOT formal confidence intervals/tiers. Optional 2–3 sentence `coach_paragraph` uses `LlmGateway` cached by hash.
- **Clock & Time-Trouble Analytics** ([clock.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/analysis/clock.py)): Computes per-move time spent, first plies dropping `<20%` and `<10%` base time, slow opening moves (`>15%` base time), error rates across `>40%`, `20-40%`, `10-20%`, `<10%` clock buckets, and plain-text findings (`MIN_GAMES_FOR_CLOCK_STATS = 3`).
- **Timed Drills (`/drills`)** ([drills/service.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/drills/service.py), [DrillsPage.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/pages/DrillsPage.tsx)): Deduplicates drills by `fen` across user `mistake`/`blunder`/`missed_win` plies. `POST /api/drills/{id}/answer` validates legality and evaluates resulting position at `depth=12` (cached): accepts if `win_pct_loss < 5.0`. Updates Leitner box (`[0, 1, 3, 7, 14, 30]` days): correct within time limit -> `box + 1`; correct slow -> stay in box; wrong -> reset to `box 1`. Includes static "Before you move" habit checklist and up-to-15-drill sessions with timed countdown bar (configurable `drill_time_seconds`, default `10s`, `0` = untimed).

---

## E. Opening Analysis (`/openings?tab=report`)

- [report.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/openings/report.py) computes repertoire performance over **all stored games** with `my_color` (engine not required; runs on-the-fly ECO detection via `detect_opening_and_book` if a game has not yet been booked).
- Groups by `(my_color, opening_family)` (`extract_opening_family` splits at first `:` or `,`), calculating W-D-L, score%, mean non-book accuracy, mean my-perspective eval at ply 20 (from analyzed games), most frequent move/ply leaving book, top opponent branching replies (`plies 1..8`), `matching_course_id`, and `matching_family_id`.

---

## F. Openings Academy & Catalog (`/openings`)

- **Data Sources**:
  1. `eco` table (`3,865` rows from CC0 Lichess TSVs `data/eco/a.tsv`..`e.tsv`), auto-loaded at startup if empty.
  2. Curated seed metadata [tags.yml](file:///d:/Coding%20Projects/Blunderproof/data/openings/tags.yml) (`44` seed families + aliases) & chooser exceptions [overrides.yml](file:///d:/Coding%20Projects/Blunderproof/data/openings/overrides.yml).
  3. Scoring weights [openings_scoring.toml](file:///d:/Coding%20Projects/Blunderproof/backend/config/openings_scoring.toml).
  4. Hand-authored / generated course JSONs in `data/openings/*.json` (`italian-giuoco-piano-basics.json`, `fried-liver-attack-both-sides.json`).
- **Catalog Construction** ([catalog.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/openings/catalog.py)): Deterministically groups ALL `3,865` ECO rows into **154 families** in `openings_catalog` + `openings_catalog_eco` (every ECO EPD mapped, longest-line prefix attribution). `chooser` is assigned from the parity of `entry_pgn` (`odd = white`, `even = black`) unless overridden. Untapped families derive defaults (`low` `< 15`, `medium` `15..60`, `high` `> 60` lines; `balanced`; `intermediate`). **Covers 100% of loaded ECO rows.**
- **Fit Scoring Algorithm (0–100)** ([fit.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/openings/fit.py)):
  - **Relevance (`0..40`)**: `40 * min(1, games_in_family / 10)` (splits played vs faced).
  - **Struggle (`0..20`)**: Active when `total_games >= 5`: `score_comp = clamp((0.5 - score_fraction) / 0.3, 0, 1)`; if `analyzed_games >= 5`, blends `0.7 * score_comp + 0.3 * clamp(error_rate / 0.25, 0, 1)`.
  - **Practicality (`0..25`)**: `25 * theory_factor` (`low=1.0, medium=0.6, high=0.25`) `* level_factor` (`0.4` if `entry.level == "advanced"` and user `rating_band == "beginner"`, else `1.0`).
  - **Preference (`0..15`)**: `15 * style_match` (`exact=1.0, adjacent=0.5, opposite=0.0, none=0.6`) `* theory_match` (`<= tolerance -> 1.0`, `+1 -> 0.5`, `+2 -> 0.0`).
  - Generates factual 2-clause reason string, role label (`Learn first`, `Keep playing`, `Good fit, untried`, `Heavy theory`), and 4-slot **Suggested Repertoire** (`white`, `vs_e4`, `vs_d4`, `vs_other`, each with main + backup).
- **Variation Explorer, Primers & Courses**:
  - [tree.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/openings/tree.py): Prefix trie per family with hashed `line_id_hash` keys reusing `opening_progress` Leitner intervals; every node supports **Drill this line** and **Practice game**.
  - [primer.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/openings/primer.py): Lazy cached LLM primer (`draft`, unreviewed) whose traps are dropped unless legal and passing Stockfish bait/refutation checks (`>= 8` win% loss for practical).
  - Full Course trainer (`Learn`, `Variations`, `Traps` with Spring it / Avoid it & `forced`/`practical` strength tags, `Drill`).

---

## G. Opening Practice Engine (`/practice`)

Implemented in [practice/service.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/practice/service.py), [api/practice.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/api/practice.py), [PracticePage.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/pages/PracticePage.tsx), and [PracticeGameView.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/components/PracticeGameView.tsx):

- **Catalog & Configuration**: Reuses `openings_catalog` (`154` families, `4,581` `python-chess`-validated variations extracted from ECO trees + linked validated courses). Configures variation mode (`specific` / `random` / `all` multi-line queue), side (`white` / `black` / `random`), mode (`guided` showing expected SAN + course notes vs `challenge` hiding them), and 5 engine strength levels:
  - `beginner` (`Skill Level=1`, `depth=4`, `0.15s`)
  - `casual` (`UCI_LimitStrength=True`, `UCI_Elo=1350`, `Skill Level=6`, `depth=6`, `0.25s`)
  - `club` (`UCI_LimitStrength=True`, `UCI_Elo=1650`, `Skill Level=12`, `depth=8`, `0.40s`)
  - `strong` (`UCI_LimitStrength=True`, `UCI_Elo=2000`, `Skill Level=16`, `depth=10`, `0.60s`)
  - `master` (`Skill Level=20`, `limit_strength=False`, `depth=14`, `1.00s`)
- **Exact Opening Enforcement & Deviation Recovery**: While `status == "in_opening"`, computer moves are pulled deterministically from `opening_moves[opening_ply_index]` (`source="opening_forced"`), and `/engine-move` explicitly refuses requests with `409 Conflict`. If the user plays a legal move != expected move, `status` becomes `"deviated"`, offering **Retry position**, **Continue free play**, or **Restart variation** (without mutating the chosen variation silently).
- **Transition to Stockfish**: Once `opening_ply_index >= len(opening_moves)`, `opening_completed=True`, `status="free_play"`, `phase="engine"`, preserving exact FEN, castling rights, en passant, move history, and clocks. Frontend invokes `/engine-move` with `state_version` + `AbortController`; backend verifies `state_version` before and after engine search and restores Stockfish full strength (`Skill Level=20`, `UCI_LimitStrength=False`) in `finally:`.
- **Full Rules, Persistence & Reports**: Supports castling, en passant, interactive pawn promotion picker (`Q/R/B/N`), automatic checkmate/stalemate/insufficient-material/5-fold/75-move endings, threefold/50-move draw claims (`_board_from_moves` preserves full repetition stack), resignation, Undo, Restart/Switch variation, and post-game reports evaluating up to `16` user opening moves at depth `10` when Stockfish is available (never fabricating evals when unavailable).

---

## H. Chessboard & Game Management

- **Client-side validation**: `chess.js` enforces legal drag/drop rules before submission in `ReviewPage` (Explore + Find the Move), `DrillsPage`, `OpeningsPage`, `CatalogExplorer`, and `PracticeGameView`.
- **Rendering & Isolation**: [ChessBoardView.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/components/ChessBoardView.tsx) wraps `react-chessboard` with `tokens.css` colors (`--board-light #DADDE3`, `--board-dark #5E7390`, `--board-highlight`), `150ms` piece animation, `10px` IBM Plex Mono coordinates, and swappable [PieceSet.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/components/PieceSet.tsx) (MIT-licensed `defaultPieces`).
- **Authoritative Server Validation**: `python-chess` validates every PGN, drill answer, practice move, variation line, primer move, and LLM-mentioned SAN/UCI token on the backend.

---

## I. AI and Intelligent Features

- **Provider Gateway** ([llm/client.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/llm/client.py), [llm/config.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/llm/config.py)): Ordered TOML list (`providers.toml`), `12.0s` fail-fast timeout, falls forward on HTTP `429`/`>=400`/timeouts/invalid JSON, enforces per-provider `daily_request_limit` in `llm_usage`. Frontend never holds keys or talks directly to LLMs.
- **Usages**:
  1. **Post-analysis coach notes & game summaries** ([explain/queue.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/explain/queue.py), [explain/service.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/explain/service.py)): Batched up to `6` moves + `1` game summary call in background daemon thread, or single-move on demand (`POST /api/moves/{game_id}/{ply}/explain {deep?}`). Cached by SHA-256 `input_hash` (`PROMPT_VERSION = "v1"`).
  2. **Ask Coach** (`POST /api/ask`): Structured position eval (`evaluate_with_cache`) + facts sent to LLM; daily cap `ASK_DAILY_LIMIT=25`; falls back cleanly to deterministic summary if no provider configured or validation fails.
  3. **Focus paragraph** (`GET /api/stats/focus`): Optional cached paragraph.
  4. **Opening Primers** (`POST /api/openings/catalog/{family_id}/primer`): Daily cap `40`; drops unverified traps.
  5. **Course Generator CLI** (`scripts/generate_course.py`): Offline content pipeline.
- **Strict Grounding & Hallucination Rejection** ([validator.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/explain/validator.py)): Regex extracts SAN/UCI mentions; `validate_text_moves` rejects any text containing moves not present in `legal_moves` (before/after) or supplied engine PV lines, retrying once on the next provider before falling back to deterministic templates.

---

## J. User Management & Settings

- **Architecture**: Single-user application (multi-user accounts are an explicit v1 non-goal in [ARCHITECTURE.md](file:///d:/Coding%20Projects/Blunderproof/docs/ARCHITECTURE.md)). No user table, login flow, or per-user data isolation exists.
- **Settings Persistence** ([settings_store.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/core/settings_store.py), [SettingsPage.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/pages/SettingsPage.tsx)): Stored in key-value `settings` table (`username`, `recent_games_limit`, `time_class`, `my_rating_label`, `drill_time_seconds`, `preferred_style`, `theory_tolerance`) with `.env` fallbacks. Theme (`midnight`/`frost`) persists in browser `localStorage`.
- **Optional Single-Token Auth**: When `APP_TOKEN` is set in env, backend middleware requires `Authorization: Bearer <token>` (`secrets.compare_digest`) on all `/api/*` paths except `/api/health`; frontend prompts once and stores token in `localStorage`.
