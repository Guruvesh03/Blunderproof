# Phase 5: Clock and Time-Trouble Analytics

## What was built
- **Per-Game & Aggregate Clock Analytics (`backend/app/analysis/clock.py`)**:
  - `compute_game_clock_analytics(game)`: computes time spent per move for both players, remaining time per ply (`white_remaining_ms`, `black_remaining_ms`) starting from ply `0`, first ply dropping below `20%` and `10%` of base time, average time per move by phase (`opening`, `middlegame`, `endgame`), and whether any single opening move spent `> 15%` of base time.
  - `compute_clock_stats(db, last=N)`: aggregates analyzed timed games among the last `N` stored games (`coverage` counts, blunder+mistake rate by clock bucket `>40%` / `20-40%` / `10-20%` / `<10%`, average time per move by phase vs opponent, share of errors made under 10% clock, games in time trouble and lost on time, overall pace vs opponent, and up to 3 plain-sentence findings).
- **API & Schemas (`backend/app/api/stats.py`, `games.py`, `schemas.py`)**:
  - Added `GET /api/stats/clock?last=N`.
  - Extended `GET /api/games/{id}` (`GameDetail`) with `clock_summary`.
- **Tests (`backend/tests/test_clock_analytics.py`)**:
  - Tests `180+2` increment time-spent math, `<20%` / `<10%` threshold plies, `>15%` opening move detection, aggregate coverage counts, bucket error rates, time-trouble flag losses, findings, and empty-DB behavior.
- **Frontend (`ClockGraph.tsx`, `ReviewPage.tsx`, `PatternsPage.tsx`)**:
  - `ClockGraph` (`frontend/src/components/ClockGraph.tsx`): Recharts 1.5px remaining-time chart for White (solid) and Black (dashed) synced to the `EvalGraph` x-axis and selected-ply marker, with click-to-jump and time-trouble captions.
  - `PatternsPage` (`frontend/src/pages/PatternsPage.tsx`): reachable from the left-rail `Patterns` route with `Clock` and `Blunder taxonomy` underline tabs, `Last N` selector, honest empty state when fewer than 3 timed analyzed games exist, summary stats, 3 plain findings, remaining-clock bucket table, and phase pace table.

## Files
- `backend/app/analysis/clock.py`
- `backend/app/api/stats.py`, `backend/app/api/__init__.py`, `backend/app/api/games.py`, `backend/app/api/schemas.py`
- `backend/tests/test_clock_analytics.py`
- `frontend/src/lib/api.ts`, `frontend/src/components/ClockGraph.tsx`, `frontend/src/components/ClockGraph.module.css`
- `frontend/src/pages/ReviewPage.tsx`, `frontend/src/pages/PatternsPage.tsx`, `frontend/src/pages/PatternsPage.module.css`, `frontend/src/App.tsx`
- `README.md`, `docs/ROADMAP.md`, `docs/phases/phase-05.md`

## How to run
1. Start backend from `backend/`: `.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000`
2. Start frontend from `frontend/`: `npm.cmd run dev`

## How to verify
1. Run `.\.venv\Scripts\python.exe -m pytest -v` in `backend/` (all 57 tests pass with `STOCKFISH_PATH` set).
2. Run `npm.cmd run build` in `frontend/` (`tsc -b && vite build` passes cleanly).
3. Open `http://127.0.0.1:5173/games/1` and verify the remaining-clock chart below the eval graph stays synced to the selected ply and board clocks.
4. Open `http://127.0.0.1:5173/patterns`: with `< 3` timed analyzed games, verify the honest coverage empty state; after analyzing 3+ timed games, verify findings, clock bucket table, and phase table render.

## Deviations
- `phase-05-clock` was branched from `main` and fast-forward merged with `phase-04-facts` because Phases 1–4 have not yet been merged into `main`.

## Known issues
- None observed in backend tests or frontend build.

## What the next phase must know
- `GET /api/stats/clock` lives in `backend/app/api/stats.py`, where Phase 7 can add `/stats/patterns`, `/stats/openings`, and `/stats/focus`.
- `PatternsPage.tsx` already provides the `Patterns` shell and underline tab bar (`Clock` | `Blunder taxonomy`) ready for Phase 7's blunder pattern dashboard.
