# Blunderproof

> Turn your chess.com blunders into your training plan.

**Status: scaffolding**

Blunderproof is a personal, fully free chess coach web app that runs locally. It analyzes your recent chess.com games or pasted PGNs with Stockfish and turns your mistakes into actionable training.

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
