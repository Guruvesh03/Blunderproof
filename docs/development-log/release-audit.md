# Release Audit — v1.0.0

Measured on branch `release-v1-docs` (base: `review-focus-mode` at `264f240`).

## Measured Repository Metrics

| Metric | Value | Source |
|--------|-------|--------|
| Backend tests (`pytest`) | 95 existing + `test_demo.py` (1) = **96 tests** | `backend/tests/` |
| Frontend tests (`vitest`) | **7 tests** | `frontend/src/lib/scroll.test.ts` |
| API endpoints | **50** | FastAPI OpenAPI schema (`scripts/generate_docs.py`) |
| Database tables | **14** | SQLAlchemy `Base.metadata.tables` |
| Frontend routes | **7** (`/games`, `/games/:id`, `/patterns`, `/drills`, `/openings`, `/practice`, `/settings`) | `frontend/src/App.tsx` |
| CLI commands | **13** (`migrate`, `sync`, `import-pgn`, `load-eco`, `doctor`, `analyze`, `reclassify`, `generate-drills`, `rebook`, `review-course`, `build-catalog`, `export-analysis`, `seed-demo`) | `backend/app/cli.py` |
| Tracked files > 500 KB | **0** | `git ls-files` |
| Demo bundle (`demo/demo_games.json.gz`) | **206,493 bytes** (20 games, 1,287 moves, 1,245 positions, 128 explanations, 84 generated drills) | `demo/manifest.json` |

### Lines of Code (tracked files, excluding `node_modules/`, `dist/`, `public/stockfish/`, `package-lock.json`)

| Language | Lines |
|----------|-------|
| Python | 20,929 |
| TypeScript / TSX | 13,921 (11,343 `.tsx` + 2,578 `.ts`) |
| CSS | 5,742 |
| TSV (Lichess ECO) | 3,870 |
| Markdown | 1,430 |
| JSON | 486 |
| YAML | 435 |
| TOML | 104 |
| HTML | 23 |
| SVG | 4 |

_Measured immediately before writing the new release documentation files._

## User-Facing Feature Audit

| Area | Feature | Status | Evidence |
|------|---------|--------|----------|
| Import | chess.com recent-games sync (public API, last N) | complete | `backend/app/fetcher/chesscom.py`, `backend/app/api/sync.py`, `test_chesscom_fetcher.py` |
| Import | Pasted PGN import & deduplication | complete | `backend/app/fetcher/ingest.py`, `POST /api/games/import-pgn`, `test_ingest_and_opera.py` |
| Import | Annotated PGN export | complete | `GET /api/games/{id}/export.pgn`, `backend/app/api/games.py` |
| Import | Anonymized demo export & Stockfish-free seed | complete | `backend/app/demo.py`, `backend/app/cli.py`, `backend/tests/test_demo.py` |
| Analysis | Two-stage analysis (Stage 1 evaluator, Stage 2 pure functions) | complete | `backend/app/engine/`, `backend/app/analysis/classify.py`, `backend/app/analysis/service.py` |
| Analysis | FEN + depth SQLite evaluation cache | complete | `backend/app/engine/cache.py`, `positions` table |
| Analysis | Single-process background queue with status polling | complete | `backend/app/analysis/queue.py`, `test_analysis_and_queue.py` |
| Analysis | Win% classification, accuracy, missed win, phase detection | complete | `backend/app/analysis/classify.py`, `test_classify.py` |
| Analysis | Conservative Great (`!`) and Brilliant (`!!`) highlights | complete | `moves.highlight`, `backend/alembic/versions/0004_move_highlight.py`, `test_review_parity.py` |
| Analysis | Deterministic blunder taxonomy & template one-liners | complete | `backend/app/analysis/facts.py`, `taxonomy.py`, `templates.py`, `test_facts_taxonomy_templates.py` |
| Analysis | Clock parsing & time-trouble analytics | complete | `backend/app/analysis/clock.py`, `test_clock_analytics.py` |
| Analysis | Optional LLM gateway (ordered chain, fail-fast, cache, validation) | complete | `backend/app/llm/client.py`, `backend/app/explain/validator.py`, `test_llm_and_explain.py` |
| Review | Board-synced game review, eval bar, eval & clock graphs | complete | `frontend/src/pages/ReviewPage.tsx`, `EvalBar.tsx`, `EvalGraph.tsx`, `ClockGraph.tsx` |
| Review | Pure review summary table (`GET /api/games/{id}/review-summary`) | complete | `backend/app/analysis/review_summary.py`, `test_review_parity.py` |
| Review | Key-moment navigation (`P`/`N`, Mine/Opponent/All chips, graph rings) | complete | `ReviewPage.tsx`, `EvalGraph.tsx` |
| Review | Auto-play (`Space`, `0.5s–3s`, pause at key moments, no page scroll) | complete | `ReviewPage.tsx`, `frontend/src/lib/scroll.ts`, `scroll.test.ts` |
| Review | Top-3 engine lines panel & non-destructive PV Preview mode | complete | `ReviewPage.tsx`, `POST /api/eval` (`multipv` max 3) |
| Review | Explore ("what-if") mode at depth 12, debounced & abortable | complete | `ReviewPage.tsx`, `POST /api/eval` |
| Review | "Try again" on mistakes (< 5 win% loss via cache) | complete | `POST /api/games/{id}/moves/{ply}/try-again`, `test_review_parity.py` |
| Review | Focus mode (`FocusShell`, `100dvh`, `Z`/`Esc`, Fullscreen, `?focus=1`) | complete | `FocusShell.tsx`, `focusMode.ts`, `ReviewPage.tsx`, `DrillsPage.tsx`, `PracticeGameView.tsx` |
| Patterns | Cross-game blunder patterns, clock buckets, opening leaks, Focus area | complete | `backend/app/api/stats.py`, `PatternsPage.tsx`, `test_patterns_and_focus.py` |
| Drills | Timed/untimed Leitner drills from own mistakes (box intervals 0–30d) | complete | `backend/app/drills/service.py`, `DrillsPage.tsx`, `test_drills.py` |
| Openings | ECO family catalog (154 families), fit scoring, variation trees | complete | `backend/app/openings/`, `OpeningsPage.tsx`, `test_openings_catalog.py` |
| Openings | Academy courses JSON pipeline + validator + AI primers | complete | `data/openings/`, `scripts/validate_courses.py`, `test_content_pipeline.py` |
| Practice | Opening Practice Engine (exact forced lines, Stockfish continuation, reports) | complete | `backend/app/practice/service.py`, `PracticePage.tsx`, `test_practice_engine.py` |
| Hosted mode | Browser WASM Stockfish + Postgres container mode | partial | `backend/Dockerfile`, `frontend/src/engine/wasmEngine.ts`, `docs/DEPLOY.md` (experimental, not deployed) |
| Assets | Live browser PNG screenshots, `social-preview.png`, & `demo.gif` | complete | 8 `1440×900` Midnight steel PNGs in `docs/screenshots/` (81–156 KB each), `docs/assets/social-preview.png` (`1280×640`), `docs/assets/demo.gif` (337 KB) |

## Clone-and-Run Verification

Verified in a fresh temporary directory (`%TEMP%\bp-clone-test`) with a new virtual environment and `STOCKFISH_PATH=""`:

1. `git clone --branch release-v1-docs --single-branch . <tmp>`
2. `python -m venv backend\.venv` and `backend\.venv\Scripts\pip.exe install -e .\backend`
3. `backend\.venv\Scripts\python.exe -m app.cli seed-demo` applied migrations `0001` through `0004_move_highlight` and printed `imported: 20, skipped: 0, positions_cached: 1245, explanations_loaded: 128, drills_total: 84`.
4. Started `uvicorn app.main:app --port 8001 --host 127.0.0.1` against `data/demo.db` and verified:
   - `GET /api/health` -> `{"status":"ok","database":"ok"}`
   - `GET /api/games` -> `total = 20`
   - `GET /api/games/1` -> `Queen's Pawn Game: Accelerated London System`, `79` moves, `analysis_status = done`
   - `GET /api/games/1/review-summary` -> `me.accuracy = 83.06`, `key_moments = 8`
5. Stopped `uvicorn` and removed `<tmp>`.

Note: The backend demo seeding path was verified in the fresh temporary clone. All 8 frontend routes were subsequently rendered and visually inspected at `1440×900` in headless Google Chrome via CDP against `data/demo.db` (fixing a `.bp-page-enter` `animation-fill-mode` bug in `frontend/src/styles/motion.css` that clipped `FocusShell`).
