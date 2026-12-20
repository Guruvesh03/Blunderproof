# Blunderproof: Architecture

## Pipeline
Fetch the last N qualifying games from the chess.com public API (newest first), or import pasted PGN
-> store game + moves (with clocks) -> background analysis queue -> Stockfish multi-PV per position
(cached by FEN + depth) -> win% and move classification -> fact layer (blunder taxonomy, themes)
-> templated one-liner for every move -> optional LLM explanation (validated, cached) -> API -> React UI.
IMPORT and ANALYSIS are separate steps. Analysis has two stages: (1) an evaluator produces multi-PV
results per position (native Stockfish now; browser WASM later), (2) pure functions turn evals into
classification, facts, templates. Stage 2 must not depend on how stage 1 ran.

## Stack
Backend: Python 3.11+, FastAPI, SQLAlchemy 2 + Alembic, SQLite (DATABASE_URL swappable to Postgres),
python-chess, httpx, pydantic-settings, pytest.
Frontend: React + Vite + TypeScript, react-router, chess.js, react-chessboard, recharts,
@fontsource packages for fonts. Styling: CSS Modules + CSS variables only (no Tailwind, no UI kit).
Engine: Stockfish binary over UCI, path in STOCKFISH_PATH, never committed.
Layout: backend/app/{api,core,db,fetcher,engine,analysis,explain,llm,drills,openings}, backend/tests,
frontend/src/{components,pages,lib,styles}, data/eco, data/openings, scripts, docs/phases.

## Data model
settings(key, value)
games(id, source[chesscom|pgn], external_id UNIQUE, url, played_at, time_class, time_control,
  base_seconds, increment, rated, my_color, my_username, opponent_username, my_rating, opponent_rating,
  result[win|loss|draw], termination, eco, opening_name, pgn, num_plies,
  analysis_status[not_analyzed|queued|running|done|failed], accuracy_me, accuracy_opp, created_at)
moves(id, game_id, ply, san, uci, fen_before, fen_after, color, clock_remaining_ms, time_spent_ms,
  is_book, eval_before_cp, eval_after_cp, mate_before, mate_after, win_pct_before, win_pct_after,
  best_uci, best_san, best_line_json, classification, highlight[null|great|brilliant], missed_win, accuracy, phase, blunder_category,
  facts_json, template_text)
positions(fen, depth, multipv_json, created_at) PRIMARY KEY (fen, depth)
explanations(id, game_id, ply, kind[move|game|ask], provider, model, prompt_version, input_hash UNIQUE,
  text, created_at)
analysis_jobs(id, game_id, depth, status, progress, error, created_at, started_at, finished_at)
llm_usage(date, provider, requests, tokens_in, tokens_out)
drills(id, game_id, ply, fen, side_to_move, solution_json, category, created_at)
drill_reviews(id, drill_id, due_at, box, last_result, last_time_ms, attempts, successes)
opening_progress(line_id, due_at, box, attempts, successes)
eco(code, name, pgn, epd)
openings_catalog(family_id, name, eco_codes_json, eco_range, entry_pgn, line_count,
  first_move_group, chooser, theory, style, level, tags_source, rare, has_gambit,
  primer_status, primer_json, primer_provider, primer_model, updated_at)
openings_catalog_eco(epd, family_id)
practice_sessions(id, family_id, variation_id, variation_name, opening_moves_json,
  variation_queue_json, user_side, difficulty, mode, status, phase, moves_json, current_fen,
  opening_ply_index, opening_completed, opening_completed_fen, opening_completed_at_ply,
  correct_opening_moves, deviation_count, deviations_json, result, termination, state_version,
  report_json, created_at, updated_at, finished_at)

## API (all under /api)
GET /health; GET,PUT /settings; POST /sync {limit?, time_class?}; POST /games/import-pgn {pgn};
GET /games (filters: time_class,color,result,status,limit,offset); GET /games/{id};
GET /games/{id}/review-summary; POST /games/{id}/moves/{ply}/try-again {move_uci};
POST /games/{id}/analyze {quick?}; POST /games/{id}/analysis-upload {depth, positions}; POST /analyze/recent {n}; GET /jobs;
POST /eval {fen, depth?, multipv? (1-3)} (what-if); GET /games/{id}/export.pgn;
POST /moves/{game_id}/{ply}/explain {deep?}; POST /ask {fen, question}; GET /llm/usage;
GET /stats/patterns?last=N; GET /stats/clock?last=N; GET /stats/openings; GET /stats/focus?last=N;
GET /drills/next?category=; POST /drills/generate; POST /drills/{id}/answer {move_uci,time_ms};
GET /openings/courses; GET /openings/courses/{id}; GET,POST /openings/progress;
GET,PUT /openings/preferences; GET /openings/suggestion; GET /openings/catalog;
GET /openings/catalog/{family_id}; GET /openings/catalog/{family_id}/tree;
POST /openings/catalog/{family_id}/primer;
GET /practice/difficulties; GET /practice/openings/{family_id}/variations;
GET /practice/recommendations; GET /practice/history; POST /practice/sessions;
GET /practice/sessions/{id}; POST /practice/sessions/{id}/move;
POST /practice/sessions/{id}/resolve-deviation; POST /practice/sessions/{id}/engine-move;
POST /practice/sessions/{id}/undo; POST /practice/sessions/{id}/restart;
POST /practice/sessions/{id}/resign; POST /practice/sessions/{id}/claim-draw;
POST /practice/sessions/{id}/next-variation.

## Analysis rules
win% (mover's view) = 50 + 50 * (2 / (1 + exp(-0.00368208 * cp)) - 1). Mate scores map to 100 / 0.
loss = win% before - win% after (mover's perspective).
Classification: book (position found in ECO data and still on book) | best (played == engine top move
or loss < 0.5) | excellent (loss < 2) | good (< 5) | inaccuracy (< 10) | mistake (< 20) | blunder (>= 20).
Highlights (stored in `moves.highlight`, never altering base classification or accuracy, checked for both sides):
- `great` (`!`): played move equals top engine move, 2nd-best move >= 15 win% worse, mover win% before in [20, 80].
- `brilliant` (`!!`): played move is top move or within 2 win%, win% before <= 80, win% after >= 45, and best line loses >= 2 material over first 3 plies.
missed_win flag: mover win% before >= 80 and after <= 60.
Move accuracy = clamp(103.1668 * exp(-0.04354 * loss) - 3.1669, 0, 100). Game accuracy = mean of a
player's non-book move accuracies.
Phase: opening = plies 1-20; endgame = combined non-pawn material of both sides <= 24
(N=3, B=3, R=5, Q=9); else middlegame.
Defaults: depth 14 (quick 10), multipv 3, threads 2, hash 128 MB.

## Blunder taxonomy (only for MY moves classed inaccuracy or worse; assign the first matching)
time_pressure (clock < 10% of base time) is recorded as a separate flag, not the category.
1 missed_mate  2 hung_piece (my piece left or moved to a square where it can be captured for net gain)
3 ignored_threat (opponent's previous move attacked something of mine and my move did not address it,
and I lost material within 2 plies)  4 missed_capture (best move wins material I did not take)
5 walked_into_tactic (sub-types fork, pin, skewer, discovered attack, detected on the opponent's
best reply)  6 back_rank  7 king_safety  8 other.

## Clock
Parse [%clk] comments. time_control "300" or "180+2" -> base_seconds, increment.
time_spent = previous own clock - current clock + increment.
Clock buckets by fraction of base time remaining: >40%, 20-40%, 10-20%, <10%.

## Explanation tiers
1 every move: deterministic template one-liner. 2 mistakes and worse (mine): LLM detail, batched per
game. 3 critical swings: LLM "what to look for next time". 4 game summary: one LLM call.
LLM input is always structured engine facts, never a bare board. Every move the LLM mentions must be
legal/known in the payload, else the text is rejected and the template is used.

## LLM gateway
OpenAI-compatible providers in an ordered chain, fail fast on errors/429 and move to the next, daily
usage counters in llm_usage, response caching by input_hash, model IDs come from config (never
hardcoded), keys only from environment, never in the frontend.

## Drills
Positions before my mistakes. Answer accepted if the resulting position's win% loss vs the best move
is < 5. Timed (default 10 s) or untimed. Leitner boxes with intervals 0, 1, 3, 7, 14, 30 days.

## Openings
Report from all stored games (no engine needed), deterministic ECO family catalog (`openings_catalog`
with `data/openings/tags.yml`, `overrides.yml`, and `backend/config/openings_scoring.toml` fit scoring),
playable ECO variation trees, hashed per-line spaced repetition, lazy cached AI primers (Stockfish-verified traps),
and Academy courses as JSON in `data/openings/` (`family_id` linked, validated by scripts).
Unvalidated courses are hidden by default.

## Non-goals for v1
Multi-user accounts, browser extension, native mobile app, gamification (no streaks/badges/XP).
