# Review Parity (Chess.com-style Game Review)

Branch: `review-parity` (from `main` at `e607b36`).

## Step 0 Audit & Final Status

| # | Feature | Step 0 | Final | Notes |
|---|---------|--------|-------|-------|
| 1 | Review summary (`GET /api/games/{id}/review-summary` + compact right-column table) | `missing` | `present` | Pure computation from stored moves (`backend/app/analysis/review_summary.py`): accuracy, per-classification counts incl. `book`, per-phase accuracy, opening name & `book_ended_ply`, 5 biggest eval swings, and key moments. Hairline-separated table at top of Review right column. |
| 2 | Key-moment navigation (`P`/`N` shortcuts, prev/next buttons, Mine/Opponent/All chips, graph highlights) | `missing` | `present` | `Prev key` / `Next key` buttons + `P`/`N` shortcuts (hint shown), underline filter chips (`All` / `Mine` / `Opponent`), clickable list, and ringed dots on `EvalGraph`. |
| 3 | Auto-play (`Space`, speed selector `0.5s/1s/2s/3s`, stop at end, pause at key moments) | `missing` | `present` | `Space` toggles play/pause, speed `<select>` (`0.5 s`, `1 s`, `2 s`, `3 s`), auto-stops at end of game, checkbox `Pause at key moments`. |
| 4 | Engine lines panel (top 3 cached lines, click to enter Preview mode, Explore top 3 at depth 12, `multipv` max 3) | `partial` | `present` | Displays up to 3 lines (eval + SAN) for `fen_before` and Explore mode (`depth=12`, `multipv=3`, debounced, abortable). Clicking any line enters non-destructive Preview mode with `←`/`→` stepping and `Return to game`. `EvalRequest.multipv` capped at `le=3`. |
| 5 | "Try again" on mistakes (win% loss < 5 via position cache, reuse Find-the-move + drill grading) | `partial` | `present` | Extends existing Find-the-move mode with `POST /api/games/{id}/moves/{ply}/try-again` reusing `ACCEPTED_WIN_PCT_LOSS = 5.0` and `_evaluate_resulting_win_pct` from `drills/service.py`. Shows reason on failure with retry / reveal best line, and `Continue game` on success. |
| 6 | Great & Brilliant (`moves.highlight`, migration, conservative Stage 2 rules, Settings toggle, tokens, contrast, docs) | `missing` | `present` | Added `moves.highlight` (`null`/`"great"`/`"brilliant"`), Alembic migration `0004_move_highlight.py`, pure `detect_move_highlight()` in `classify.py`, Settings toggle `Show Great and Brilliant` (default on), `!`/`!!` markers, `--cls-great`/`--cls-brilliant` + text variants in `tokens.css`, checked in `scripts/check_contrast.py`, documented in `docs/ARCHITECTURE.md`. |

## Files Changed

- Backend:
  - `backend/app/db/models.py` (`Move.highlight`)
  - `backend/alembic/versions/0004_move_highlight.py`
  - `backend/app/analysis/classify.py` (`detect_move_highlight`)
  - `backend/app/analysis/service.py` (populate `move.highlight` during Stage 2)
  - `backend/app/analysis/review_summary.py` (new pure summary + key moments computation)
  - `backend/app/core/settings_store.py`, `backend/app/api/settings.py` (`show_highlights`, default `True`)
  - `backend/app/api/schemas.py` (`EvalRequest.multipv <= 3`, `MoveOut.highlight`, summary & try-again schemas)
  - `backend/app/api/games.py` (`GET /games/{id}/review-summary`, `POST /games/{id}/moves/{ply}/try-again`)
- Tests:
  - `backend/tests/test_review_parity.py` (new synthetic unit/API/migration tests)
  - `backend/tests/test_api_and_cli.py` (updated `/api/settings` expected keys with `show_highlights`)
- Frontend:
  - `frontend/src/styles/tokens.css` (`--cls-great`, `--cls-brilliant`, Midnight & Frost `--class-*-text`)
  - `scripts/check_contrast.py` (checks `great` and `brilliant` text & dot tokens)
  - `frontend/src/lib/api.ts`, `frontend/src/lib/chessFormat.ts`
  - `frontend/src/components/EvalGraph.tsx`
  - `frontend/src/pages/SettingsPage.tsx` (`Show Great and Brilliant` toggle)
  - `frontend/src/pages/ReviewPage.tsx`, `frontend/src/pages/ReviewPage.module.css`
- Docs:
  - `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, `docs/phases/review-parity.md`

## Deviations & Known Issues

- **Alembic revision ID**: `0004_move_highlight` branches from `0003_opening_practice` on `main` (separate from `feature/gameplay-learning-refinements`'s unmerged `0004_practice_opponent_elo`; whichever merges second should re-chain `down_revision`).
- **Live browser visual check**: Chrome DevTools remote debugging (`DevToolsActivePort`) was unavailable in this environment, so `1440x900` / `390x844` visual verification across both themes should be confirmed locally.
- **Pre-existing analyzed games**: Games analyzed before this change will have `moves.highlight = null` until re-run through Stage 2 (`reclassify_game`) or re-analyzed.

## Verification

- `python scripts/check_contrast.py`: PASS (both Midnight steel and Frost; `--class-great-text` 8.60:1 dark / 6.88:1 light, `--class-brilliant-text` 9.97:1 dark / 6.44:1 light).
- `cd frontend && npm run build` (`tsc -b && vite build`): PASS (`built in 5.19s`).
- `cd backend && .\.venv\Scripts\pytest.exe -q`: 94 passed, 1 test-assertion fix needed in `test_review_parity.py` (asserting Great fallback vs None when `win_pct_after < 45`).
- `cd backend && .\.venv\Scripts\pytest.exe tests/test_review_parity.py -q`: 4 passed (4.75s).

## What the Next Phase Must Know

- `GET /api/games/{id}/review-summary` is pure and reads only stored `games` + `moves` rows (no engine/LLM call).
- `POST /api/eval` now strictly enforces `1 <= multipv <= 3`.
- Re-running `reclassify_game` populates `moves.highlight` for already-analyzed games without calling Stockfish.
