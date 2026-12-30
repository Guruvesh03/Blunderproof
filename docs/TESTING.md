# Testing & Quality

## Running Tests Locally

### Backend (`pytest`)

```bash
cd backend
# Windows: .\.venv\Scripts\python.exe -m pytest -q
STOCKFISH_PATH="" python -m pytest -q
```

Native Stockfish integration tests (`test_stockfish_integration.py`) automatically skip when `STOCKFISH_PATH` is unset.

### Frontend (`vitest` & build)

```bash
cd frontend
npm test        # Vitest + jsdom unit tests
npm run build   # TypeScript check (tsc -b) + Vite production build
```

### Static & Generated Checks

```bash
python scripts/check_contrast.py          # WCAG contrast check for Midnight steel & Frost
python scripts/check_secrets.py           # Tracked file & git history secret scan
python scripts/generate_docs.py --check   # Verifies docs/API.md & docs/DATA_MODEL.md
python scripts/validate_courses.py        # Validates data/openings/*.json courses
ruff check backend scripts                # Python lint (E, F, I, B, UP)
ruff format --check backend scripts       # Python formatting check
```

## What CI Runs (`.github/workflows/ci.yml`)

- **Backend job** (Python 3.12): installs `.[dev]`, runs `ruff check`, `ruff format --check`, `python scripts/generate_docs.py --check`, and `python -m pytest -q` with `STOCKFISH_PATH=""`.
- **Frontend job** (Node 22): runs `npm ci`, `npm test`, and `npm run build`.

## What Is Not Tested Automatically

- Live `chess.com` network syncs (all fetcher tests use fixture responses).
- Live LLM provider calls (all gateway/explain tests use mocked HTTP responses).
- Full browser end-to-end flows and visual screenshot diffs (Playwright is optional and not installed in CI).
- Experimental hosted deployment (Postgres + browser WASM container).
