# Phase 7: Patterns Dashboard and Focus

## What was built
- **Cross-Game Patterns Analytics (`backend/app/analysis/patterns.py`)**:
  - `extract_opening_family` normalizes opening variation strings to opening families (`"Sicilian Defense: Najdorf Variation"` -> `"Sicilian Defense"`).
  - `compute_patterns_stats(db, last=...)` aggregates recent analyzed games up to `last` and returns:
    - Coverage metrics (`"X of your last Y games analyzed"`, `min_games_recommended = 8`).
    - Blunder-category breakdown (`blunder_categories`) weighted by `total_win_pct_lost` across inaccuracies, mistakes, and blunders.
    - Error rates per game, by phase (`opening`, `middlegame`, `endgame`), by side color (`white`, `black`), by opening family (`games`, score%, error rate, win% lost), and by clock bucket (reusing `compute_clock_stats` from Phase 5).
    - Chronological `accuracy_trend` points and `average_accuracy`.
    - Cross-game `recurring_motifs` scanning repeated hung piece types, repeated squares, repeated tactic sub-types (`fork`, `pin`, `skewer`, `discovered_attack`), and dominant phase error clusters.
- **Focus Recommendation (`backend/app/analysis/patterns.py`)**:
  - `compute_focus_recommendation(...)` picks the blunder category with the largest total win% lost, adds a material secondary item (time trouble or opening leak when thresholds are met), and selects up to 3 highest-impact evidence moves (`game_id`, `ply`, `move_number`, `san`, `best_san`, `win_pct_lost`, `template_text`).
  - Optionally enriches the focus summary with a cached `kind="focus"` LLM paragraph via `LlmGateway`, validating referenced moves against the evidence positions and never failing when unconfigured.
- **API Endpoints (`backend/app/api/stats.py`, `backend/app/api/schemas.py`)**:
  - `GET /api/stats/patterns?last=N` (defaults to `recent_games_limit` from settings).
  - `GET /api/stats/focus?last=N` (defaults to `recent_games_limit` from settings).
- **Tests (`backend/tests/test_patterns_and_focus.py`)**:
  - Synthetic multi-game tests verifying coverage counts (`10 of 12`), weighted blunder categories, opening family grouping, chronological accuracy trend, recurring motif extraction, 3 evidence links, and cached optional LLM focus paragraphs.
- **Frontend Patterns & Review Deep Linking**:
  - Updated `frontend/src/lib/api.ts` with `PatternsStatsResponse`, `FocusResponse`, `api.getPatternsStats`, and `api.getFocus`.
  - Updated `frontend/src/pages/ReviewPage.tsx` to read `?ply=` via `useSearchParams()` and open straight to the linked ply.
  - Updated `frontend/src/pages/PlaceholderPage.tsx` to display the chosen `?category=` when clicking **Train this** before Phase 8 builds Drills.
  - Replaced `frontend/src/pages/PatternsPage.tsx` and `PatternsPage.module.css` with an editorial "Study" layout: window selector (`10`, `20`, `30` games), coverage line and `< 8` games notice, `Fraunces` Focus lead + optional coach paragraph + secondary leak + 3 Review evidence links, **Blunder types** horizontal bars with direct labels and **Train this** links, **By phase** / **By color** tables, **Accuracy trend** (`1.5px` Recharts line + dashed mean line), **Clock** section reusing Phase 5 metrics/tables, **Openings** table, and **Recurring patterns** sentences.
  - Added `@media print` stylesheets across `AppShell.module.css`, `global.css`, and `PatternsPage.module.css` for the **Weekly summary** print view.

## Files
- `backend/app/analysis/patterns.py`
- `backend/app/api/stats.py`, `backend/app/api/schemas.py`
- `backend/tests/test_patterns_and_focus.py`
- `frontend/src/lib/api.ts`
- `frontend/src/pages/PatternsPage.tsx`, `frontend/src/pages/PatternsPage.module.css`
- `frontend/src/pages/ReviewPage.tsx`, `frontend/src/pages/PlaceholderPage.tsx`
- `frontend/src/components/AppShell.module.css`, `frontend/src/styles/global.css`
- `README.md`, `docs/ROADMAP.md`, `docs/phases/phase-07.md`

## How to run
1. Start the backend from `backend/`:
   `.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000`
2. Start the frontend from `frontend/`:
   `npm.cmd run dev`
3. Open `http://127.0.0.1:5173/patterns`.

## How to verify
1. Run backend tests from `backend/`:
   `$env:STOCKFISH_PATH = "D:\Coding Projects\stockfish"; .\.venv\Scripts\python.exe -m pytest -v` (all 64 tests pass).
2. Run frontend build from `frontend/`:
   `npm.cmd run build` (`tsc -b && vite build` passes cleanly).
3. Ensure at least 8-10 recent games are analyzed, then open `/patterns`: confirm the Focus statement, 3 evidence links jumping to `/games/<id>?ply=<ply>`, horizontal blunder-type bars, phase/color/clock/openings tables, Recharts accuracy trend line, and **Train this** links (`/drills?category=<category>`).
4. Click **Weekly summary** in the Patterns header to inspect print preview with the navigation rail hidden.

## Deviations
- `phase-07-patterns` was branched from `main` and fast-forward merged with `phase-06-llm` because earlier phase branches have not yet been merged to `main`.
- Added the window selector with `10`, `20`, and `30` games as specified in Phase 7 (default `20` on the frontend; backend `/api/stats/patterns` and `/api/stats/focus` still default to `recent_games_limit` from settings when `last` is omitted).

## Known issues
- None observed in backend `pytest` or frontend TypeScript/Vite build. Live browser visual layout check on 1440x900 and 390x844 can be run manually once games are synced and analyzed.

## What the next phase must know
- **Train this** links on `/patterns` already route to `/drills?category=<category>`, where `<category>` matches the taxonomy keys in `blunder_category` (`hung_piece`, `ignored_threat`, `missed_capture`, `walked_into_tactic`, `back_rank`, `king_safety`, `missed_mate`, `other`).
- Phase 8 Drills can read the `category` query parameter on `/drills` to pass directly into `GET /api/drills/next?category=`.
