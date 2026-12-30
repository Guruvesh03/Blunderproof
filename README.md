<p align="center">
  <img src="docs/assets/banner.svg" alt="Blunderproof banner" width="100%" />
</p>

<p align="center">
  Personal local-first chess coach. Imports your recent games, analyzes them with Stockfish, finds recurring blunder patterns, and generates drills from your own mistakes.
</p>

<p align="center">
  <a href="https://github.com/Guruvesh03/Blunderproof/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Guruvesh03/Blunderproof/actions/workflows/ci.yml/badge.svg" /></a>
  <a href="LICENSE"><img alt="License: GPL-3.0-or-later" src="https://img.shields.io/badge/license-GPL--3.0--or--later-4F8DA8" /></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3F7E99" />
  <img alt="Node 22" src="https://img.shields.io/badge/node-22-3F7E99" />
  <img alt="React 19" src="https://img.shields.io/badge/react-19-4F8DA8" />
  <img alt="TypeScript 5.8" src="https://img.shields.io/badge/typescript-5.8-4F8DA8" />
  <img alt="FastAPI" src="https://img.shields.io/badge/fastapi-0.115%2B-4F8DA8" />
</p>

<p align="center">
  <img src="docs/screenshots/review.png" alt="Blunderproof Game Review screen showing board, best-move arrow, evaluation bar, and review summary" width="100%" />
</p>

<p align="center">
  <img src="docs/assets/demo.gif" alt="Blunderproof walkthrough across Games, Review, Focus mode, Patterns, Drills, Openings, and Practice" width="90%" />
</p>

Blunderproof is a free, local-first chess review and training web app for club and online players who want more than a single-game engine graph. Unlike standard review screens, it tracks blunder patterns across your recent games, validates every move mentioned in optional LLM coaching against `python-chess`, and turns your own mistakes into Leitner spaced-repetition drills. It runs on your machine with SQLite and Stockfish (or against the bundled 20-game demo database without Stockfish or an account).

## Table of Contents

- [Why This Exists](#why-this-exists)
- [Features](#features)
- [Quick Start](#quick-start)
  - [A. Demo in Two Minutes (No Stockfish, No Account)](#a-demo-in-two-minutes-no-stockfish-no-account)
  - [B. Full Local Setup](#b-full-local-setup)
  - [C. Optional LLM Coaching Providers](#c-optional-llm-coaching-providers)
  - [D. Troubleshooting](#d-troubleshooting)
- [How the Analysis Works](#how-the-analysis-works)
- [Architecture](#architecture)
- [Engineering Highlights](#engineering-highlights)
- [Testing and Quality](#testing-and-quality)
- [Configuration Reference](#configuration-reference)
- [Limitations](#limitations)
- [Roadmap](#roadmap)
- [How This Was Built](#how-this-was-built)
- [Acknowledgements and Licenses](#acknowledgements-and-licenses)
- [Author](#author)

## Why This Exists

Game-review tools show you an evaluation bar and mark individual moves red, then stop. Reviewing one blunder at a time makes it hard to see whether you repeatedly hang pieces in `<10%` clock trouble, miss tactics in the middlegame, or bleed points in the same opening line.

Blunderproof separates **objective engine facts** from **coaching**: Stockfish evaluates positions once and caches them by `(fen, depth)` in SQLite, pure Python functions classify moves and aggregate cross-game habits, and optional LLMs only explain structured engine facts with post-generation move validation.

## Features

Feature statuses match the release audit in [docs/development-log/release-audit.md](docs/development-log/release-audit.md). Screenshots for each view are listed in [docs/screenshots/README.md](docs/screenshots/README.md).

| Group | What is included | Status |
|-------|------------------|--------|
| **Import & Export** | Fetch the last `N` games (default `25`) from the chess.com public API, paste PGN with deduplication, export annotated PGN, and export/seed anonymized demo bundles (`demo/demo_games.json.gz`). | Complete |
| **Analysis** | Two-stage pipeline (Stage 1 multi-PV evaluation, Stage 2 pure classification), `(fen, depth)` SQLite position cache, background job queue with polling, clock parsing, win% loss, accuracy, missed-win flags, conservative Great (`!`) and Brilliant (`!!`) highlights, heuristic blunder taxonomy, and deterministic templates. | Complete |
| **Review** | Board-synced review, eval bar, eval and clock graphs, pure `review-summary` table, key-moment navigation (`P`/`N`, Mine/Opponent/All chips), auto-play (`Space`, `0.5s`–`3s`, pause at key moments, no page scroll), top-3 engine lines with non-destructive Preview mode, Explore mode at depth 12, and "Try again" grading on mistakes (`< 5` win% loss). | Complete |
| **Patterns** | Cross-game blunder category breakdown, phase/color/opening splits, clock-bucket error rates (`>40%`, `20-40%`, `10-20%`, `<10%`), accuracy trend, and a primary Focus recommendation. | Complete |
| **Drills** | Timed or untimed Leitner spaced-repetition drills generated from your own mistakes, blunders, and missed wins (intervals 0–30 days). | Complete |
| **Openings Academy** | ECO-driven 154-family catalog with fit scoring, playable variation trees, validated Academy course JSON pipeline (`scripts/validate_courses.py`), and lazy cached AI primers. | Complete |
| **Practice** | Opening Practice Engine playing exact forced opening variations before transitioning to Stockfish continuation, with post-session reports. | Complete |
| **Focus Mode** | Reusable `FocusShell` layout (`100dvh`, zero page scroll) across Review, Drills, and Practice with `Z`/`Esc`, browser Fullscreen API, `?focus=1`, and sticky non-focus board layout. | Complete |
| **Hosted Mode** | Experimental browser WASM Stockfish + Postgres container setup (`docs/DEPLOY.md`). Not deployed. | Partial |
| **Assets** | Eight real `1440×900` Midnight steel screenshots (`docs/screenshots/`), `docs/assets/social-preview.png` (`1280×640`), and animated walkthrough `docs/assets/demo.gif`. | Complete |

### Screenshots

All screenshots are captured against the anonymized 20-game demo database (`data/demo.db`) in the Midnight steel theme (no API keys, no personal usernames):

| Games Archive | Focus Mode |
|---|---|
| ![Games Archive](docs/screenshots/games.png) | ![Focus Mode](docs/screenshots/focus-mode.png) |

| Cross-Game Patterns | Spaced-Repetition Drills |
|---|---|
| ![Patterns](docs/screenshots/patterns.png) | ![Drills](docs/screenshots/drills.png) |

| Openings Academy | Opening Practice |
|---|---|
| ![Openings](docs/screenshots/openings.png) | ![Practice](docs/screenshots/practice.png) |

| Settings (no keys active) | |
|---|---|
| ![Settings](docs/screenshots/settings.png) | See [docs/screenshots/README.md](docs/screenshots/README.md) for capture details. |

## Quick Start

### A. Demo in Two Minutes (No Stockfish, No Account)

The repository includes `demo/demo_games.json.gz` (20 real anonymized games, 1,287 moves, 1,245 cached positions, 128 stored explanations, and 84 generated drills).

**macOS / Linux:**

```bash
git clone https://github.com/Guruvesh03/Blunderproof.git
cd Blunderproof

python3 -m venv backend/.venv
backend/.venv/bin/pip install -e "./backend"
cd frontend && npm ci && cd ..

backend/.venv/bin/python -m app.cli seed-demo
DEMO=1 backend/.venv/bin/python scripts/dev.py
```

**Windows (PowerShell):**

```powershell
git clone https://github.com/Guruvesh03/Blunderproof.git
cd Blunderproof

python -m venv backend\.venv
backend\.venv\Scripts\pip.exe install -e .\backend
cd frontend; cmd /c "npm ci"; cd ..

backend\.venv\Scripts\python.exe -m app.cli seed-demo
$env:DEMO = "1"
backend\.venv\Scripts\python.exe scripts\dev.py
```

Open `http://127.0.0.1:5173`. Demo mode points `DATABASE_URL` at `data/demo.db` and clears `STOCKFISH_PATH`, so the Games, Review, Focus mode, Patterns, Drills, Openings, and Settings screens load immediately from cached evaluations. Running `seed-demo` again is idempotent.

### B. Full Local Setup

**Prerequisites:** Python `3.11+`, Node `22+`, and a local Stockfish binary downloaded from [stockfishchess.org/download](https://stockfishchess.org/download/).

1. **Create the virtual environment and install dependencies:**

   macOS / Linux:
   ```bash
   python3 -m venv backend/.venv
   backend/.venv/bin/pip install -e "./backend[dev]"
   cd frontend && npm ci && cd ..
   cp .env.example .env
   ```

   Windows (PowerShell):
   ```powershell
   python -m venv backend\.venv
   backend\.venv\Scripts\pip.exe install -e ".\backend[dev]"
   cd frontend; cmd /c "npm ci"; cd ..
   Copy-Item .env.example .env
   ```

2. **Edit `.env`:** set `STOCKFISH_PATH` to your Stockfish executable, `CHESSCOM_USERNAME` to your chess.com handle, and `CHESSCOM_USER_AGENT` to a real contact string. Leave LLM keys blank if you do not want optional LLM explanations.

3. **Initialize the database, ECO dataset, and opening catalog:**

   macOS / Linux:
   ```bash
   backend/.venv/bin/python -m app.cli migrate
   backend/.venv/bin/python scripts/fetch_eco.py
   backend/.venv/bin/python -m app.cli load-eco
   backend/.venv/bin/python -m app.cli build-catalog
   backend/.venv/bin/python -m app.cli doctor
   ```

   Windows (PowerShell):
   ```powershell
   backend\.venv\Scripts\python.exe -m app.cli migrate
   backend\.venv\Scripts\python.exe scripts\fetch_eco.py
   backend\.venv\Scripts\python.exe -m app.cli load-eco
   backend\.venv\Scripts\python.exe -m app.cli build-catalog
   backend\.venv\Scripts\python.exe -m app.cli doctor
   ```

4. **Start the app:**

   ```bash
   # macOS / Linux
   backend/.venv/bin/python scripts/dev.py

   # Windows (PowerShell)
   backend\.venv\Scripts\python.exe scripts\dev.py
   ```

   Backend runs at `http://127.0.0.1:8000` (OpenAPI at `/docs`); frontend runs at `http://127.0.0.1:5173`.

5. **Sync and analyze from the CLI (or via the UI):**

   ```bash
   python -m app.cli sync --limit 25
   python -m app.cli analyze --game 1 --depth 14
   python -m app.cli generate-drills
   ```

### C. Optional LLM Coaching Providers

LLM coaching is optional. Without keys, Blunderproof still displays deterministic template sentences generated from engine facts.

To enable deeper coaching notes or opening primers using free-tier OpenAI-compatible endpoints (Groq, Cerebras, Gemini, OpenRouter):

1. Copy `backend/config/providers.example.toml` to `backend/config/providers.toml` (gitignored).
2. Add the matching API key(s) to `.env` (`GROQ_API_KEY`, `CEREBRAS_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`).
3. Run `python scripts/list_models.py` to list currently available model IDs.
4. Set `model = "..."` and `enabled = true` for each provider you want in the fallback chain.

On HTTP `429` or `5xx`, the gateway skips the failing provider for the rest of its cooldown window and immediately tries the next enabled provider. All responses are cached in the `explanations` table by input hash.

### D. Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| PowerShell blocks `npm` / `npx` (`PSSecurityException`) | Windows execution policy rejects `.ps1` shims | Run `cmd /c "npm ci"` or use `scripts/dev.py` (which invokes `npm.cmd`). |
| `sqlite3.OperationalError: no such column: moves.highlight` | Existing `data/chess.db` is behind Alembic head `0004_move_highlight` | Run `python -m app.cli migrate` from repo root (or `alembic upgrade head` in `backend/`). |
| `Cannot start Stockfish` on `doctor` or `analyze` | `STOCKFISH_PATH` is blank or points to the wrong file | Set an absolute path in `.env`, or run in demo mode (`DEMO=1`). |
| Frontend cannot reach backend on `localhost` | Vite/browser resolves `localhost` to IPv6 while uvicorn binds `127.0.0.1` | Open `http://127.0.0.1:5173` or ensure `ALLOWED_ORIGINS` matches the exact origin. |
| `scripts/generate_docs.py --check` fails in CI | API routes or SQLAlchemy models changed without regenerating docs | Run `python scripts/generate_docs.py` and commit `docs/API.md` and `docs/DATA_MODEL.md`. |
| `gnu.org` times out when fetching license references | Network restriction or slow mirror | Official GPL-3.0 text is already vendored in `LICENSE` (verified identical to `python-chess` and `stockfish` copies). |

## How the Analysis Works

Full math and a real worked example from demo game `#6` (Modern Defense `B06`, ply `27`, `14. Bh4`) are documented in [docs/ANALYSIS_METHOD.md](docs/ANALYSIS_METHOD.md).

```mermaid
flowchart LR
  PGN["Imported PGN"] --> Stage1["Stage 1: Stockfish Multi-PV (depth 14, multipv=3)"]
  Stage1 --> Cache[("SQLite positions (fen, depth)")]
  Cache --> Stage2["Stage 2: Win%, Classify, Highlights, Facts"]
  Stage2 --> Tax["Blunder Taxonomy & Templates"]
  Stage2 --> Drills["Leitner Drills"]
  Tax --> LLM["Optional LLM Gateway + python-chess Validator"]
```

### Win Probability

For centipawn score `cp` from the mover's perspective (mate maps to `100.0` or `0.0`):

$$\text{win\%}(cp) = 50 + 50 \cdot \left(\frac{2}{1 + e^{-0.00368208 \cdot cp}} - 1\right)$$

### Classification Thresholds

Let `loss = win%_before - win%_after` (mover's perspective).

| Classification | Rule |
|----------------|------|
| `book` | Position found in Lichess ECO data and game has not left book |
| `best` | Played move equals engine top move, or `loss < 0.5` |
| `excellent` | `loss < 2.0` |
| `good` | `loss < 5.0` |
| `inaccuracy` | `loss < 10.0` |
| `mistake` | `loss < 20.0` |
| `blunder` | `loss >= 20.0` |

Additional non-destructive flags:
- `missed_win`: non-book move where `win%_before >= 80.0` and `win%_after <= 60.0`.
- `highlight = "great"` (`!`): non-book top move, second-best line at least `15.0` win% worse, `20.0 <= win%_before <= 80.0`.
- `highlight = "brilliant"` (`!!`): non-book top move or `loss <= 2.0`, `win%_before <= 80.0`, `win%_after >= 45.0`, net material delta over first 3 plies `<= -2`.

### Accuracy Formula

Per-move accuracy (non-book moves only):

$$\text{acc}(\text{loss}) = \text{clamp}\left(103.1668 \cdot e^{-0.04354 \cdot \max(0, \text{loss})} - 3.1669,\; 0,\; 100\right)$$

Game accuracy is the arithmetic mean of a player's non-book move accuracies.

### Blunder Taxonomy

Assigned to the user's moves classed `inaccuracy`, `mistake`, or `blunder` (first match wins):

| Category | Heuristic Definition |
|----------|----------------------|
| `missed_mate` | Forced mate lost. |
| `hung_piece` | Mover's piece left or moved where it can be captured for net material gain. |
| `ignored_threat` | Opponent's prior move newly attacked a piece, left unresolved, losing material within 2 plies. |
| `missed_capture` | Engine top move wins material the mover did not take. |
| `walked_into_tactic` | Opponent's best reply creates a `fork`, `pin`, `skewer`, or `discovered_attack`. |
| `back_rank` | King trapped on the back rank with a rook/queen threat. |
| `king_safety` | Multiple attackers aimed at the king zone. |
| `other` | Fallback for positional or unclassified losses. |

### Clock Buckets

Clock remaining ratio (`clock_remaining_ms / (base_seconds * 1000)`) is grouped into four buckets in `backend/app/analysis/clock.py`: `>40%`, `20-40%`, `10-20%`, and `<10%`. Moves under `<10%` also set the `time_pressure` boolean flag in `facts_json`.

### Explanation Tiers and Validation

1. **Tier 1 (Deterministic template)**: Always produced in Stage 2 from `facts_json` (zero API calls).
2. **Tier 2 (LLM coach note / opening primer)**: Optional, fetched on demand through the ordered OpenAI-compatible chain and cached by input hash. Every SAN/UCI move mentioned in the generated text is checked for legality with `python-chess` (`backend/app/explain/validator.py`). Output that references illegal moves is rejected before display.

## Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for sequence and ER diagrams, [docs/API.md](docs/API.md) for all 50 generated endpoints, and [docs/DATA_MODEL.md](docs/DATA_MODEL.md) for all 14 generated tables.

```mermaid
flowchart LR
  ChessCom["chess.com Public API"] --> Fetcher["Fetcher & PGN Ingest"]
  PGN["Pasted PGN / Demo Bundle"] --> Fetcher
  Fetcher --> DB[("SQLite (data/chess.db)")]
  Queue["In-process AnalysisWorker"] --> Cache["Position Cache (fen, depth)"]
  Queue --> Engine["StockfishEvaluator (RLock)"]
  Cache <--> DB
  Queue --> Stage2["Stage 2 Pure Analysis"]
  Stage2 --> DB
  LLM["LLM Gateway (fail-fast)"] --> Validator["python-chess Validator"]
  Validator --> DB
  DB --> API["FastAPI (/api)"]
  API --> UI["React + Vite Frontend"]
```

### Tech Stack

| Layer | Choice | Reason |
|-------|--------|--------|
| Backend API | FastAPI + Pydantic v2 | Typed request/response contracts and automatic OpenAPI generation (`scripts/generate_docs.py`). |
| Database | SQLAlchemy 2 + SQLite + Alembic | Zero external database server required locally; Postgres URL supported for experimental hosted mode. |
| Chess & Engine | `python-chess` + Stockfish (UCI) | Standard legality validation, PGN parsing, and subprocess UCI control behind a single `RLock`. |
| Frontend | React 19 + Vite + TypeScript | Fast local dev builds with strict type checking (`tsc -b`) and lazy route splitting. |
| Board & Charts | `react-chessboard` + `chess.js` + `recharts` | Established board/move interaction and lightweight SVG eval/clock graphs. |
| Styling & Fonts | CSS Modules + Design Tokens + `@fontsource*` | Self-hosted fonts (`Allura`, `Plus Jakarta Sans`, `DM Sans`, `Instrument Sans`, `IBM Plex Mono`), Midnight steel and Frost themes, zero UI framework lock-in. |
| Testing & Lint | `pytest` + `ruff` + `vitest` | Fast unit coverage and deterministic CI checks without requiring Stockfish in CI. |

### Verified Project Tree

```text
Blunderproof/
├── .github/                  # CI workflow, issue/PR templates, SECURITY, CONTRIBUTING
├── backend/
│   ├── alembic/              # Schema migrations (through 0004_move_highlight)
│   ├── app/
│   │   ├── analysis/         # classify, clock, facts, patterns, queue, review_summary, service, taxonomy, templates
│   │   ├── api/              # FastAPI routers (50 OpenAPI endpoints) & Pydantic schemas
│   │   ├── core/             # config, logging, security, settings_store
│   │   ├── db/               # SQLAlchemy models (14 tables) & session factory
│   │   ├── drills/           # Leitner drill generation & scheduling
│   │   ├── engine/           # StockfishEvaluator (RLock) & FEN/depth cache
│   │   ├── explain/          # Coaching service, queue, and python-chess move validator
│   │   ├── fetcher/          # chess.com public API fetcher & PGN ingest/dedup
│   │   ├── llm/              # Multi-provider OpenAI-compatible client & config loader
│   │   ├── openings/         # ECO loader, catalog builder, fit scoring, courses, primers, trees
│   │   ├── practice/         # Opening Practice Engine (forced lines + Stockfish continuation)
│   │   ├── cli.py            # 13 CLI commands (migrate, sync, analyze, seed-demo, ...)
│   │   └── demo.py           # Anonymized export-analysis & Stockfish-free seed-demo
│   ├── config/               # providers.example.toml, openings_scoring.toml
│   └── tests/                # 19 pytest modules (96 tests)
├── demo/                     # demo_games.json.gz (206 KB), manifest.json, README.md
├── docs/                     # Generated API/DATA_MODEL, ARCHITECTURE, ANALYSIS_METHOD, ADRs, development-log/
├── frontend/
│   └── src/
│       ├── components/       # AppShell, FocusShell, ChessBoardView, EvalBar, EvalGraph, ClockGraph, ...
│       ├── engine/           # Experimental WASM engine wrapper
│       ├── lib/              # api, chessFormat, focusMode, motion, scroll (+ Vitest), theme
│       ├── pages/            # Games, Review, Patterns, Drills, Openings, Practice, Settings
│       └── styles/           # CSS tokens (Midnight steel & Frost), typography, motion
└── scripts/                  # dev.py, generate_docs.py, check_contrast.py, check_secrets.py, validate_courses.py, capture_screenshots.py
```

## Engineering Highlights

- **Two-stage analysis pipeline** (`backend/app/analysis/service.py`, `backend/app/analysis/classify.py`): Stage 1 produces multi-PV lines; Stage 2 runs pure deterministic functions. You can reclassify, rebook, or seed demo databases without re-running Stockfish.
- **FEN-keyed position cache** (`backend/app/engine/cache.py`): evaluations are keyed by `(fen, depth)` in SQLite, avoiding redundant UCI calls across repeated opening positions and "Try again" move checks.
- **Single engine lock and background queue** (`backend/app/engine/stockfish.py`, `backend/app/analysis/queue.py`): a thread-safe `RLock` serializes UCI access for modest 8 GB RAM laptops, while an in-process worker processes analysis jobs asynchronously with persistent status polling.
- **Resumable job state** (`analysis_jobs` table): queued/running states survive UI reloads; interrupted work is tracked cleanly per game rather than blocking HTTP requests.
- **Fail-fast LLM gateway with caching** (`backend/app/llm/client.py`): iterates configured OpenAI-compatible providers, cools down failing endpoints immediately on rate limits or server errors, records daily usage in `llm_usage`, and caches responses by input hash.
- **Move validation for generated text** (`backend/app/explain/validator.py`): parses move mentions in LLM responses and checks legality against the exact FEN using `python-chess` before storing or returning text.
- **ECO-driven opening catalog** (`backend/app/openings/catalog.py`, `backend/app/openings/fit.py`): groups 3,870 lines of Lichess ECO TSV rows into 154 families with variation trees and fit scoring from your played games.
- **Design-token UI without a component library** (`frontend/src/styles/`, `scripts/check_contrast.py`): custom CSS Modules over Midnight steel and Frost tokens, checked automatically for WCAG contrast compliance.
- **Scroll-safe Review & reusable `FocusShell`** (`frontend/src/lib/scroll.ts`, `frontend/src/components/FocusShell.tsx`): container-scoped `scrollRowWithin` prevents page jumps during auto-play, and a single `FocusShell` layout handles `100dvh` focus mode across Review, Drills, and Practice.
- **Generated API and schema docs** (`scripts/generate_docs.py`): `docs/API.md` and `docs/DATA_MODEL.md` are generated directly from FastAPI OpenAPI and SQLAlchemy metadata and enforced in CI via `--check`.

## Testing and Quality

Measured on branch `release-v1-docs`:

- **Backend tests**: `96` tests (`backend/tests/`), including `test_demo.py` (Stockfish-free `seed-demo` and classification match check).
- **Frontend tests**: `7` tests (`frontend/src/lib/scroll.test.ts` with Vitest + jsdom).

Run all checks locally:

```bash
ruff check backend scripts
ruff format --check backend scripts
python scripts/generate_docs.py --check
python scripts/check_secrets.py
python scripts/check_contrast.py
python scripts/validate_courses.py

cd backend && STOCKFISH_PATH="" python -m pytest -q
cd frontend && npm test && npm run build
```

**CI runs (`.github/workflows/ci.yml`):**
- Backend job (Python 3.12): `ruff check`, `ruff format --check`, `scripts/generate_docs.py --check`, and `pytest -q` with `STOCKFISH_PATH=""`.
- Frontend job (Node 22): `npm ci`, `npm test`, and `npm run build`.

**Not tested automatically:** live `chess.com` network syncs, live LLM provider calls, native Stockfish binary integration in CI (skipped when `STOCKFISH_PATH` is unset), Playwright end-to-end flows, and the experimental hosted deployment. See [docs/TESTING.md](docs/TESTING.md).

## Configuration Reference

All environment variables read by `Settings` in `backend/app/core/config.py`:

| Variable | Default | Purpose |
|----------|---------|---------|
| `CHESSCOM_USERNAME` | `""` | Default chess.com username for game syncs. |
| `CHESSCOM_USER_AGENT` | `"blunderproof (contact: your-email@example.com)"` | `User-Agent` header sent to the chess.com public API. |
| `ENGINE_MODE` | `"native"` | Engine execution mode (`"native"` or experimental `"browser"`). |
| `STOCKFISH_PATH` | `""` | Path to local Stockfish UCI executable. |
| `ENGINE_DEPTH` | `14` | Default Stockfish analysis depth. |
| `ENGINE_THREADS` | `2` | UCI `Threads` option passed to Stockfish. |
| `ENGINE_HASH_MB` | `128` | UCI `Hash` table size in MB. |
| `RECENT_GAMES_LIMIT` | `25` | Default number of recent games fetched per sync. |
| `GROQ_API_KEY` | `""` | Optional API key for Groq OpenAI-compatible endpoint. |
| `CEREBRAS_API_KEY` | `""` | Optional API key for Cerebras endpoint. |
| `GEMINI_API_KEY` | `""` | Optional API key for Gemini OpenAI-compatible endpoint. |
| `OPENROUTER_API_KEY` | `""` | Optional API key for OpenRouter endpoint. |
| `ASK_DAILY_LIMIT` | `25` | Daily limit for on-demand LLM coaching requests. |
| `APP_TOKEN` | `""` | Optional bearer token for experimental hosted mode. |
| `ALLOWED_ORIGINS` | `""` | Comma-separated or JSON list of CORS origins (falls back to `CORS_ORIGINS`). |
| `CORS_ORIGINS` | `["http://localhost:5173"]` | Default local frontend origin allowlist. |
| `RATE_LIMIT_PER_MINUTE` | `120` | Per-client request rate limit enforced by middleware. |
| `DATABASE_URL` | `"sqlite:///data/chess.db"` | SQLite path or Postgres URL (`postgres://` / `postgresql://` normalized to `psycopg`). |
| `LOG_LEVEL` | `"INFO"` | Application logging level. |

## Limitations

- **Heuristic detectors can misclassify edge cases**: blunder taxonomy categories (`hung_piece`, `ignored_threat`, `walked_into_tactic`, `back_rank`, `king_safety`) are rule-based approximations over engine lines, not full tactical proofs.
- **Engine strength approximations**: native Stockfish settings and Practice continuation limits are tuned for modest laptop hardware (`depth 14`, `2` threads, `128 MB` hash), so very deep positional motifs can be missed.
- **Blitz/rapid focus**: clock buckets assume time controls with `base_seconds > 0`; correspondence or untimed PGNs omit time-trouble analytics.
- **Free-tier LLM quotas**: optional coaching depends on third-party free-tier limits and model availability; fallback templates take over when providers fail or quotas run out.
- **chess.com public API dependency**: sync relies on chess.com's unauthenticated published-data API and requires a polite `CHESSCOM_USER_AGENT`.
- **Single-user local design**: there is no multi-user authentication or account isolation.
- **Experimental hosted mode**: the browser WASM + Postgres container configuration in [docs/DEPLOY.md](docs/DEPLOY.md) is experimental and not deployed.

## Roadmap

See [docs/ROADMAP.md](docs/ROADMAP.md) for **Done in v1.0.0**, **Next** (capturing demo screenshots, reconciling `feature/gameplay-learning-refinements`, bulk `reclassify --all`, Playwright smoke checks), and **Ideas** (Lichess PGN import, additional piece sets, tablebase lookup, deeper positional detectors).

## How This Was Built

Blunderproof was developed spec-first in discrete phases using an AI coding agent (Antigravity) under written architecture, data-model, and UI design specifications. The author defined the requirements, chose the technical and visual direction, and verified behavior against their own games. Full phase notes and the release audit live in [docs/development-log/](docs/development-log/README.md); agent rules live in [AGENTS.md](AGENTS.md).

## Acknowledgements and Licenses

Blunderproof is licensed under **GNU GPL-3.0-or-later** ([LICENSE](LICENSE)) because `python-chess` (`GPL-3.0-or-later`) and `stockfish` (`GPL-3.0`) are copyleft dependencies. Full package-by-package license inventory and attributions are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

- [Stockfish](https://stockfishchess.org/) (`GPL-3.0`) — chess engine.
- [python-chess](https://python-chess.readthedocs.io/) (`GPL-3.0-or-later`) — move generation, PGN parsing, legality validation.
- [Lichess chess-openings](https://github.com/lichess-org/chess-openings) (`CC0-1.0`) — ECO TSV dataset (`3,870` lines).
- [chess.com Published-Data API](https://www.chess.com/news/view/published-data-api) — public archive game fetching.
- Fonts (`OFL-1.1`): Allura, Plus Jakarta Sans, DM Sans, Instrument Sans, IBM Plex Mono via `@fontsource*`.
- Board piece set (`MIT`): bundled via `react-chessboard` (`5.12.4`, Ryan Gregory piece set).

Blunderproof is an independent personal project and is not affiliated with or endorsed by chess.com, Lichess, or the Stockfish authors.

## Author

- Name: **Guruvesh Bachhav**
- GitHub: [github.com/Guruvesh03](https://github.com/Guruvesh03)
- Email: [bachhavguruvesh@gmail.com](mailto:bachhavguruvesh@gmail.com)
