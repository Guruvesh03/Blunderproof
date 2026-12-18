# Blunderproof

> Turn your chess.com blunders into your training plan.

**Status: Phase 10 — Opening content pipeline (repertoire YAML, LLM draft generation, Stockfish validation)**

Blunderproof is a personal, fully free chess coach web app that runs locally. It analyzes your recent chess.com games or pasted PGNs with Stockfish and turns your mistakes into actionable training.

## Install Stockfish (Windows)

Stockfish is **GPLv3** and is **not bundled** in this repository.

1. Download the Windows build (e.g. `stockfish-windows-x86-64-avx2.zip` or `universal`) from [stockfishchess.org/download](https://stockfishchess.org/download/).
2. Unzip it to a folder on your machine (for example `D:\Coding Projects\stockfish`).
3. Copy `.env.example` to `.env` in the repository root and set `STOCKFISH_PATH` to the extracted `.exe` (or the folder containing it):

```env
STOCKFISH_PATH=D:\Coding Projects\stockfish\stockfish-windows-x86-64-universal.exe
```

4. Verify your setup from `backend/`:

```powershell
.\.venv\Scripts\python.exe -m app.cli doctor
```

## Run the backend

From the repository root, copy `.env.example` to `.env` and fill in `CHESSCOM_USERNAME`, `CHESSCOM_USER_AGENT`, and `STOCKFISH_PATH`.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m app.cli migrate
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Useful CLI & test commands:

```powershell
# From repository root: download Lichess ECO TSVs (CC0) into data/eco/
.\backend\.venv\Scripts\python.exe scripts/fetch_eco.py

# List available LLM model IDs for providers with API keys in .env
.\backend\.venv\Scripts\python.exe scripts/list_models.py

# From backend/: load ECO data, inspect Stockfish, import & analyze games
.\.venv\Scripts\python.exe -m app.cli load-eco
.\.venv\Scripts\python.exe -m app.cli doctor
.\.venv\Scripts\python.exe -m app.cli import-pgn tests/fixtures/opera_game.pgn --username "Paul Morphy"
.\.venv\Scripts\python.exe -m app.cli analyze --game 1
.\.venv\Scripts\python.exe -m app.cli reclassify --game 1
.\.venv\Scripts\python.exe -m app.cli sync --limit 25 --time-class blitz
.\.venv\Scripts\python.exe -m pytest -v
```

API docs are available at `http://127.0.0.1:8000/docs` once `uvicorn` is running.

## Run the frontend

From `frontend/` (with the backend running on port `8000` so Vite's `/api` proxy works):

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

Open `http://127.0.0.1:5173`. To verify production compilation:

```powershell
npm.cmd run build
```

*(Note: on Windows PowerShell where `npm.ps1` is restricted by execution policy, use `npm.cmd`.)*

### Piece Set Attribution

- **Standard Vector Piece Set**: `defaultPieces` from [`react-chessboard`](https://github.com/Clariity/react-chessboard) (MIT License, by Ryan Gregory), wrapped in `frontend/src/components/PieceSet.tsx` so it can be swapped independently.

## What it does

- **Game review**: Board-synced move-by-move review with Stockfish evaluations and clear move explanations.
- **Blunder pattern analysis**: Cross-game detection of recurring blunder patterns across your recent games.
- **Timed drills**: Interactive, timed training drills built directly from your own past blunders.
- **Openings academy**: Opening courses and common traps tailored to your games.

## Tech stack

- **Backend**: Python 3.11+, FastAPI, python-chess, SQLAlchemy, SQLite, Stockfish (via UCI subprocess)
- **Frontend**: React, Vite, chess.js, react-chessboard, Recharts
- **LLM**: OpenAI-compatible provider chain with fail-fast fallback and database caching (server-side only)

## License & Engine Notice

This project is licensed under the MIT License — see [LICENSE](LICENSE) for details.

**Note on Stockfish**: Stockfish is licensed under **GPLv3** and is **NOT bundled** with this repository. You will need to download or install Stockfish separately on your machine and point `STOCKFISH_PATH` in `.env` to your local binary.
