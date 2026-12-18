# Opening Academy Content Pipeline

Blunderproof treats opening courses as structured, machine-verified JSON files in `data/openings/*.json` rather than unverified prose, linked to ECO catalog families via optional `family_id`. Every generated course passes through schema, legality, and Stockfish evaluation gates before appearing in the Academy.

## ECO Catalog & Primers

- **Seed metadata (`data/openings/tags.yml`, `data/openings/overrides.yml`)**: `python -m app.cli build-catalog` groups the `eco` table by pre-colon family plus notable curated subfamilies (`Two Knights Defense`, `Evans Gambit`, `Smith-Morra Gambit`, `Albin Countergambit`, `Budapest Defense`), detects `chooser` from `entry_pgn` parity + overrides, and writes `openings_catalog` and `openings_catalog_eco`.
- **Scoring weights (`backend/config/openings_scoring.toml`)**: Controls the 0–100 fit model (`relevance 40 + struggle 20 + practicality 25 + preference 15`).
- **Lazy Primers (`POST /api/openings/catalog/{family_id}/primer`)**: Generated on demand through `LlmGateway`, move-legality checked with `python-chess`, and filtered with Stockfish trap verification (`strength` / `>= 8` win% sucker loss and `>= 60` win% trapper refutation); cached as `draft` (`AI draft, unreviewed`).

## Pipeline Overview

1. **Catalog (`data/openings/repertoire.yml`)**
   Lists target openings and trap packs to generate (`id`, `title`, `side`, `eco`, `prefix`, optional `kind` and `notes`).
2. **Generate (`scripts/generate_course.py`)**
   - Reads matching canonical lines from the `eco` database table (or `data/eco/*.tsv` fallback).
   - Calls the Phase 6 `LlmGateway` (`backend/config/providers.toml` + `.env`) requesting strict JSON in the `OpeningCourse` schema.
   - Caches raw model responses in `data/openings/_raw/<id>.json` (git-ignored), pauses between requests (`--sleep`), and resumes safely after quota errors or network interruptions.
   - Writes draft courses to `data/openings/<id>.json` with `reviewed: false` and `validated: false`.
3. **Validate (`scripts/validate_courses.py`)**
   Checks every course JSON against six strict rules without silently editing failing moves:
   - **(a) Schema**: Validates structure with `OpeningCourse`.
   - **(b) Legality**: Replays every line in `python-chess` from the starting position.
   - **(c) Notes**: Verifies every note `ply` points to an existing move in that line.
   - **(d) Traps (Stockfish)**: After the bait move, assigns `strength` from the sucker reply's win% loss relative to the engine's top defense (while verifying the trapping side retains advantage `>= 60` win% after `refutation_moves`): `"forced"` when loss `>= 15` win%, `"practical"` when `8 <= loss < 15` win%, otherwise validation fails. Never alters Stockfish numbers.
   - **(e) Main lines (Stockfish)**: Verifies `kind == "main"` lines end within a balanced `40–60` win% evaluation window.
   - **(f) Report**: Writes `validation_report` with any failures and sets `validated: true` only when zero errors occur; invalid courses remain hidden in `GET /api/openings/courses` unless `?drafts=1` is passed.
4. **Human Review (`python -m app.cli review-course <id>`)**
   All generated courses start with `reviewed: false` and show a quiet `unreviewed` tag in the Academy. After reading and checking a course on disk or in the UI, mark it reviewed from `backend/`:
   ```powershell
   .\.venv\Scripts\python.exe -m app.cli review-course <course-id>
   ```

## Adding a New Opening

1. Add an entry under `courses:` in `data/openings/repertoire.yml`:
   ```yaml
   - id: vienna-gambit
     title: "Vienna Gambit"
     side: white
     eco: ["C25", "C29"]
     prefix: ["e4", "e5", "Nc3", "Nf6", "f4"]
     notes: "Include 3...d5 main line and the 3...exf4 blunder trap."
   ```
2. Generate the draft course from the repository root:
   ```powershell
   .\backend\.venv\Scripts\python.exe scripts/generate_course.py --only vienna-gambit
   ```
   (Use `--all` to generate the full repertoire list, `--sleep 3` to adjust pacing between calls, or `--force` to bypass `data/openings/_raw/`.)
3. Validate against Stockfish (`STOCKFISH_PATH` configured in `.env`):
   ```powershell
   .\backend\.venv\Scripts\python.exe scripts/validate_courses.py --only vienna-gambit
   ```
4. Inspect `data/openings/vienna-gambit.json`. If validation reports line errors, fix the line in JSON or re-run generation with tighter `notes` in `repertoire.yml`, then re-run `validate_courses.py`.
5. Once satisfied in `/openings`, mark it reviewed:
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m app.cli review-course vienna-gambit
   ```
