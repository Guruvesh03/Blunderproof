# Blunderproof

**Turn your chess.com blunders into your training plan.**

Blunderproof is a personal, local-first chess coach built for blitz players who want concrete answers instead of generic advice. It pulls your recent games from the Chess.com public API or pasted PGNs, evaluates every position locally with Stockfish, classifies each move using win-probability loss, tags the exact tactical or positional cause behind your mistakes, tracks time trouble, drills your own blunders back to you under spaced repetition, and pairs your actual opening results with engine-verified opening courses and trap trainers.

## Features

- **Games & Sync**: Fetch the last *N* qualifying games from Chess.com or import multi-game PGNs with full clock (`[%clk]`) parsing and URL deduplication.
- **Board-Synced Review**: Step move-by-move through any game with a Win% evaluation bar, eval graph, clock chart, deterministic fact-backed explanations, interactive **Explore** (what-if) analysis, and annotated PGN export.
- **Blunder Taxonomy & Patterns**: Classify every inaccuracy, mistake, or blunder (`missed_mate`, `hung_piece`, `ignored_threat`, `missed_capture`, `walked_into_tactic`, `back_rank`, `king_safety`, `other`), aggregate recurring leaks across games, and surface a data-backed training focus.
- **Clock & Time-Trouble Analytics**: Track time spent per move by game phase and measure mistake rates across remaining clock buckets (`>40%`, `20–40%`, `10–20%`, `<10%`).
- **Validated Coach Notes (Optional LLM)**: Batched game explanations, deeper per-move breakdowns, and free-form position Q&A over an OpenAI-compatible provider chain (`providers.toml`), with strict `python-chess` move-legality validation before display. Works offline on deterministic templates if no keys are configured.
- **Blunder Drills**: Timed or untimed Leitner spaced-repetition drills generated from your own mistakes, scored by resulting Win% loss against Stockfish's best move.
- **Openings Report & Academy**: Personal win/score/book-exit report by opening family alongside structured courses with Learn, Trap ("Spring it" / "Avoid it"), and Drill modes.
- **Optional Browser WASM Mode**: Run Stockfish in a Web Worker (`ENGINE_MODE=browser`) with Postgres and optional `APP_TOKEN` auth when preparing a free-tier hosted deployment.

## Screenshots

Place UI captures (for example `review-desktop.png`, `patterns-desktop.png`, `drills-desktop.png`) in [`docs/screenshots/`](docs/screenshots/) to showcase the Midnight steel & Frost themes.

## Windows Quick Start

### Prerequisites

- Python 3.11+ (`python --version`)
- Node.js 20+ and npm (`node --version`, `npm --version`)
- Local [Stockfish](https://stockfishchess.org/download/) binary (Windows x64 AVX2/SSE build, unpacked outside the repo)

### 1. Configure environment

```powershell
Copy-Item .env.example .env
```

Set `CHESSCOM_USERNAME` and point `STOCKFISH_PATH` in `.env` to your local binary, for example:

```env
STOCKFISH_PATH=D:\Coding Projects\stockfish\stockfish-windows-x86-64-avx2.exe
```

*(Optional)* For Coach Notes, copy `backend/config/providers.example.toml` to `backend/config/providers.toml`, set your chosen provider's model ID (discover available models with `.\backend\.venv\Scripts\python.exe scripts/list_models.py`), and add its API key to `.env`.

### 2. Backend setup & database migration

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m app.cli migrate
```

Verify Stockfish is reachable:

```powershell
.\.venv\Scripts\python.exe -m app.cli doctor
```

*(Optional)* Recompute ECO opening labels and `is_book` flags on previously imported games without re-running Stockfish (CC0 Lichess ECO TSVs in `data/eco/` also auto-load on app startup when the `eco` table is empty):

```powershell
.\.venv\Scripts\python.exe -m app.cli rebook --all
```

### 3. Frontend install

```powershell
cd ..\frontend
npm.cmd ci
cd ..
```

### 4. Start backend + frontend together

From the repository root:

```powershell
.\backend\.venv\Scripts\python.exe scripts/dev.py
```

- **Frontend UI**: `http://127.0.0.1:5173`
- **Backend API & Swagger docs**: `http://127.0.0.1:8000/docs`

### Running tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
```

```powershell
cd frontend
npm.cmd run build
```

## Architecture Summary

Blunderproof splits import, engine evaluation, analysis, explanation, and UI into distinct stages (see [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) and [`docs/DESIGN.md`](docs/DESIGN.md)):

1. **Ingestion (`backend/app/fetcher/`)**: Pulls Chess.com monthly archives newest-first or parses pasted PGNs via `python-chess`, persisting games and per-ply clocks in SQLite (`data/chess.db`) or Postgres.
2. **Evaluation (`backend/app/engine/` or `frontend/src/engine/wasmEngine.ts`)**: Computes multi-PV Stockfish evaluations cached in `positions` by `(fen, depth)`.
3. **Pure Analysis (`backend/app/analysis/`)**: Converts multi-PV evaluations into Win%, move classifications, game phase, blunder taxonomy, clock stats, cross-game patterns, and deterministic templated coaching lines.
4. **LLM Gateway & Drills/Openings (`backend/app/llm/`, `app/explain/`, `app/drills/`, `app/openings/`)**: Adds cached, move-validated coaching notes, Leitner drill queues, and validated opening courses (`docs/CONTENT.md`).
5. **Frontend (`frontend/src/`)**: React + Vite + TypeScript SPA styled strictly with CSS Modules and CSS custom properties ("Midnight steel" / "Frost" design system), code-split per route with `React.lazy`.

See [`docs/DEPLOY.md`](docs/DEPLOY.md) for browser-engine deployment notes and pre-public secret checking (`scripts/check_secrets.py`).

## Licenses & Attribution

- **Application Code**: MIT License (`LICENSE`).
- **Stockfish (Native & Browser WASM)**: Licensed under **GPLv3**. Stockfish binaries are **not** bundled or tracked in git; download native binaries from [stockfishchess.org](https://stockfishchess.org/). When serving the `stockfish` npm package in `browser` mode, ensure GPLv3 source disclosure requirements are honored (details in [`docs/DEPLOY.md`](docs/DEPLOY.md)).
- **ECO Openings Data (`data/eco/*.tsv`)**: Derived from `lichess-org/chess-openings` under the **CC0 1.0 Public Domain** dedication.
- **Chess Piece Set (`standard`)**: `react-chessboard` Standard Vector Set by Ryan Gregory, MIT License (isolated in [`frontend/src/components/PieceSet.tsx`](frontend/src/components/PieceSet.tsx)).
