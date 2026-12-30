# Openings Catalog & Personal Fit Ranking (`academy-catalog`)

## What was built

- **Database & Migration (`backend/alembic/versions/0002_openings_catalog.py`, `backend/app/db/models.py`)**:
  - Added `openings_catalog` (slugged `family_id`, `name`, `eco_codes_json`, `eco_range`, `entry_pgn`, `line_count`, `first_move_group`, `chooser`, `theory`, `style`, `level`, `tags_source`, `rare`, `has_gambit`, lazy cached `primer_status` / `primer_json`) and link table `openings_catalog_eco` (`epd` -> `family_id`).
  - Added optional `family_id` to `OpeningCourse` (`backend/app/openings/schema.py`) and linked `italian-giuoco-piano-basics.json` (`italian-game`) and `fried-liver-attack-both-sides.json` (`two-knights-defense`).
- **Deterministic Catalog Builder (`backend/app/openings/catalog.py`, `backend/app/cli.py`, `backend/app/main.py`)**:
  - `python -m app.cli build-catalog` groups the `3,865` ECO rows into `154` families (`44` curated, `110` derived, `3,865` links), promoting notable curated subfamilies (`Two Knights Defense`, `Evans Gambit`, `Smith-Morra Gambit`, `Albin Countergambit`, `Budapest Defense`).
  - Assigns `chooser` from shortest `entry_pgn` parity (`odd = white`, `even = black`) with exception overrides in `data/openings/overrides.yml` (`king-s-indian-defense`, `old-indian-defense`, `colle-system`, `four-knights-game`).
  - Matches `data/openings/tags.yml` case- and accent-insensitively with aliases and derives defaults (`low <15`, `medium 15-60`, `high >60`, `balanced`, `intermediate`) for untagged entries.
  - FastAPI lifespan runs `ensure_catalog_built` automatically after `ensure_eco_loaded`.
- **Unmatched seed rows from `data/openings/tags.yml`**:
  - `Jobava London System` (Lichess `data/eco/` names this system `Rapport-Jobava System`; printed by `build-catalog` so the mismatch stays explicit rather than silently guessed).
- **Preferences & Fit Scoring (`backend/app/core/settings_store.py`, `backend/config/openings_scoring.toml`, `backend/app/openings/fit.py`)**:
  - Added `preferred_style` (`none | solid | balanced | sharp`) and `theory_tolerance` (`low | medium | high`) plus rating band mapping (`<1000` beginner, `1000-1600` intermediate, `>1600` advanced).
  - Implemented 0–100 fit model (`Relevance 40`, `Struggle 20` when `>= 5` games blending score + analyzed error rate, `Practicality 25`, `Preference 15`), top-two-component factual reason sentences, role labels (`Learn first`, `Keep playing`, `Good fit, untried`, `Heavy theory`), and 4-slot Suggested Repertoire (`White`, `Black vs 1.e4`, `Black vs 1.d4`, `Black vs other` main + backup).
- **Variation Tree, Lazy Primers & Line Drills (`backend/app/openings/tree.py`, `backend/app/openings/primer.py`, `backend/app/api/openings.py`)**:
  - Added `GET /api/openings/catalog`, `GET /api/openings/catalog/{family_id}`, `GET /api/openings/catalog/{family_id}/tree`, `GET /api/openings/suggestion`, `POST /api/openings/catalog/{family_id}/primer`, and `GET/PUT /api/openings/preferences`.
  - Primers use `LlmGateway` lazily, reject illegal SAN sequences, validate traps against Stockfish (dropping unverified traps), cache in DB as `draft` (`"AI draft, unreviewed"`), respect daily caps, and degrade gracefully with no key configured.
  - Every tree node carries a deterministic SHA-256 `line_id` hash (`line:<sha256[:24]>`) for spaced-repetition line drills via `POST /api/openings/progress`.
- **Frontend (`OpeningsPage.tsx`, `CatalogBrowseView.tsx`, `CatalogFamilyDetail.tsx`, `CatalogExplorer.tsx`, `SettingsPage.tsx`)**:
  - Replaced static Academy index with Catalog (`For you`, `As White`, `Against 1.e4`, `Against 1.d4`, `Other`, `Gambits`, `Traps`, `All`), 4-slot Suggested Repertoire header, dense editorial rows in Midnight steel, Family Overview (Course link or Lazy Primer), interactive Variation Explorer board, `"Drill this line"` on any tree node, Your Games stats + review links, and Settings preference controls.

## Files added or modified

- Added: `backend/alembic/versions/0002_openings_catalog.py`, `backend/app/openings/catalog.py`, `backend/app/openings/fit.py`, `backend/app/openings/primer.py`, `backend/app/openings/tree.py`, `backend/config/openings_scoring.toml`, `backend/tests/test_openings_catalog.py`, `data/openings/overrides.yml`, `data/openings/tags.yml`, `docs/phases/academy-catalog.md`, `frontend/src/components/CatalogBrowseView.tsx`, `frontend/src/components/CatalogExplorer.module.css`, `frontend/src/components/CatalogExplorer.tsx`, `frontend/src/components/CatalogFamilyDetail.tsx`
- Modified: `backend/app/api/openings.py`, `backend/app/api/schemas.py`, `backend/app/api/settings.py`, `backend/app/cli.py`, `backend/app/core/settings_store.py`, `backend/app/db/models.py`, `backend/app/main.py`, `backend/app/openings/courses.py`, `backend/app/openings/schema.py`, `backend/tests/test_api_and_cli.py`, `data/openings/fried-liver-attack-both-sides.json`, `data/openings/italian-giuoco-piano-basics.json`, `docs/ARCHITECTURE.md`, `docs/CONTENT.md`, `frontend/src/lib/api.ts`, `frontend/src/pages/OpeningsPage.module.css`, `frontend/src/pages/OpeningsPage.tsx`, `frontend/src/pages/SettingsPage.tsx`

## How to run

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.cli migrate
.\.venv\Scripts\python.exe -m app.cli build-catalog
cd ..
.\backend\.venv\Scripts\python.exe scripts/dev.py
```

## How to verify

1. `cd backend; .\.venv\Scripts\python.exe -m app.cli build-catalog` -> outputs `154 families (44 curated, 110 derived), 3865 ECO links` and prints `Jobava London System` under `Unmatched seed rows`.
2. `cd backend; $env:STOCKFISH_PATH = "disabled"; .\.venv\Scripts\python.exe -m pytest -q` -> `84 passed, 1 skipped` (or `85 passed` with `STOCKFISH_PATH` configured).
3. `cd frontend; npm.cmd run build` -> passes cleanly with `0` TypeScript errors.
4. `.\backend\.venv\Scripts\python.exe scripts/check_contrast.py` -> contrast check passes for both Midnight steel and Frost.

## Deviations & known issues

- Branched `academy-catalog` from `design-midnight-steel` rather than `main` because the prompt instructs to follow `docs/DESIGN.md (Midnight steel)`, whose implementation lives on `design-midnight-steel`.
- Lichess ECO names the Jobava London system `Rapport-Jobava System`; left `Jobava London System` unaliased in `tags.yml` as designed so the unmatched seed report remains testable and explicit.
