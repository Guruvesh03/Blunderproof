# Phase 11: Free-Tier Deployment Mode

## What was built
- **Engine Modes (`ENGINE_MODE=native|browser`) & Browser Analysis Upload**:
  - Updated `backend/app/core/config.py`, `backend/app/main.py`, `backend/app/api/deps.py`, and `backend/app/api/analysis.py`: when `ENGINE_MODE=browser`, the backend skips starting `AnalysisWorker`, uses `BrowserModeEvaluator` so Stockfish is never launched server-side, and rejects `/api/games/{id}/analyze`, `/api/analyze/recent`, and `/api/eval` cleanly with HTTP `400`.
  - Added `POST /api/games/{id}/analysis-upload` (`apply_browser_analysis_upload` in `backend/app/analysis/service.py`) sharing `_populate_moves_from_eval_map`, `_apply_stage2_classification`, `apply_facts_and_templates`, `positions(fen, depth)` caching, and post-analysis `ExplanationWorker` queuing.
  - Extended `POST /api/drills/{id}/answer` (`DrillAnswerRequest.evaluations`) to accept browser-evaluated depth-12 positions cleanly in browser mode.
- **Browser Stockfish WASM Worker (`frontend/src/engine/wasmEngine.ts`, `index.ts`)**:
  - Added `stockfish` (`^19.0.2`) to `frontend/package.json` with a Vite build/dev hook in `frontend/vite.config.ts` copying single-threaded `stockfish-19-lite-single.js`, `stockfish-19-lite-single.wasm`, and GPLv3 `Copying.txt` into `public/stockfish/` and `dist/stockfish/` (keeping binaries out of git).
  - Connected `GamesPage`, `ReviewPage` (game analysis + Explore), and `DrillsPage` through `src/engine/index.ts` when `VITE_ENGINE_MODE=browser`, displaying live position-by-position progress and uploading finished multi-PV evals.
- **Postgres Support & Alembic Compatibility**:
  - Added `psycopg[binary]>=3.2.0` to `backend/pyproject.toml`, normalized `postgres://` and `postgresql://` URIs to `postgresql+psycopg://` in `resolve_database_url()`, enabled `pool_pre_ping=True` on non-SQLite connections in `backend/app/db/session.py`, and verified offline `alembic upgrade head --sql` DDL generation on Postgres dialect.
- **Single-User Auth (`APP_TOKEN`), Rate Limiting, CORS & `VITE_API_BASE_URL`**:
  - Added `backend/app/core/security.py` (`verify_bearer_token`, `InMemoryRateLimiter`) enforced in `backend/app/main.py` across `/api/*` (exempting `/api/health` and `OPTIONS` preflight, returning `401` / `429` with CORS headers preserved).
  - Updated `frontend/src/lib/api.ts`, `AppShell.tsx`, and `ReviewPage.tsx` (`downloadExportPgn`) to honor `VITE_API_BASE_URL`, send `Authorization: Bearer <token>`, prompt once via a hairline modal on `401`, and store the token locally in `localStorage`.
- **Packaging, Security Audit & Deployment Docs**:
  - Added `backend/Dockerfile` (slim Python 3.12 without Stockfish), `.dockerignore`, `.env.production.example`, updated `.env.example`, `scripts/check_secrets.py`, and `docs/DEPLOY.md` (host-agnostic instructions, free-tier checklist, and Stockfish GPLv3 licensing obligations & source links).
- **Tests (`backend/tests/test_deploy_mode.py`)**:
  - Covers Postgres URL normalization, `ALLOWED_ORIGINS` parsing, Alembic Postgres DDL compilation, `APP_TOKEN` auth (`401` / `200` + `/api/health` exemption), rate limiter (`429` + `Retry-After`), browser mode gating, `analysis-upload`, and drill submission in browser mode.

## Files
- `.env.example`, `.env.production.example`, `.gitignore`, `.dockerignore`, `backend/Dockerfile`, `backend/pyproject.toml`
- `backend/app/core/config.py`, `backend/app/core/security.py`, `backend/app/db/session.py`, `backend/app/main.py`
- `backend/app/analysis/service.py`, `backend/app/drills/service.py`, `backend/app/api/analysis.py`, `backend/app/api/deps.py`, `backend/app/api/drills.py`, `backend/app/api/schemas.py`
- `backend/tests/test_deploy_mode.py`
- `frontend/package.json`, `frontend/vite.config.ts`, `frontend/src/vite-env.d.ts`, `frontend/src/lib/api.ts`
- `frontend/src/engine/wasmEngine.ts`, `frontend/src/engine/index.ts`
- `frontend/src/components/AppShell.tsx`, `frontend/src/components/AppShell.module.css`
- `frontend/src/pages/GamesPage.tsx`, `frontend/src/pages/ReviewPage.tsx`, `frontend/src/pages/DrillsPage.tsx`
- `scripts/check_secrets.py`, `docs/DEPLOY.md`, `README.md`, `docs/ROADMAP.md`, `docs/phases/phase-11.md`

## How to run
- **Local mode** (unchanged): `ENGINE_MODE=native` with `STOCKFISH_PATH` in `.env` and `npm.cmd run dev` in `frontend/`.
- **Browser engine dev check**:
  1. Start backend with `ENGINE_MODE=browser` (and optionally `APP_TOKEN=my-token`).
  2. Start frontend with `$env:VITE_ENGINE_MODE = "browser"; npm.cmd run dev`.
  3. Open `http://127.0.0.1:5173/games`, import or select a game, and click **Analyze** to watch browser Stockfish WASM run and upload to `/analysis-upload`.
- See `docs/DEPLOY.md` for full container + static host + Postgres deployment preparation.

## How to verify
1. Run backend tests from `backend/`: `$env:STOCKFISH_PATH = "D:\Coding Projects\stockfish"; .\.venv\Scripts\python.exe -m pytest -v` (all 81 tests pass).
2. Run browser production build from `frontend/`: `$env:VITE_ENGINE_MODE = "browser"; $env:VITE_API_BASE_URL = "https://api.example.com"; npm.cmd run build` and verify `frontend/dist/stockfish/` contains `stockfish-19-lite-single.js`, `stockfish-19-lite-single.wasm`, and `Copying.txt`.
3. Run pre-public secret check from repo root: `.\backend\.venv\Scripts\python.exe scripts/check_secrets.py` (`[PASS]`).

## Deviations
- `phase-11-deploy` was branched from `main` and fast-forward merged with `phase-10-content` because earlier phase branches have not yet been merged into `main`.

## Known issues
- None observed in `pytest`, TypeScript/Vite build, or `scripts/check_secrets.py`.
