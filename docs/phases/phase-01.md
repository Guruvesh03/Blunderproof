# Phase 1: Backend Skeleton, Database, Chess.com Sync, and PGN Import

## What was built
- **FastAPI skeleton & configuration**: `pyproject.toml`, `pydantic-settings` configuration reading `.env` (anchoring relative `sqlite:///data/chess.db` paths to the repository root), structured JSON logging, and CORS configured for `http://localhost:5173`.
- **Database schema & Alembic**: SQLAlchemy 2 ORM models for all 11 tables in `docs/ARCHITECTURE.md` (`settings`, `games`, `moves`, `positions`, `explanations`, `analysis_jobs`, `llm_usage`, `drills`, `drill_reviews`, `opening_progress`, `eco`) plus initial Alembic migration `0001_initial_schema` targeting `data/chess.db` with SQLite `PRAGMA foreign_keys=ON`.
- **Chess.com fetcher (`app/fetcher/chesscom.py`)**: `httpx` client sending `CHESSCOM_USER_AGENT`, fetching `/pub/player/{username}/games/archives`, walking months newest-first one request at a time until `limit` qualifying games (`rules == "chess"`, matching `time_class`, `>= 8` plies) are collected, retrying 429 and 5xx up to 4 tries with exponential backoff, raising clear errors for unknown users (404/410), and deduplicating by game URL.
- **Shared PGN ingestion (`app/fetcher/ingest.py`)**: `python-chess` parser supporting single- and multi-game PGNs, extracting headers, `base_seconds`/`increment` from `TimeControl`, `[%clk]` remaining clocks, `time_spent_ms` (`previous own clock - current clock + increment`), case-insensitive `my_color`, perspective-aware `result`, and `ECO`/`ECOUrl` opening names.
- **REST API & CLI**:
  - `GET /api/health`
  - `GET /api/settings`, `PUT /api/settings`
  - `POST /api/sync`
  - `POST /api/games/import-pgn`
  - `GET /api/games` (filters: `time_class`, `color`, `result`, `status`, pagination `limit`/`offset`)
  - `GET /api/games/{id}` (game details + ordered moves)
  - CLI (`python -m app.cli`): `migrate`, `sync`, `import-pgn <file>`
- **Tests**: Zero-network `pytest` suite covering Alembic schema creation, mocked Chess.com 429 retry/skipping/month stopping, API endpoints, CLI commands, and the 1858 Opera Game fixture (`backend/tests/fixtures/opera_game.pgn`) with synthetic `[%clk]` comments and deduplication on double-import.

## Files
- `backend/pyproject.toml`
- `backend/alembic.ini`, `backend/alembic/env.py`, `backend/alembic/script.py.mako`, `backend/alembic/versions/0001_initial_schema.py`
- `backend/app/__init__.py`, `backend/app/main.py`, `backend/app/cli.py`
- `backend/app/core/__init__.py`, `backend/app/core/config.py`, `backend/app/core/logging.py`, `backend/app/core/settings_store.py`
- `backend/app/db/__init__.py`, `backend/app/db/base.py`, `backend/app/db/models.py`, `backend/app/db/session.py`
- `backend/app/fetcher/__init__.py`, `backend/app/fetcher/chesscom.py`, `backend/app/fetcher/ingest.py`, `backend/app/fetcher/service.py`
- `backend/app/api/__init__.py`, `backend/app/api/deps.py`, `backend/app/api/schemas.py`, `backend/app/api/health.py`, `backend/app/api/settings.py`, `backend/app/api/sync.py`, `backend/app/api/games.py`
- `backend/tests/conftest.py`, `backend/tests/fixtures/opera_game.pgn`, `backend/tests/test_chesscom_fetcher.py`, `backend/tests/test_ingest_and_opera.py`, `backend/tests/test_api_and_cli.py`
- `README.md`, `docs/ROADMAP.md`, `docs/phases/phase-01.md`

## How to run
From `backend/`:
1. `python -m venv .venv`
2. `.\.venv\Scripts\python.exe -m pip install -e ".[dev]"`
3. `.\.venv\Scripts\python.exe -m app.cli migrate`
4. `.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000`

## How to verify
1. Run `.\.venv\Scripts\python.exe -m pytest -v` inside `backend/` (all 10 tests pass with no network calls).
2. Run `.\.venv\Scripts\python.exe -m app.cli migrate` and verify `data/chess.db` is created.
3. Start `uvicorn app.main:app --port 8000`, visit `http://127.0.0.1:8000/docs`, and confirm `/api/health`, `/api/settings`, `/api/sync`, `/api/games/import-pgn`, `/api/games`, and `/api/games/{game_id}` appear.
4. Import `tests/fixtures/opera_game.pgn` twice via `python -m app.cli import-pgn` or `POST /api/games/import-pgn` and confirm the second run reports `imported: 0, duplicates: 1`.

## Deviations
- `phase-01-skeleton` was branched from `main` and fast-forward merged with `docs-architecture-design` because Phase A docs had not yet been merged into `main`.
- PyPI package `chess` installed version `2.0.0` (rather than `1.x`), where `chess.pgn.ChildNode` exposes `.comments` (plural) instead of `.comment`. `parse_clock_remaining_ms` uses `node.clock()` first and falls back to `node.comments`.
- In `eco`, `epd` is the primary key with `code` indexed, allowing multiple variations per ECO code while keeping the 4 columns `(code, name, pgn, epd)` from `docs/ARCHITECTURE.md`.
- `explanations.game_id` is nullable so standalone `ask` questions (`kind="ask"`) without a game context can still be cached in `explanations`.

## Known issues
- PowerShell `Activate.ps1` / `npm.ps1` may be blocked by Windows execution policy; invoking `.\.venv\Scripts\python.exe` directly avoids this.
- `starlette.testclient` emits a `DeprecationWarning` regarding `httpx` vs `httpx2` under `fastapi==0.168.1`.

## What the next phase must know
- `data/chess.db` and Alembic (`0001_initial_schema`) already contain all 11 tables (`positions`, `analysis_jobs`, `eco`, `moves` analysis columns, etc.), so Phase 2 can write directly into `positions`, `eco`, `analysis_jobs`, and `moves` without needing an immediate schema rewrite.
- `get_settings().resolved_database_url` anchors relative `sqlite:///data/chess.db` URLs to the repository root (`PROJECT_ROOT`), regardless of whether commands run from `backend/` or the repo root.
- `backend/app/db/session.py` provides `get_session_factory()` for background workers to open independent sessions outside FastAPI request lifecycles.
