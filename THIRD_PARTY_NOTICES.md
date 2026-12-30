# Third-Party Notices

Blunderproof is licensed under **GNU General Public License v3.0 or later (`GPL-3.0-or-later`)** because it depends on `python-chess` (`GPL-3.0-or-later`) and optionally distributes/runs Stockfish (`GPL-3.0`). See [`LICENSE`](./LICENSE) for the full GPL-3.0 text.

## Backend Python Dependencies (measured from `backend/.venv` pip metadata)

| Package | Version | License | Notes |
|---------|---------|---------|-------|
| `chess` (`python-chess`) | 2.0.0 | GPL-3.0-or-later | Copyleft; drives the repository's GPL-3.0-or-later license. |
| `psycopg` / `psycopg-binary` | 3.3.10 | LGPL-3.0-only | Used only for optional PostgreSQL URLs (hosted mode). Compatible with GPL-3.0. |
| `fastapi` | 0.168.1 | MIT | Web framework. |
| `starlette` | 1.10.0 | BSD-3-Clause | ASGI toolkit used by FastAPI. |
| `uvicorn` | 0.58.0 | BSD-3-Clause | ASGI server. |
| `SQLAlchemy` | 2.1.10 | MIT | ORM and database layer. |
| `alembic` | 1.20.1 | MIT | Schema migrations. |
| `httpx` | 0.29.0 | BSD-3-Clause | HTTP client for chess.com API and LLM gateway. |
| `pydantic` / `pydantic-core` | 2.14.4 / 2.50.5 | MIT | Request/response validation. |
| `pydantic-settings` | 2.16.4 | MIT | Environment configuration. |
| `PyYAML` | 6.0.5 | MIT | Reading `data/openings/*.yml`. |
| `pytest` (dev) | 9.2.0 | MIT | Test runner. |
| `ruff` (dev) | installed via pip | MIT | Python linter and formatter. |

## Frontend Node Dependencies (measured from `frontend/node_modules` package.json metadata)

| Package | Version | License | Notes |
|---------|---------|---------|-------|
| `stockfish` | 19.0.2 | GPL-3.0 | Optional browser WASM engine (`ENGINE_MODE=browser`). Copyleft; source at https://github.com/official-stockfish/Stockfish and https://github.com/nmrugg/stockfish.js. |
| `chess.js` | 1.4.0 | BSD-2-Clause | Client-side move validation. |
| `react` / `react-dom` | 19.3.1 | MIT | UI runtime. |
| `react-router-dom` | 7.18.8 | MIT | Client routing. |
| `react-chessboard` | 5.12.4 | MIT | Board component and default vector piece set (Ryan Gregory). |
| `recharts` | 2.15.4 | MIT | Eval, clock, and pattern charts. |
| `@fontsource-variable/plus-jakarta-sans` | 5.3.1 | OFL-1.1 | Display font family (self-hosted). |
| `@fontsource-variable/dm-sans` | 5.3.1 | OFL-1.1 | UI font family (self-hosted). |
| `@fontsource/instrument-sans` | 5.3.1 | OFL-1.1 | Body/explanation font family (self-hosted). |
| `@fontsource/ibm-plex-mono` | 5.3.2 | OFL-1.1 | Monospace font family (self-hosted). |
| `@fontsource/allura` | 5.3.1 | OFL-1.1 | Brand wordmark script font (self-hosted). |
| `typescript` (dev) | 5.9.3 | Apache-2.0 | Compiler / type checker. |
| `vite` (dev) | 6.4.6 | MIT | Dev server and bundler. |
| `vitest` (dev) | 5.1.2 | MIT | Frontend unit test runner. |
| `jsdom` (dev) | 31.3.0 | MIT | DOM test environment. |
| `@testing-library/react` (dev) | 16.3.3 | MIT | React test utilities. |

## Assets & External Data

- **Piece set**: `react-chessboard` Standard Vector Set, **MIT**, attribution: Ryan Gregory (`frontend/src/components/PieceSet.tsx`).
- **Fonts**: All five self-hosted font families are licensed under **SIL Open Font License 1.1 (`OFL-1.1`)** via `@fontsource*` packages.
- **ECO opening dataset (`data/eco/*.tsv`)**: Lichess `chess-openings` dataset (`https://github.com/lichess-org/chess-openings`), **CC0-1.0** public domain dedication.
- **External Stockfish binary (not committed)**: Downloaded separately by the user under **GPL-3.0** from https://stockfishchess.org/download/ (source: https://github.com/official-stockfish/Stockfish).
- **chess.com Published-Data API**: External read-only public endpoint used at runtime when the user runs `sync`. No affiliation or endorsement.

## License Compatibility Notes

- **Relicense from MIT to GPL-3.0-or-later**: Required because `python-chess` (`GPL-3.0-or-later`) and `stockfish` (`GPL-3.0`) are copyleft. No other license conflicts detected (`MIT`, `BSD-2-Clause`, `BSD-3-Clause`, `Apache-2.0`, `LGPL-3.0-only`, and `OFL-1.1` are compatible with GPL-3.0).
- Blunderproof is not affiliated with, sponsored by, or endorsed by chess.com, Lichess, or the Stockfish authors.
