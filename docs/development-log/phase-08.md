# Phase 8: Drills (Find the Move, Timed Practice, Spaced Repetition)

## What was built
- **Drill Service & Leitner Spaced Repetition (`backend/app/drills/service.py`)**:
  - `generate_drills(db)`: extracts drills from MY analyzed mistakes, blunders, and missed wins (`fen_before`, `side_to_move`, `solution_json` with best move + cached multi-PV/line, and taxonomy `category`), deduplicated by `fen`, creating initial `drill_reviews` rows at `box = 0`.
  - `get_next_drill(db, category=..., exclude_ids=...)`: serves overdue/due attempted drills (`due_at <= now` and `attempts > 0`) first, falling back to unattempted new drills (`attempts == 0`), filtered optionally by `category`, alongside `due_count`, `new_count`, `total_count`, `next_due_at`, and per-category breakdown counts.
  - `submit_drill_answer(db, evaluator, ...)`: validates move legality with `python-chess`, evaluates the resulting position at depth `12` via `evaluate_with_cache`, accepts moves whose win% loss against the best move is `< 5.0`, applies Leitner intervals `(0, 1, 3, 7, 14, 30)` days (`correct` fast -> `box + 1` capped at `5`; `slow` -> stay in current `box`; `wrong` -> back to `box = 1`), and returns verdict, best line, original `template_text`, `coach_explanation`, and source `game_id`/`ply`.
- **Drills API, Settings & CLI (`backend/app/api/drills.py`, `settings_store.py`, `cli.py`, `schemas.py`)**:
  - Endpoints: `POST /api/drills/generate`, `GET /api/drills/next?category=`, `POST /api/drills/{id}/answer`.
  - Added configurable `drill_time_seconds` setting (default `10`, `0` = untimed) in `GET/PUT /api/settings` and `SettingsPage`.
  - Added `python -m app.cli generate-drills`.
- **Backend Tests (`backend/tests/test_drills.py`)**:
  - Tests Leitner interval transitions (`correct`, `slow`, `wrong`, box cap at 5), drill generation deduplication and missed-win inclusion, due-first queue ordering and `?category=` filtering, illegal-move `400` rejection, depth-12 `positions` caching, `< 5` win% loss tolerance, untimed mode, and coach/template payload return.
- **Drills Page & Review "Find the Move" (`frontend/src/pages/DrillsPage.tsx`, `ReviewPage.tsx`, `App.tsx`)**:
  - Replaced the Drills placeholder route with `DrillsPage`: sessions of up to 15 due drills, legal-only interactive board, thin countdown bar (configurable seconds + untimed toggle), plain-text category filter chips synced with `?category=`, static **Before you move** 3-question habit card, calm verdict & playable engine best-line replay, link back to `/games/:id?ply=:ply`, and session summary (accuracy, median time, missed categories; no streaks/XP/confetti).
  - Added **Find the move** mode on `ReviewPage` (toolbar toggle + **Find a better move** button on my mistakes/blunders/missed wins): hides the best move arrow, classification reveal, and explanation behind trying a candidate move from `fen_before` or clicking **Reveal solution**.

## Files
- `backend/app/drills/__init__.py`, `backend/app/drills/service.py`
- `backend/app/api/drills.py`, `backend/app/api/__init__.py`, `backend/app/api/schemas.py`, `backend/app/api/settings.py`
- `backend/app/core/settings_store.py`, `backend/app/cli.py`
- `backend/tests/test_drills.py`, `backend/tests/test_api_and_cli.py`
- `frontend/src/App.tsx`, `frontend/src/lib/api.ts`, `frontend/src/components/ChessBoardView.tsx`
- `frontend/src/pages/DrillsPage.tsx`, `frontend/src/pages/DrillsPage.module.css`
- `frontend/src/pages/ReviewPage.tsx`, `frontend/src/pages/ReviewPage.module.css`, `frontend/src/pages/SettingsPage.tsx`
- `README.md`, `docs/ROADMAP.md`, `docs/phases/phase-08.md`

## How to run
1. Start backend from `backend/`: `.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000`
2. Start frontend from `frontend/`: `npm.cmd run dev`
3. Open `http://127.0.0.1:5173/drills`.

## How to verify
1. Run backend tests from `backend/`: `$env:STOCKFISH_PATH = "D:\Coding Projects\stockfish"; .\.venv\Scripts\python.exe -m pytest -v` (all 68 tests pass).
2. Run frontend build from `frontend/`: `npm.cmd run build` (`tsc -b && vite build` passes cleanly).
3. Analyze one or more games, open `/drills`, click **Generate drills**, play candidate moves against the countdown line (or switch to untimed), step through the returned best line, click **Open in Review**, and complete or end a session to view the summary.
4. Open `/games/:id`, enable **Find the move**, step to one of your mistakes/blunders, drag a candidate move from the pre-move board, and click **Reveal solution**.

## Deviations
- `phase-08-drills` was branched from `main` and fast-forward merged with `phase-07-patterns` because earlier phase branches have not yet been merged into `main`.
- Added `drill_time_seconds` (`0`–`300`, default `10`) to `settings` so the timed drill limit in `GET/PUT /api/settings` and `SettingsPage` is persisted cleanly alongside the on-page timed/untimed toggle.

## Known issues
- None observed in backend `pytest` or frontend TypeScript/Vite build.

## What the next phase must know
- `opening_progress(line_id, due_at, box, attempts, successes)` already exists in `app/db/models.py` and Alembic `0001_initial_schema`, and `app/drills/service.py` provides `LEITNER_INTERVAL_DAYS` and `compute_next_leitner_state` that Phase 9 Opening Academy can reuse directly.
- Phase 9 builds `/openings` (`PlaceholderPage` currently renders for `/openings`) alongside `GET /api/stats/openings`, `GET /api/openings/courses`, and `GET/POST /api/openings/progress`.
