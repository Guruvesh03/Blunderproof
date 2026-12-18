# Phase 12: Stabilization and cleanup

## What was built

- **Frontend lockfile & clean CI install**: Generated `frontend/package-lock.json` (`npm install --package-lock-only`) and verified clean installation + TypeScript/Vite build via `npm ci && npm run build`.
- **Automatic `.env` Stockfish discovery in tests**: Updated `backend/tests/conftest.py` (`_load_dotenv_stockfish_path`) to load `STOCKFISH_PATH` from repo `.env` when `STOCKFISH_PATH` is not already present in `os.environ`, and updated `backend/tests/test_stockfish_integration.py` (`_STOCKFISH_EXISTS`) to run locally when the binary exists on disk while skipping cleanly in CI when unset or missing.
- **Dead code removal**: Deleted unused `frontend/src/pages/PlaceholderPage.tsx` and `frontend/src/pages/PlaceholderPage.module.css`.
- **Committed ECO TSVs, startup auto-load & `rebook` CLI**: Downloaded the five Lichess CC0 ECO TSV files (`data/eco/a.tsv`–`e.tsv`), wired `ensure_eco_loaded` (`backend/app/openings/eco.py`) into FastAPI startup (`backend/app/main.py`) so the `eco` table auto-populates when empty, and added `rebook_games` + `python -m app.cli rebook --all` (`--game <id>`) to recompute `game.eco`, `game.opening_name`, `move.is_book`, and (for analyzed moves) classifications/accuracies/templates without re-running Stockfish. Added unit test coverage in `backend/tests/test_analysis_and_queue.py`.
- **Honest trap strength validation**: Added `TrapSpec.strength: Literal["forced", "practical"] | None` (`backend/app/openings/schema.py`, `backend/app/api/schemas.py`, `frontend/src/lib/api.ts`), updated `backend/app/openings/pipeline.py` to classify traps as `"forced"` (sucker reply win% loss `>= 15`), `"practical"` (`8 <= loss < 15`), or failing (`< 8`), and surfaced `"practical trap: works against inaccurate play, not forced"` / `"forced trap"` on `OpeningsPage.tsx`. Re-ran `scripts/validate_courses.py --all --depth 12` against local Stockfish: both `fried-liver-attack-both-sides.json` and `italian-giuoco-piano-basics.json` passed cleanly (`validated: true`) with real engine outputs preserved untouched.
- **Route & WASM code-splitting**: Converted all six routes in `frontend/src/App.tsx` to `React.lazy` with `<Suspense>`, and updated `frontend/src/engine/index.ts` so `./wasmEngine` is dynamically imported only when `ENGINE_MODE === "browser"`.
- **One-command dev launcher & CI workflow**: Added `scripts/dev.py` (launches backend `uvicorn` on `:8000` and Vite on `:5173` cleanly across Windows/POSIX) and `.github/workflows/ci.yml` (runs `pytest -q` with Stockfish skipped and `npm ci && npm run build` on pushes and PRs).
- **Documentation & screenshots slot**: Ticked Phase A and added Phase 12 in `docs/ROADMAP.md`, documented `POST /api/games/{id}/analysis-upload` in `docs/ARCHITECTURE.md`, updated `docs/CONTENT.md` with trap `strength` rules, created empty `docs/screenshots/.gitkeep`, and restructured `README.md` with pitch, features, screenshots reference, Windows quick start, `rebook --all`, architecture summary, and GPLv3/MIT/CC0 attribution.

## Bundle size comparison (before vs. after)

- **Before (`phase-11-deploy`)**:
  - `dist/assets/index-BzwtktVX.js`: `905.88 kB` (`266.05 kB` gzip)
  - `dist/assets/index-M1IdRp7r.css`: `52.07 kB` (`9.14 kB` gzip)
- **After (`phase-12-stabilize`)**:
  - `dist/assets/index-KUhRTLXS.js` (entry): `275.02 kB` (`87.71 kB` gzip) — **-69.6% raw (-67.0% gzip)**
  - `dist/assets/index-DBa6ZEHN.css` (entry): `14.79 kB` (`3.25 kB` gzip) — **-71.6% raw (-64.4% gzip)**
  - Lazy route & vendor chunks: `LineChart-D2wKU5hJ.js` (`400.11 kB`), `Icons-B3Y8a8st.js` (`77.20 kB`), `chess-4YJtV_R7.js` (`37.71 kB`), `ReviewPage-Dt1bdliS.js` (`30.38 kB`), `OpeningsPage-CqLAKhNK.js` (`24.96 kB`), `PatternsPage-BQ9VPVve.js` (`18.23 kB`), `DrillsPage-D0xFp1B7.js` (`17.06 kB`), `GamesPage-GjI0ug1c.js` (`14.06 kB`), `SettingsPage-S3gki4kS.js` (`5.92 kB`), `wasmEngine-BntdxXng.js` (`3.35 kB`, dynamically loaded only in `browser` mode).

## Files added or modified

- Added: `.github/workflows/ci.yml`, `data/eco/{a,b,c,d,e}.tsv`, `docs/phases/phase-12.md`, `docs/screenshots/.gitkeep`, `frontend/package-lock.json`, `scripts/dev.py`
- Deleted: `frontend/src/pages/PlaceholderPage.tsx`, `frontend/src/pages/PlaceholderPage.module.css`
- Modified: `README.md`, `backend/app/api/schemas.py`, `backend/app/cli.py`, `backend/app/main.py`, `backend/app/openings/eco.py`, `backend/app/openings/pipeline.py`, `backend/app/openings/schema.py`, `backend/tests/conftest.py`, `backend/tests/test_analysis_and_queue.py`, `backend/tests/test_content_pipeline.py`, `backend/tests/test_stockfish_integration.py`, `data/openings/fried-liver-attack-both-sides.json`, `data/openings/italian-giuoco-piano-basics.json`, `docs/ARCHITECTURE.md`, `docs/CONTENT.md`, `docs/ROADMAP.md`, `frontend/src/App.tsx`, `frontend/src/engine/index.ts`, `frontend/src/lib/api.ts`, `frontend/src/pages/OpeningsPage.tsx`

## How to run

```powershell
.\backend\.venv\Scripts\python.exe scripts/dev.py
```

## How to verify

1. `cd backend; .\.venv\Scripts\python.exe -m pytest -q` (`81 passed`, including Stockfish integration when `.env` sets `STOCKFISH_PATH`).
2. `cd backend; $env:STOCKFISH_PATH = "disabled"; .\.venv\Scripts\python.exe -m pytest -q tests/test_stockfish_integration.py` (`1 skipped`).
3. `cd frontend; npm.cmd ci; npm.cmd run build` (clean install + Vite build passes with `0` TypeScript errors and split route chunks).
4. `.\backend\.venv\Scripts\python.exe scripts/check_secrets.py` (`[PASS]`).

## Deviations and known issues

- PowerShell 5.1 removes an environment variable when assigned `""` (`$env:STOCKFISH_PATH = ""`), which causes `conftest.py` to fall back to `.env`. Setting an explicit empty string in POSIX/CI (`STOCKFISH_PATH: ""`) or setting `$env:STOCKFISH_PATH = "disabled"` in PowerShell skips native engine tests as expected.
- No live browser run was re-executed in Phase 12 (UI styling unchanged from Phase 3–9 verification except lazy route wrapping and trap strength tag text on `OpeningsPage`).

## What the next phase must know

- Phases 0 through 12 are complete on their phase branches (`phase-12-stabilize` ready for review/merge). Native Stockfish vs. browser WASM mode are both clean behind CI and `scripts/check_secrets.py`.
