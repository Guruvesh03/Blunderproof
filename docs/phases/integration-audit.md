# Final Integration & Quality Audit (`integration-audit`)

## Summary of fixes & consolidations

- **Drills & Analysis PV compatibility (`backend/app/drills/service.py`)**:
  - Consolidated `_parse_best_line` to reuse `_best_pv_from_move` from `app.analysis.service` so `best_line_json` multi-PV dicts produced by Stockfish/browser uploads produce clean UCI PV arrays instead of stringified Python dicts.
- **Threefold & Fivefold Repetition Accuracy (`backend/app/practice/service.py`)**:
  - Added `_board_from_moves(moves_list, fallback_fen)` to preserve `move_stack` and repetition history across `_serialize_session`, `submit_user_move`, `apply_engine_move_to_session`, and `claim_draw_practice_session`, enabling accurate threefold repetition draw claims and automatic fivefold draws.
- **FastAPI Engine Error Handling (`backend/app/main.py`)**:
  - Registered global exception handlers for `StockfishNotConfiguredError` and `StockfishError` returning clean HTTP `503` JSON responses even when raised during `Depends(get_evaluator)` resolution (`/api/eval`, `/api/practice/sessions/{id}/engine-move`).
- **Catalog <-> Report <-> Practice Linking & Performance (`eco.py`, `fit.py`, `api/openings.py`, `report.py`, `practice/service.py`)**:
  - Added `fen_to_epd` no-en-passant fast path (`parts[3] == "-"`), eliminated redundant `load_all_courses` disk parses per `/catalog` and `/catalog/{family_id}` request, switched family chooser lookup in `fit.py` from linear scan to dict lookup, and reused pre-validated `node["fen"]` in `list_family_variations`.
  - Added `matching_family_id` on `OpeningReportRowOut` (`GET /api/stats/openings`) and linked rows in "Your openings" to Catalog detail and Opening Practice.
- **Frontend Integration Fixes (`ReviewPage.tsx`, `GamesPage.tsx`, `OpeningsPage.tsx`, `PracticePage.tsx`, `PracticeGameView.tsx`)**:
  - Fixed React Rules of Hooks ordering violation in `ReviewPage.tsx` (`bestArrowColor = useMemo(...)` moved above conditional early returns).
  - Paginated `GamesPage.tsx` browser-mode "Analyze recent N" fetches in chunks of 100 to match `GET /api/games` (`le=100`) instead of returning 422 when `N > 100`.
  - Decoupled `PracticePage.tsx` variation loading (`[selectedFamilyId]`) from catalog search/filtering, preserved user side selection across searches, initialized default `chooser` side when navigating from Academy, fixed ECO volume query filtering, and linked practice history rows back to `/openings?family=...`.
  - Stabilized `PracticeGameView.tsx` `difficultiesRef` inside `triggerEngineTurn` and disabled `Undo` when already at the starting decision point.

## Verification

- `cd backend; .\.venv\Scripts\python.exe -m pytest -q`: runs full test suite including new drills PV-dict integration test, threefold-repetition draw test, and missing-Stockfish 503 test.
- `cd frontend; .\node_modules\.bin\tsc.cmd --noEmit; npm.cmd run build`: clean TypeScript check (`0` errors) and split Vite production build.
- `.\backend\.venv\Scripts\python.exe scripts/check_contrast.py`: verified WCAG 4.5:1 / 3:1 ratios across `midnight` and `frost`.
- `.\backend\.venv\Scripts\python.exe scripts/check_secrets.py`: verified zero leaked secrets across tracked files and git history.
