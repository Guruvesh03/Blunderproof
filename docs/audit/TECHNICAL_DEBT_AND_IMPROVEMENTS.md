# Blunderproof — Technical Debt, Risks, Verification & Improvements

## 1. Prioritized Findings

### Critical
1. **`backend/Dockerfile` Missing Required Runtime Config/Data Files** ([backend/Dockerfile](file:///d:/Coding%20Projects/Blunderproof/backend/Dockerfile)):
   - *Evidence*: Lines 14–20 copy `providers.example.toml`, `data/eco`, `data/openings/*.json`, and `repertoire.yml`, omitting `backend/config/openings_scoring.toml`, `data/openings/tags.yml`, and `data/openings/overrides.yml`.
   - *Impact*: Calling `/api/openings/catalog`, `/suggestion`, or `/api/practice/recommendations` in the Docker image fails with `FileNotFoundError` in `load_scoring_config()`.
   - *Resolution*: Add `COPY backend/config/openings_scoring.toml ...` and `COPY data/openings/*.yml /app/data/openings/` to `backend/Dockerfile`.

### High
2. **In-Process Workers & Rate Limiter Not Multi-Worker Safe** ([queue.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/analysis/queue.py), [explain/queue.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/explain/queue.py), [security.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/core/security.py)):
   - *Evidence*: `AnalysisWorker`, `ExplanationWorker`, and `InMemoryRateLimiter` store state in local process memory/threads.
   - *Impact*: Deploying with multiple Uvicorn/Gunicorn workers duplicates background jobs or conflicts on SQLite writes, and `InMemoryRateLimiter._buckets` grows unbounded for unique IPs.
   - *Resolution*: Document single-worker constraint (`--workers 1`) for Docker/container deploys, or migrate job claims to DB-level optimistic locking + periodic stale-IP pruning.
3. **Unimplemented Large-Collection Sync (>200 Games) & Queue ETA** ([schemas.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/api/schemas.py), [chesscom.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/fetcher/chesscom.py)):
   - *Evidence*: `SyncRequest.limit` and `AnalyzeRecentRequest.n` cap at `200`; `ChessComFetcher.fetch_recent_games` has no cursor, older/range mode, or async `import_jobs` table.
   - *Impact*: Syncing hundreds/thousands of historical games blocks a single HTTP call or stops at 200; bulk analysis gives per-game `%` progress without queue-wide ETA.
   - *Resolution*: Introduce background `import_jobs` + monthly archive cursor state + rolling ms/position ETA in `AnalysisJob`.
4. **Zero Automated Frontend Component / E2E Tests**:
   - *Evidence*: Only `backend/tests/*.py` (`pytest`) exists; `frontend/package.json` has `dev` and `build` scripts only.
   - *Impact*: Regressions in React hook ordering, drag-and-drop promotion UI, or route state are caught only manually (or by strict `tsc`).
   - *Resolution*: Add Vitest + Testing Library unit tests for `PracticeGameView`, `PracticePage`, `ReviewPage`, and `ChessBoardView`.

### Medium
5. **Per-Request Catalog Scoring & Course Disk Parsing** ([fit.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/openings/fit.py), [api/openings.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/api/openings.py)):
   - *Evidence*: `_attribute_games_to_families` loads all `Game` rows + `Move` rows on every `/catalog`, `/suggestion`, and `/recommendations` request (~245ms with 51 games after fast-path optimization); `_families_with_traps` scans all 3,865 `OpeningsCatalogEco JOIN Eco` rows per request.
   - *Impact*: Response latency scales linearly with total stored games (`500+` games could exceed 1–2s per click).
   - *Resolution*: Cache game-to-family attribution on `games` (or materialize `has_traps` during `build-catalog`) and cache parsed course JSONs by file mtime.
6. **Inconsistent `StockfishError` HTTP Status in `api/drills.py`** ([drills.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/api/drills.py)):
   - *Evidence*: `drills.py:108-112` catches `StockfishError` and returns `500`, whereas global handler in `main.py` and `api/practice.py` return `503 Service Unavailable`.
   - *Resolution*: Align `drills.py` to return `503` (or rely on the global handler in `main.py`).
7. **Pawn Promotion Behavior Asymmetry Across Boards** ([DrillsPage.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/pages/DrillsPage.tsx), [CatalogExplorer.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/components/CatalogExplorer.tsx), [ReviewPage.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/pages/ReviewPage.tsx)):
   - *Evidence*: `PracticeGameView.tsx` renders an interactive Q/R/B/N promotion bar, whereas `DrillsPage`, `CatalogExplorer`, and `ReviewPage` hardcode `promotion: "q"`.
   - *Resolution*: Extract a shared promotion picker helper in `ChessBoardView` if underpromotion drills are later added.
8. **Missing DB Indexes on `drills.fen`, `practice_sessions.updated_at`, `analysis_jobs.status`** ([models.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/db/models.py)).
9. **Statistical Confidence Tiers Absent in Insights & Focus** ([patterns.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/analysis/patterns.py)): Only emits a binary warning when `analyzed_games < 8`.

### Low
10. **Legacy Unused Frontend Helper Endpoints**: `GET /api/openings/courses` and `GET/PUT /api/openings/preferences` have no active UI callers since `academy-catalog` integrated catalog & unified `/settings`.
11. **Dual Best-Line Storage Compatibility**: `_parse_best_line` in `drills/service.py` still retains fallback support for legacy flat UCI lists alongside analysis multi-PV dicts.

---

## 2. Testing & Verification Results (Observed)

| Check Command | Scope / Notes | Result |
| :--- | :--- | :--- |
| `cd backend; .\.venv\Scripts\python.exe -m pytest -q` | 16 test files; live Stockfish 19 enabled (`test_stockfish_integration.py`); mocked network/LLM & deterministic `StubPracticeEvaluator` for practice multi-turn suite | **`91 passed, 1 warning in 89.03s`** |
| `cd frontend; .\node_modules\.bin\tsc.cmd --noEmit; npm.cmd run build` | TypeScript strict check + Vite production bundle | **`tsc exit: 0`, `✓ 501 modules transformed`, built in `3.74s`** |
| `.\backend\.venv\Scripts\python.exe scripts/check_contrast.py` | Both `midnight` and `frost` tokens in `tokens.css` | **PASS** (all text >= 4.5:1, lines/dots >= 3.0:1) |
| `.\backend\.venv\Scripts\python.exe scripts/check_secrets.py` | All tracked files + full git commit history | **PASS** (0 secrets or tracked DB/env binaries) |
| `cd backend; .\.venv\Scripts\python.exe -m app.cli doctor` | Live Stockfish 19 (`2 threads`, `128 MB`, depth 14) | **PASS** (`249.0 ms` start, `462.6 ms` middlegame) |
| Python catalog integrity validation | All `154` families / `4,581` variations checked with `python-chess` | **PASS** (`0` empty families, `0` illegal lines) |
