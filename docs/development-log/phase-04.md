# Phase 4: Fact Layer, Blunder Taxonomy, Template Explanations, Explore Mode, and PGN Export

## What was built
- **Fact Layer (`backend/app/analysis/facts.py`)**:
  - Pure `python-chess` extraction storing structured facts in `moves.facts_json` for every move: moved/captured pieces, check/checkmate, castling, promotion, trade, opening development, center control delta, material balance before/after/swing, hanging pieces before/after (undefended or capture-for-net-gain), newly attacked pieces from the opponent's previous move, best-move capture/check/3-ply material gain, tactical motifs on the position after the opponent's best reply (forks, pins, skewers, discovered attacks, back-rank weakness, king safety), clock bucket (`>40%`, `20-40%`, `10-20%`, `<10%`), and `time_pressure` flag.
- **Blunder Taxonomy (`backend/app/analysis/taxonomy.py`)**:
  - Implements `docs/ARCHITECTURE.md` priority order for MY moves classed `inaccuracy`, `mistake`, or `blunder`: `missed_mate` -> `hung_piece` -> `ignored_threat` -> `missed_capture` -> `walked_into_tactic` (recording `tactic_subtype`) -> `back_rank` -> `king_safety` -> `other`, with `time_pressure` tracked separately in `facts_json`.
- **Deterministic Templates (`backend/app/analysis/templates.py`)**:
  - Generates a deterministic one-line explanation in `moves.template_text` for every move using `SHA-256(game_id:ply)` to pick among at least 3 phrasing variants per situation. Second person (`You...`) for my moves and `Opponent...` for opponent moves, covering book moves, castling, check, checkmate, trades, captures, development, quiet moves, missed mate, missed win, and concrete error reasons in `DESIGN.md` voice.
- **Pipeline, CLI & Export (`app/analysis/service.py`, `app/cli.py`, `app/api/games.py`)**:
  - Automatically runs facts, taxonomy, and templates at the end of `analyze_game()`.
  - Added `reclassify_game()` and `python -m app.cli reclassify --game <id>` to recompute Stage 2 classifications, facts, taxonomy, and templates without re-running Stockfish.
  - Added `GET /api/games/{id}/export.pgn` exporting valid annotated PGN with `[%eval ...]` and template comments per move.
- **Tests (`backend/tests/test_facts_taxonomy_templates.py`)**:
  - 20 tests including 17 hand-built tactical FEN positions validated against `python-chess` (hanging pieces, knight/queen/pawn forks, absolute/relative pins, skewer, discovered attack, back-rank weakness, missed mate for white/black, ignored threat, missed capture, king safety, clock buckets), template determinism/voice, `reclassify`, and `export.pgn` round-trip parsing.
- **Frontend (`frontend/src/pages/ReviewPage.tsx`, `ChessBoardView.tsx`, `api.ts`)**:
  - Displays `template_text`, `blunder_category` (with tactic sub-type), and `time pressure` in small caps inside the explanation panel.
  - Added **Explore** mode toggle enabling legal-only piece dragging via `chess.js`, debounced + abortable `POST /api/eval` evaluation with live eval bar/best-reply updates, and `"Back to game"` restoration.
  - Added **Export PGN** button downloading `/api/games/{id}/export.pgn`.

## Files
- `backend/app/analysis/facts.py`, `backend/app/analysis/taxonomy.py`, `backend/app/analysis/templates.py`
- `backend/app/analysis/service.py`, `backend/app/api/games.py`, `backend/app/api/schemas.py`, `backend/app/cli.py`
- `backend/tests/test_facts_taxonomy_templates.py`
- `frontend/src/lib/api.ts`, `frontend/src/components/ChessBoardView.tsx`, `frontend/src/pages/ReviewPage.tsx`, `frontend/src/pages/ReviewPage.module.css`
- `README.md`, `docs/ROADMAP.md`, `docs/phases/phase-04.md`

## How to run
1. Reclassify an already analyzed game (e.g. Game #1 in `data/chess.db`) from `backend/`:
   `.\.venv\Scripts\python.exe -m app.cli reclassify --game 1`
2. Start backend (`uvicorn app.main:app --reload --port 8000`) and frontend (`npm.cmd run dev` in `frontend/`).

## How to verify
1. From `backend/`, run `.\.venv\Scripts\python.exe -m pytest -v` (all 54 tests pass with `STOCKFISH_PATH` set).
2. From `frontend/`, run `npm.cmd run build` (`tsc -b && vite build` succeeds cleanly).
3. Open `http://127.0.0.1:5173/games/1`:
   - Step through moves and confirm every move displays a concrete template sentence and small-caps category label on inaccuracies/mistakes/blunders.
   - Click **Explore**, drag a legal piece, verify live Stockfish eval and best reply appear, then click **Back to game**.
   - Click **Export PGN** and confirm the downloaded `.pgn` file contains `[%eval ...]` and template comments and opens cleanly.

## Deviations
- `phase-04-facts` was branched from `main` and fast-forward merged with `phase-03-ui` because Phases 1–3 have not yet been merged into `main`.

## Known issues
- None observed in tests or build; live Chrome DevTools visual check of Explore drag-and-drop remains unverified in this session because Chrome remote debugging was not active.

## What the next phase must know
- Every move's `facts_json` already stores `clock_bucket` (`>40%`, `20-40%`, `10-20%`, `<10%`) and `time_pressure` (`bool`), and `moves` stores `clock_remaining_ms` and `time_spent_ms` for Phase 5 clock and time-trouble analytics.
- `blunder_category` and `facts_json` (`tactic_subtype`) are indexed-ready data for Phase 7 pattern aggregation.
