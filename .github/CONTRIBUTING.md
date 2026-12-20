# Contributing to Blunderproof

Thanks for contributing. Blunderproof is a local-first, GPL-3.0-or-later personal chess coach. Keep changes small, well-tested, and grounded in `docs/ARCHITECTURE.md` and `docs/DESIGN.md`.

## Local Setup

```bash
# Backend
python -m venv backend/.venv
backend/.venv/bin/pip install -e "./backend[dev]"   # Windows: backend\.venv\Scripts\pip.exe install -e "./backend[dev]"

# Frontend
cd frontend && npm ci
```

See `README.md` Quick Start for demo mode (`seed-demo`) and full Stockfish setup.

## Checks Before Opening a PR

```bash
ruff check backend scripts
ruff format --check backend scripts
python scripts/generate_docs.py --check
python scripts/check_secrets.py
python scripts/check_contrast.py
cd backend && STOCKFISH_PATH="" python -m pytest -q
cd frontend && npm test && npm run build
```

## Conventions

- **Commits**: Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`, `style:`, `test:`).
- **Branches**: Work on a feature/fix branch; do not push directly to `main`.
- **Database changes**: Add an Alembic migration in `backend/alembic/versions/` and regenerate docs with `python scripts/generate_docs.py`.
- **UI**: Follow `docs/DESIGN.md` tokens for both Midnight steel and Frost themes. No external UI component library.
- **LLMs**: Never call an LLM or store API keys in the frontend. Every move mentioned in LLM output must be validated with `python-chess`.
- **Scope**: Keep PRs focused. Avoid unrelated formatting diffs inside feature commits.
