# Phase 2: Stockfish Engine, FEN Cache, Move Classification, Analysis Queue, and ECO Data

## What was built
- **ECO downloader & loader (`scripts/fetch_eco.py`, `app/openings/eco.py`)**:
  - `scripts/fetch_eco.py` downloads Lichess `chess-openings` TSV files (`a.tsv` through `e.tsv`, CC0) into `data/eco/`.
  - `python -m app.cli load-eco` parses the TSVs, computes canonical `python-chess` EPDs, and populates the `eco` table.
  - `detect_opening_and_book()` finds the longest matching ECO position in a game and marks moves as `is_book=True` contiguously from ply 1 while each resulting EPD stays in `eco`.
- **Stage 1 Engine Layer (`app/engine/`)**:
  - Abstract `Evaluator.evaluate(fen, depth, multipv) -> list[EvalLine]` interface in `app/engine/base.py`.
  - Thread-safe `StockfishEvaluator` singleton in `app/engine/stockfish.py` using `chess.engine.SimpleEngine.popen_uci` with `RLock`, `ENGINE_THREADS`, `ENGINE_HASH_MB`, terminal checkmate/draw handling, directory or file resolution for `STOCKFISH_PATH`, and clean `lifespan` / `atexit` shutdown.
  - `python -m app.cli doctor` prints Stockfish path, version, threads, hash, and a depth-14 benchmark for the start position and a middlegame position.
- **Position Cache (`app/engine/cache.py`)**:
  - `evaluate_with_cache()` checks `positions(fen, depth)` before calling the engine and persists multi-PV JSON results.
- **Stage 2 Pure Classification (`app/analysis/classify.py`)**:
  - Pure functions with zero engine dependency implementing `docs/ARCHITECTURE.md` formulas: `cp_to_win_pct`, `eval_to_mover_win_pct` (handling White/Black perspectives and mate/checkmate scores), `classify_move` (book, best `<0.5` or engine top move, excellent `<2`, good `<5`, inaccuracy `<10`, mistake `<20`, blunder `>=20`), `is_missed_win`, `compute_move_accuracy`, `compute_game_accuracy` (mean of non-book moves), and `detect_phase`.
- **Analysis Service & Background Queue (`app/analysis/service.py`, `app/analysis/queue.py`)**:
  - `analyze_game()` evaluates ply 1 `fen_before` and every ply's `fen_after` at multi-PV 3, populates all Stage 2 `moves` columns, updates `game.eco`/`opening_name`, computes `accuracy_me`/`accuracy_opp`, and marks `analysis_status = "done"`.
  - `AnalysisWorker` runs a single daemon thread started in FastAPI `lifespan`, resets any interrupted `running` jobs back to `queued` on startup, and tracks per-ply progress in `analysis_jobs`.
  - Endpoints (`app/api/analysis.py`): `POST /api/games/{id}/analyze`, `POST /api/analyze/recent`, `GET /api/jobs`, `POST /api/eval`.
  - CLI (`app/cli.py`): added `load-eco`, `doctor`, and `analyze --game <id>`.
- **Tests**:
  - `test_classify.py`: synthetic eval boundary tests (`0.5 / 2 / 5 / 10 / 20`), mate/checkmate handling, both colors, missed win, accuracy, and phase detection.
  - `test_analysis_and_queue.py`: FEN cache hit verification, ECO loader + book cutoff, worker job recovery, and analysis API endpoints with a deterministic fake evaluator.
  - `test_stockfish_integration.py`: native Stockfish evaluation + Opera Game analysis (automatically skipped unless `STOCKFISH_PATH` is set).

## Files
- `scripts/fetch_eco.py`, `data/eco/.gitkeep`
- `backend/app/openings/__init__.py`, `backend/app/openings/eco.py`
- `backend/app/engine/__init__.py`, `backend/app/engine/base.py`, `backend/app/engine/stockfish.py`, `backend/app/engine/cache.py`
- `backend/app/analysis/__init__.py`, `backend/app/analysis/classify.py`, `backend/app/analysis/service.py`, `backend/app/analysis/queue.py`
- `backend/app/api/analysis.py`, `backend/app/api/__init__.py`, `backend/app/api/deps.py`, `backend/app/api/schemas.py`
- `backend/app/main.py`, `backend/app/cli.py`
- `backend/tests/conftest.py`, `backend/tests/test_classify.py`, `backend/tests/test_analysis_and_queue.py`, `backend/tests/test_stockfish_integration.py`
- `README.md`, `docs/ROADMAP.md`, `docs/phases/phase-02.md`

## How to run
1. Download Stockfish from `https://stockfishchess.org/download/`, unzip it, and set `STOCKFISH_PATH` in `.env`.
2. Download ECO TSV files (requires internet):
   `.\backend\.venv\Scripts\python.exe scripts/fetch_eco.py`
3. From `backend/`:
   - `.\.venv\Scripts\python.exe -m app.cli load-eco`
   - `.\.venv\Scripts\python.exe -m app.cli doctor`
   - `.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000`

### Manual ECO Download (if `scripts/fetch_eco.py` cannot reach GitHub)
Download `a.tsv`, `b.tsv`, `c.tsv`, `d.tsv`, and `e.tsv` from `https://github.com/lichess-org/chess-openings` (CC0 license) and save them into `data/eco/`, then run `python -m app.cli load-eco` from `backend/`.

## How to verify
1. Run `.\.venv\Scripts\python.exe -m pytest -v` (with `STOCKFISH_PATH` unset, integration test skips; with `STOCKFISH_PATH` set, all 34 tests pass).
2. Run `.\.venv\Scripts\python.exe -m app.cli doctor` and verify Stockfish version, threads, hash, and depth-14 timings.
3. Import and analyze the Opera Game:
   - `.\.venv\Scripts\python.exe -m app.cli import-pgn tests/fixtures/opera_game.pgn --username "Paul Morphy"`
   - `.\.venv\Scripts\python.exe -m app.cli analyze --game 1`
4. Start `uvicorn` and verify `/docs` lists `/api/games/{game_id}/analyze`, `/api/analyze/recent`, `/api/jobs`, and `/api/eval`.

## Deviations
- `phase-02-engine` was branched from `main` and fast-forward merged with `phase-01-skeleton` because Phase 1 had not yet been merged into `main`.
- `scripts/fetch_eco.py` failed during Phase 2 execution in this offline/sandboxed environment (`getaddrinfo failed`), so `data/eco/*.tsv` files are not committed yet; manual download instructions are documented above and ECO loading/book detection were verified via temporary TSV fixtures in `pytest`.
- `resolve_stockfish_binary()` accepts either a direct executable path or a directory containing `stockfish*.exe` (such as `D:\Coding Projects\stockfish`).

## Known issues
- Without running `scripts/fetch_eco.py` and `python -m app.cli load-eco` in a networked environment, the `eco` table in `data/chess.db` starts empty, so `is_book` remains `False` for all moves until ECO data is loaded.

## What the next phase must know
- `GET /api/games/{id}` now includes full move analysis fields (`eval_before_cp`, `eval_after_cp`, `mate_before`, `mate_after`, `win_pct_before`, `win_pct_after`, `best_uci`, `best_san`, `best_line_json`, `classification`, `missed_win`, `accuracy`, `phase`, `is_book`), and `eval_before_cp`/`eval_after_cp`/`mate_*` are always from **White's** perspective while `win_pct_before`/`win_pct_after` are from the **mover's** perspective.
- `POST /api/eval` returns multi-PV lines for any FEN and caches them in `positions(fen, depth)`, ready for Phase 3/4 what-if board exploration.
