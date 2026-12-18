# Phase 10: Opening Content Pipeline (Generate and Validate Courses)

## What was built
- **Editable Repertoire Catalog (`data/openings/repertoire.yml`)**:
  - Pre-filled with 15 openings and trap packs across White (`Italian Game`, `London System`, `Queen's Gambit`), Black vs `1.e4` (`Caro-Kann Defense`, `French Defense`, `Sicilian Defense`), Black vs `1.d4` (`Slav Defense`, `Queen's Gambit Declined`), and trap packs (`Fried Liver`, `Legal's Trap`, `Englund Gambit Traps`, `Elephant Trap`, `Lasker Trap`, `Siberian Trap`, `Blackburne Shilling Gambit`), each carrying `id`, `title`, `side`, `eco`, `prefix`, and `notes`.
- **Content Generation & Stockfish Validation Pipeline (`backend/app/openings/pipeline.py`, `scripts/generate_course.py`, `scripts/validate_courses.py`)**:
  - `scripts/generate_course.py` (`--only <id>`, `--all`, `--sleep`, `--force`): pulls matching canonical lines from `eco` (or `data/eco/*.tsv`), prompts the Phase 6 `LlmGateway` for strict `OpeningCourse` JSON (ideas, plans, structures, main/variation/deviation/trap lines with per-move notes, mistakes to avoid), caches raw completions in git-ignored `data/openings/_raw/<id>.json`, sleeps between network calls, and resumes safely after failures or quota limits while keeping `reviewed: false` and `validated: false`.
  - `scripts/validate_courses.py` (`--only <id>`, `--all`, `--depth`): validates `(a)` Pydantic schema, `(b)` sequential SAN legality in `python-chess`, `(c)` move note ply bounds, `(d)` Stockfish trap checks (`sucker_ply` loses `>= 15` win% vs best reply and `refutation_moves` retain `>= 60` win%), `(e)` main line balance (`40-60` win% at end of line), and `(f)` sets `validated: true` only when all checks pass, persisting failures transparently in `validation_report` without hiding or mutating broken lines.
  - Updated `load_all_courses` in `backend/app/openings/courses.py` so unvalidated drafts with invalid moves never block loading valid published courses when `include_drafts=False`.
- **Admin CLI (`backend/app/cli.py`)**:
  - Added `python -m app.cli review-course <id>` (`mark_course_reviewed`) to set `reviewed: true` after manual review.
- **Documentation & Tests**:
  - Added [docs/CONTENT.md](file:///d:/Coding%20Projects/Blunderproof/docs/CONTENT.md) documenting the end-to-end generation/validation/review workflow and how to add new openings.
  - Added `backend/tests/test_content_pipeline.py` testing `repertoire.yml`, ECO extraction, `_raw/` resume caching across a `429` error, Stockfish-backed validation pass/fail + `validation_report` persistence, draft hiding in `/api/openings/courses`, and `review-course`.

## Files
- `.gitignore`, `backend/pyproject.toml`
- `data/openings/repertoire.yml`
- `backend/app/openings/pipeline.py`, `backend/app/openings/courses.py`, `backend/app/cli.py`
- `scripts/generate_course.py`, `scripts/validate_courses.py`
- `backend/tests/test_content_pipeline.py`
- `docs/CONTENT.md`, `README.md`, `docs/ROADMAP.md`, `docs/phases/phase-10.md`

## How to run
From repository root:
1. Generate one draft course (requires configured LLM key in `.env` + `backend/config/providers.toml`):
   `.\backend\.venv\Scripts\python.exe scripts/generate_course.py --only london-system`
   (or `--all --sleep 2.0` to process all entries in `repertoire.yml`, resuming automatically from `data/openings/_raw/`).
2. Validate with Stockfish (`STOCKFISH_PATH` in `.env`):
   `.\backend\.venv\Scripts\python.exe scripts/validate_courses.py --only london-system`
3. After reviewing the course in `/openings`, mark it reviewed from `backend/`:
   `.\.venv\Scripts\python.exe -m app.cli review-course london-system`

## How to verify
1. Run backend tests from `backend/`:
   `$env:STOCKFISH_PATH = "D:\Coding Projects\stockfish"; .\.venv\Scripts\python.exe -m pytest -v` (all 77 tests pass).
2. Run `.\backend\.venv\Scripts\python.exe scripts/validate_courses.py --only italian-giuoco-piano-basics --depth 12` and confirm `[PASS]` output with Stockfish.
3. Run frontend build from `frontend/`: `npm.cmd run build`.

## Deviations
- `phase-10-content` was branched from `main` and fast-forward merged with `phase-09-openings` because earlier phase branches have not yet been merged into `main`.
- Added `pyyaml>=6.0` to `backend/pyproject.toml` (already installed in `.venv` via Uvicorn dependencies) to parse `data/openings/repertoire.yml`.

## Known issues
- Live `scripts/validate_courses.py` runs accurately reflect Stockfish tactical evaluations: during a live check, an LLM-generated `london-system` trap failed Stockfish validation (`0.2%` loss + illegal `Bxf3`) and remained hidden (`validated: false`), and `fried-liver-attack-both-sides` (`5...Nxd5`) measured `11.5` win% loss at depth 12 vs the `15%` trap threshold; per Phase 10 policy, failures are reported rather than suppressed or silently altered, and temporary draft outputs were kept out of git.

## What the next phase must know
- Phase 11 (Free-tier deployment mode) will run in environments without native Stockfish on the backend server; note that `scripts/generate_course.py` and `scripts/validate_courses.py` are offline/dev content tooling generating static JSON files in `data/openings/`, so the Academy itself requires no runtime engine.
