# Blunderproof: agent rules

## Project
Personal chess coach web app. Input: recent chess.com games (public API, only the last N games,
N configurable, default 25) or pasted PGN. Output: board-synced game review, per-move
explanations, cross-game blunder patterns, timed drills from my own blunders, openings academy.
Everything must run free and locally.

## Stack
Backend: Python 3.11+, FastAPI, python-chess, SQLAlchemy, SQLite. Stockfish via UCI subprocess.
Frontend: React + Vite, chess.js, react-chessboard, recharts.
LLM: OpenAI-compatible provider chain with fail-fast fallback and DB caching.
Never call an LLM or hold an API key in the frontend.

## Rules
- Never commit secrets, .env, *.db, or engine binaries. Read config from environment variables.
- LLMs never receive a raw board alone. They receive structured engine facts, and every move they
  mention is validated with python-chess before display.
- Import and analysis are separate steps. Analysis runs in a background queue with status tracking.
- Work in small steps. After each completed task: run tests/lint, then commit with a conventional
  message (feat:, fix:, chore:, docs:) and push.
- Work on the branch named for the current phase (e.g. phase-01-skeleton). Never push directly to main
  after the initial scaffold commit.
- Keep docs/ROADMAP.md updated. Never start the next phase unless I ask.
- Prefer simple, readable code. Type hints and short docstrings. No unnecessary dependencies.

## Machine
Windows laptop, 8 GB RAM. Keep memory modest. Prefer Python scripts over shell-specific commands.

## Phase workflow (every phase)
1. Read AGENTS.md, docs/ARCHITECTURE.md, docs/DESIGN.md (for any frontend work), docs/ROADMAP.md and
   every file in docs/development-log/.
2. git checkout main; git pull; git checkout -B <phase branch name> .
3. Implement ONLY the requested phase. If the repo differs from what the docs assume, adapt and record
   the deviation. Update docs/ARCHITECTURE.md if the data model or API changed.
4. Write tests, run them, and make the app runnable.
5. Write docs/development-log/phase-NN.md with: what was built, files, how to run, how to verify, deviations,
   known issues, and what the next phase must know.
6. Tick the phase in docs/ROADMAP.md, commit with conventional messages, push the branch.
7. Print a short "How to verify" checklist for me. Do not merge to main. Do not start the next phase.

## UI rule
All frontend work must follow docs/DESIGN.md. Before finishing a frontend phase, check your own output
against the "Banned" list and fix violations.
