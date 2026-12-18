# Feature: Opening Practice Engine (`opening-practice`)

## What was built

- **Persistence & Migration (`backend/alembic/versions/0003_opening_practice.py`, `backend/app/db/models.py`)**:
  - Added `practice_sessions` storing active and historical practice games (`family_id` FK -> `openings_catalog`, selected variation line, `user_side`, `difficulty`, `mode`, full move log, `opening_ply_index`, `opening_completed`, `deviations_json`, monotonic `state_version` concurrency guard, optional multi-variation queue, and cached `report_json`).
- **Configurable-Strength Engine (`backend/app/engine/base.py`, `backend/app/engine/stockfish.py`)**:
  - Defined 5 real difficulty profiles (`beginner` ~900, `casual` ~1350, `club` ~1650, `strong` ~2000, `master` Full) mapped to Stockfish `Skill Level` (1–20), `UCI_LimitStrength`, `UCI_Elo` (1320–3190), depth, and movetime.
  - `StockfishEvaluator.play_move` acquires the singleton `RLock`, applies strength settings temporarily for opponent moves, and restores full-strength defaults (`Skill Level=20`, `UCI_LimitStrength=False`) in `finally:`.
- **Opening Practice Service & Endpoints (`backend/app/practice/service.py`, `backend/app/api/practice.py`)**:
  - Reads variations directly from `openings_catalog` via `build_family_tree` (`tree.py`) + linked validated course notes (`courses.py`), validating every SAN move from move 1 using `python-chess`.
  - **Exact Opening Move Enforcement**: computer automatically plays exact forced moves from the selected line while inside `in_opening`; `/engine-move` explicitly returns `409 Conflict` while inside the opening so Stockfish never overrides book lines.
  - **Deviation Handling**: detects non-matching legal user moves via `chess.Move` equality, pauses in `status="deviated"`, shows expected move in Guided mode (or on reveal in Challenge mode), and offers **Retry position**, **Continue free play**, or **Restart variation**.
  - **Seamless Full-Game Transition**: preserves exact FEN, castling rights, en passant, halfmove clock, and full move history once all opening plies finish (`status="free_play"`, `phase="engine"`), then continues against Stockfish with `state_version` conflict checks + `AbortController` to block stale/overlapping engine responses.
  - **Post-Game Report & Recommendations**: computes honest reports (opening completion, deviations, Stockfish-evaluated opening inaccuracies when available without fabricating metrics, key positions, improvements) and game-history-backed recommendations via `/api/practice/recommendations`.
- **Frontend (`PracticePage.tsx`, `PracticeGameView.tsx`, `CatalogBrowseView.tsx`, `CatalogFamilyDetail.tsx`, `CatalogExplorer.tsx`, `AppShell.tsx`, `App.tsx`)**:
  - Added `/practice` route in the Midnight steel / Frost design system with searchable ECO catalog, configuration panel (`specific` / `random` / `all`, side `white` / `black` / `random`, difficulty, `guided` / `challenge`), live board with pawn promotion bar, Undo / Restart / Resign / Claim Draw / Flip controls, deviation recovery actions, variation switcher, move list, post-game report, practice history, and Academy deep links (`Practice this opening`, `Practice game`, row `Practice`).

## Tests run

- `cd backend; .\.venv\Scripts\python.exe -m pytest -q`: verifies all 14 scenarios in `tests/test_practice_engine.py` plus live `StockfishEvaluator.play_move` integration in `tests/test_stockfish_integration.py`.
- `cd frontend; npm.cmd run build`: verifies clean TypeScript compilation (`tsc -b`) and split Vite production bundle.

## Deviations & known limitations

- Branched `opening-practice` from `academy-catalog` (`84c7341`) so it builds cleanly on top of the Midnight steel palette and ECO catalog tables without modifying `main`.
- Practice session post-game inaccuracy analysis evaluates user moves inside the opening sequence (`<= 16` opening moves at depth 10) for snappy interactive response on an 8 GB Windows laptop; full-game deep analysis remains in the background analysis queue for imported games.
