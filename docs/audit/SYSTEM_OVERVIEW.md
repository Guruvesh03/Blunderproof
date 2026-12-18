# Blunderproof — System Overview

## 1. Project Purpose

Blunderproof is a personal, zero-cost chess coach web application designed for local-first execution on a Windows laptop (and optional single-user cloud deployment in browser-WASM mode). It ingests Chess.com blitz/rapid/bullet/daily games or pasted PGNs, evaluates positions with Stockfish, classifies moves deterministically, diagnoses recurring blunder categories and time-trouble patterns, trains weaknesses via timed Leitner drills, catalogs all ECO openings with personalized fit scoring, provides AI-drafted coaching primers and move notes with strict `python-chess` move validation, and lets users practice exact opening variations against forced book lines before transitioning seamlessly into full Stockfish gameplay.

---

## 2. Verified Technology Stack

Every dependency below is verified directly against [backend/pyproject.toml](file:///d:/Coding%20Projects/Blunderproof/backend/pyproject.toml) and [frontend/package.json](file:///d:/Coding%20Projects/Blunderproof/frontend/package.json).

### Programming Languages
- **Python 3.11+** (development runtime `.venv` running Python 3.13; CI tests on Python 3.12).
- **TypeScript ~5.8** (`^5.8.0`) + **CSS Modules / CSS Custom Properties**.

### Frontend Framework & Libraries
- **React 19** (`^19.0.0`) & **React DOM 19** (`^19.0.0`), bundled by **Vite** (`^6.3.0`, `@vitejs/plugin-react ^4.4.1`).
- **Routing**: `react-router-dom ^7.5.0` with lazy route code splitting (`React.lazy`).
- **Chessboard & Rules**: `react-chessboard ^5.12.4`, `chess.js ^1.4.0`.
- **Charts**: `recharts ^2.15.0`.
- **Browser Chess Engine**: `stockfish ^19.0.2` (WebAssembly single-threaded engine copied to `frontend/public/stockfish/` by Vite plugin `copyStockfishWasmPlugin` when `VITE_ENGINE_MODE=browser`).
- **Self-hosted Fonts**: `@fontsource-variable/fraunces ^5.3.2`, `@fontsource/instrument-sans ^5.3.1`, `@fontsource/ibm-plex-mono ^5.3.2`.
- **Styling**: Plain CSS Modules (`*.module.css`) + single-source design tokens in [tokens.css](file:///d:/Coding%20Projects/Blunderproof/frontend/src/styles/tokens.css). No Tailwind or external UI component kits.

### Backend Framework & Libraries
- **FastAPI** (`>=0.115.0`) served by **Uvicorn** (`uvicorn[standard] >=0.30.0`).
- **Settings & Validation**: `pydantic-settings >=2.4.0` (reads `.env` and environment variables).
- **ORM & Migrations**: **SQLAlchemy 2** (`>=2.0.30`) + **Alembic** (`>=1.13.0`).
- **Chess Engine & Rules**: **python-chess** (`chess>=1.10.0`) driving native **Stockfish** via UCI subprocess (`chess.engine.SimpleEngine`, Stockfish 19 locally configured via `STOCKFISH_PATH`).
- **HTTP Client**: **httpx** (`>=0.27.0`) for Chess.com Public API and OpenAI-compatible LLM calls.
- **YAML / TOML Parsing**: `pyyaml >=6.0` (seed tags, overrides, repertoire) + stdlib `tomllib` (`providers.toml`, `openings_scoring.toml`).
- **Test Runner**: `pytest >=8.0.0`.

### Database & Drivers
- **SQLite** default local database at [chess.db](file:///d:/Coding%20Projects/Blunderproof/data/chess.db) (`sqlite:///data/chess.db`), managed via Alembic (`0001_initial_schema` -> `0002_openings_catalog` -> `0003_opening_practice`).
- **PostgreSQL** supported via `psycopg[binary] >=3.2.0` (`postgres://` and `postgresql://` normalized to `postgresql+psycopg://` in [config.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/core/config.py)).

### External APIs & Services
- **Chess.com Public API** (`https://api.chess.com/pub/player/{username}/games/archives` + monthly archive JSON URLs).
- **OpenAI-compatible LLM Chain** configured in `backend/config/providers.example.toml` / `providers.toml`: Groq (`api.groq.com/openai/v1`), Cerebras (`api.cerebras.ai/v1`), Google Gemini OpenAI endpoint (`generativelanguage.googleapis.com/v1beta/openai/`), OpenRouter (`openrouter.ai/api/v1`). Zero external network calls are ever made by the frontend except to the Blunderproof backend (`/api`).
- **Lichess ECO Dataset** (`data/eco/a.tsv`..`e.tsv`, CC0, fetched via [fetch_eco.py](file:///d:/Coding%20Projects/Blunderproof/scripts/fetch_eco.py)).

### Deployment, CI, & Utility Scripts
- **CI**: [.github/workflows/ci.yml](file:///d:/Coding%20Projects/Blunderproof/.github/workflows/ci.yml) runs `pytest` (`STOCKFISH_PATH=""`) and `npm ci && npm run build`.
- **Containerization**: [backend/Dockerfile](file:///d:/Coding%20Projects/Blunderproof/backend/Dockerfile) (`python:3.12-slim`, browser-engine defaults) + `.env.production.example`. *(Note: see `TECHNICAL_DEBT_AND_IMPROVEMENTS.md` for missing `tags.yml`/`openings_scoring.toml` Docker copy bug.)*
- **Operational Scripts**: [dev.py](file:///d:/Coding%20Projects/Blunderproof/scripts/dev.py), [check_contrast.py](file:///d:/Coding%20Projects/Blunderproof/scripts/check_contrast.py), [check_secrets.py](file:///d:/Coding%20Projects/Blunderproof/scripts/check_secrets.py), [fetch_eco.py](file:///d:/Coding%20Projects/Blunderproof/scripts/fetch_eco.py), [list_models.py](file:///d:/Coding%20Projects/Blunderproof/scripts/list_models.py), [generate_course.py](file:///d:/Coding%20Projects/Blunderproof/scripts/generate_course.py), [validate_courses.py](file:///d:/Coding%20Projects/Blunderproof/scripts/validate_courses.py).

---

## 3. Major Application Modules

1. **Core Configuration & Security** (`backend/app/core/`) — `.env` settings, SQLite/Postgres URL normalization, DB-backed runtime preferences, JSON logging, constant-time Bearer token check, sliding-window rate limiter.
2. **Ingestion & Synchronization** (`backend/app/fetcher/`) — Chess.com newest-first archive traversal with retry/backoff, multi-game PGN parsing, clock extraction, deduplication.
3. **Chess Engine & Caching** (`backend/app/engine/`, `frontend/src/engine/`) — Thread-locked UCI `StockfishEvaluator` singleton (evaluation + strength-limited gameplay), `(fen, depth)` cache (`positions` table), and browser WASM engine worker.
4. **Two-Stage Game Analysis & Queues** (`backend/app/analysis/`) — `AnalysisWorker` daemon thread, win% / move accuracy / phase classifiers, deterministic chess-fact extraction, 8-class blunder taxonomy, template NLG, clock/time-trouble analytics, cross-game pattern & focus aggregation.
5. **AI Coaching & Validation Gateway** (`backend/app/llm/`, `backend/app/explain/`) — Fail-fast OpenAI-compatible provider fallback, daily request limits (`llm_usage`), SHA-256 cached explanations, strict regex + `python-chess` move-legality validator, async post-analysis `ExplanationWorker`, Ask Coach endpoint.
6. **Spaced-Repetition Tactical Drills** (`backend/app/drills/`) — Automatic mistake/blunder/missed-win drill generation, depth-12 answer grading (`< 5` win% loss), 6-box Leitner scheduler (`0/1/3/7/14/30` days).
7. **ECO Reference, Catalog & Academy** (`backend/app/openings/`) — ECO loader/rebooker, deterministic 154-family catalog builder (`tags.yml` + `overrides.yml`), 4-component weighted fit scoring (`openings_scoring.toml`), variation prefix trie, Stockfish-verified AI primers, curated Academy JSON courses + course generator/validator.
8. **Opening Practice Engine** (`backend/app/practice/`) — Interactive full-game practice against exact ECO/course lines with deviation recovery, seamless transition to strength-profiled Stockfish, game persistence, honest post-game reports, and game-history recommendations.
9. **Web Client** (`frontend/src/`) — Midnight Steel (dark default) / Frost (light) study UI across 7 routed screens (`Games`, `Review`, `Patterns`, `Drills`, `Openings`, `Practice`, `Settings`).
