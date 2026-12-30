## Summary

- What changed and why?

## Scope & Checklist

- [ ] Targets the appropriate feature or fix branch (not directly on `main`).
- [ ] No secrets, `.env`, `*.db`, `providers.toml`, or engine binaries committed.
- [ ] UI changes follow `docs/DESIGN.md` (Midnight steel and Frost tokens).
- [ ] Regenerated `docs/API.md` and `docs/DATA_MODEL.md` if models or routes changed (`python scripts/generate_docs.py`).
- [ ] Tests and checks run locally:
  - [ ] `ruff check backend scripts` and `ruff format --check backend scripts`
  - [ ] `python scripts/generate_docs.py --check`
  - [ ] `python -m pytest -q` (from `backend/`, `STOCKFISH_PATH=""`)
  - [ ] `npm test` and `npm run build` (from `frontend/`)
