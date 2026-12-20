# Phase 9: Openings Report and Academy

## What was built
- **Openings Repertoire Report (`backend/app/openings/report.py`, `app/api/stats.py`)**:
  - `GET /api/stats/openings` computes statistics across all stored games grouped by player color (`white` / `black`) and opening family (`extract_opening_family`): game count, W-D-L, score%, average accuracy and average my-perspective centipawn evaluation at ply 20 (for analyzed games), most common ply & move where the player exited book, top opponent responses in the opening, plain-language best/worst reading lines, and matched Academy course links.
- **Course JSON Schema & Legality Validator (`backend/app/openings/schema.py`, `courses.py`)**:
  - Pydantic schema + `export_course_json_schema()` covering `id`, `title`, `side`, `eco`, `summary`, `ideas`, `plans`, `structures`, `mistakes_to_avoid`, `lines` (`main` / `variation` / `deviation` / `trap`, `moves`, `notes`, `side_to_benefit`, `trap{bait_ply, sucker_ply, refutation_moves}`), `reviewed`, `validated`, and `validation_report`.
  - `load_course_file` / `load_all_courses` strictly validate every line move and trap refutation with `python-chess`, rejecting illegal sequences with `CourseLoadError`.
- **Hand-Authored Sample Courses (`data/openings/`)**:
  - `data/openings/italian-giuoco-piano-basics.json`: **Italian Game: Giuoco Piano basics** (`white`, `C50/C53/C54`, `reviewed: false`, `validated: true`) with main line, 2 variations, and Legal's Trap (`6. Nxe5 Bxd1 7. Bxf7+ Ke7 8. Nd5#`).
  - `data/openings/fried-liver-attack-both-sides.json`: **Fried Liver Attack: both sides** (`black`, `C57`, `reviewed: false`, `validated: true`) with the Fried Liver trap (`6. Nxf7`), Polerio Defense (`5...Na5`), and Ulvestad sideline (`5...b5`).
- **Academy & Progress Endpoints (`backend/app/api/openings.py`, `schemas.py`)**:
  - `GET /api/openings/courses` (hides unvalidated courses unless `?drafts=1`), `GET /api/openings/courses/{id}`, `GET /api/openings/progress`, and `POST /api/openings/progress` using `compute_next_leitner_state` intervals `(0, 1, 3, 7, 14, 30)` days.
- **Tests (`backend/tests/test_openings.py`)**:
  - Verifies both sample courses load with `reviewed=false` and pass `python-chess` legality across every move and refutation, loader rejection on illegal SAN, `?drafts=1` filtering, Leitner progress scheduling, and `/api/stats/openings` grouping + matching course IDs.
- **Openings & Academy UI (`frontend/src/pages/OpeningsPage.tsx`, `OpeningsPage.module.css`, `App.tsx`, `api.ts`)**:
  - Added `/openings` with **Your openings** (White & Black tables, plain-language best/worst reading, book exit move, opponent replies, and deep links into matching Academy courses) and **Academy** (side-grouped index with quiet `unreviewed` indicator when `reviewed=false`, course overview/ideas/plans/structures/mistakes-to-avoid, **Learn** interactive stepping with move notes, **Variations**, **Traps** with **Spring it** and **Avoid it**, and **Drill** line recall where the app plays among known opponent continuations and saves per-line spaced repetition).

## Files
- `data/openings/italian-giuoco-piano-basics.json`, `data/openings/fried-liver-attack-both-sides.json`
- `backend/app/openings/schema.py`, `backend/app/openings/courses.py`, `backend/app/openings/report.py`
- `backend/app/api/openings.py`, `backend/app/api/__init__.py`, `backend/app/api/stats.py`, `backend/app/api/schemas.py`
- `backend/tests/test_openings.py`
- `frontend/src/App.tsx`, `frontend/src/lib/api.ts`, `frontend/src/pages/OpeningsPage.tsx`, `frontend/src/pages/OpeningsPage.module.css`
- `README.md`, `docs/ROADMAP.md`, `docs/phases/phase-09.md`

## How to run
1. Start backend from `backend/`: `.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000`
2. Start frontend from `frontend/`: `npm.cmd run dev`
3. Open `http://127.0.0.1:5173/openings`.

## How to verify
1. Run backend tests from `backend/`: `$env:STOCKFISH_PATH = "D:\Coding Projects\stockfish"; .\.venv\Scripts\python.exe -m pytest -v` (all 73 tests pass).
2. Run frontend build from `frontend/`: `npm.cmd run build` (`tsc -b && vite build` passes cleanly).
3. Open `/openings`:
   - In **Your openings**, confirm White and Black tables show scores, eval at ply 20, book exits, opponent replies, and **Open course** links when matching a course.
   - In **Academy**, open both courses (confirm the quiet `unreviewed` indicator appears), step through lines with notes in **Learn**, test **Spring it** and **Avoid it** in **Traps**, and complete a line in **Drill** to update spaced-repetition box state.

## Deviations
- `phase-09-openings` was branched from `main` and fast-forward merged with `phase-08-drills` because earlier phase branches have not yet been merged into `main`.

## Known issues
- None observed in backend `pytest` or frontend TypeScript/Vite build. Note that `book` departure detection in **Your openings** populates once ECO data (`scripts/fetch_eco.py` + `python -m app.cli load-eco`) or analyzed games with `is_book` flags exist in `data/chess.db`.

## What the next phase must know
- `backend/app/openings/schema.py` exports `OpeningCourse`, `validate_course_legality`, and `export_course_json_schema()`, which Phase 10's generation and Stockfish trap-validation scripts can build on directly.
- Sample files currently carry `validated: true, reviewed: false` so they are visible in the Academy with the `unreviewed` indicator.
