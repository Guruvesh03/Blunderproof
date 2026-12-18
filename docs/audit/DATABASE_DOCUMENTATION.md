# Blunderproof — Database Documentation

## 1. Migrations & Seeding

- **Migration Chain** (`backend/alembic/versions/`):
  1. `0001_initial_schema`: Creates `settings`, `games`, `moves`, `positions`, `explanations`, `analysis_jobs`, `llm_usage`, `drills`, `drill_reviews`, `opening_progress`, `eco`.
  2. `0002_openings_catalog`: Creates `openings_catalog` and `openings_catalog_eco` (`epd` -> `eco.epd`, `family_id` -> `openings_catalog.family_id`).
  3. `0003_opening_practice`: Creates `practice_sessions` (`family_id` -> `openings_catalog.family_id`).
- **Auto-Seeding on Startup** ([main.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/main.py)): `ensure_eco_loaded(db)` imports `data/eco/*.tsv` when `eco` is empty; `ensure_catalog_built(db)` runs `build_catalog(db)` when `openings_catalog` is empty.
- **SQLite Pragmas** ([session.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/db/session.py)): Executes `PRAGMA foreign_keys=ON` on SQLite connections so `ON DELETE CASCADE` works identically to PostgreSQL.
- **Observed Live Counts in `data/chess.db`**: `games: 51`, `moves: 2898`, `positions: 2738`, `explanations: 269`, `analysis_jobs: 50`, `drills: 0`, `eco: 3865`, `openings_catalog: 154`, `openings_catalog_eco: 3865`, `practice_sessions: 0`, `opening_progress: 0`.

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    settings {
        string key PK
        text value
    }

    games {
        int id PK
        string source
        string external_id UK
        datetime played_at
        string time_class
        string my_color
        string result
        string eco
        string opening_name
        text pgn
        string analysis_status
        float accuracy_me
        float accuracy_opp
    }

    moves {
        int id PK
        int game_id FK
        int ply
        string san
        string uci
        string fen_before
        string fen_after
        bool is_book
        string classification
        string blunder_category
        text facts_json
        text template_text
    }

    positions {
        string fen PK
        int depth PK
        text multipv_json
        datetime created_at
    }

    explanations {
        int id PK
        int game_id FK
        int ply
        string kind
        string provider
        string model
        string input_hash UK
        text text
    }

    analysis_jobs {
        int id PK
        int game_id FK
        int depth
        string status
        float progress
        text error
    }

    llm_usage {
        string date PK
        string provider PK
        int requests
        int tokens_in
        int tokens_out
    }

    drills {
        int id PK
        int game_id FK
        int ply
        string fen
        string side_to_move
        text solution_json
        string category
    }

    drill_reviews {
        int id PK
        int drill_id FK
        datetime due_at
        int box
        int attempts
        int successes
    }

    eco {
        string epd PK
        string code
        string name
        text pgn
    }

    openings_catalog {
        string family_id PK
        string name
        string eco_range
        text entry_pgn
        int line_count
        string first_move_group
        string chooser
        string theory
        string style
        string level
        string primer_status
        text primer_json
    }

    openings_catalog_eco {
        string epd PK
        string family_id FK
    }

    opening_progress {
        string line_id PK
        datetime due_at
        int box
        int attempts
        int successes
    }

    practice_sessions {
        int id PK
        string family_id FK
        string variation_id
        string variation_name
        string user_side
        string difficulty
        string mode
        string status
        string phase
        string current_fen
        int state_version
        text report_json
    }

    games ||--o{ moves : "has plies"
    games ||--o{ analysis_jobs : "queued jobs"
    games |o--o{ explanations : "cached notes"
    games ||--o{ drills : "extracted from"
    drills ||--|| drill_reviews : "Leitner schedule"
    eco ||--|| openings_catalog_eco : "mapped EPD"
    openings_catalog ||--o{ openings_catalog_eco : "contains lines"
    openings_catalog ||--o{ practice_sessions : "practiced in"
```

---

## 3. Table Catalog (`backend/app/db/models.py`)

### `settings`
- **PK**: `key` (`String(64)`). Columns: `value` (`Text`).
- Stores runtime overrides (`username`, `recent_games_limit`, `time_class`, `my_rating_label`, `drill_time_seconds`, `preferred_style`, `theory_tolerance`).

### `games`
- **PK**: `id`. **Unique**: `external_id`. **Indexes**: `played_at`, `time_class`, `my_color`, `result`, `analysis_status`.
- **Columns**: `source` (`chesscom`|`pgn`), `external_id`, `url`, `played_at`, `time_class`, `time_control`, `base_seconds`, `increment`, `rated`, `my_color` (`white`|`black`|NULL), `my_username`, `opponent_username`, `my_rating`, `opponent_rating`, `result` (`win`|`loss`|`draw`), `termination`, `eco`, `opening_name`, `pgn`, `num_plies`, `analysis_status` (`not_analyzed`|`queued`|`running`|`done`|`failed`), `accuracy_me`, `accuracy_opp`, `created_at`.
- **Cascade**: Deleting a `Game` deletes `moves`, `analysis_jobs`, `drills`, and linked `explanations`.

### `moves`
- **PK**: `id`. **FK**: `game_id -> games.id` (`ON DELETE CASCADE`). **Unique**: `(game_id, ply)` (`uq_moves_game_ply`). **Index**: `game_id`.
- **Columns**: `ply`, `san`, `uci`, `fen_before`, `fen_after`, `color`, `clock_remaining_ms`, `time_spent_ms`, `is_book`, `eval_before_cp`, `eval_after_cp`, `mate_before`, `mate_after`, `win_pct_before`, `win_pct_after`, `best_uci`, `best_san`, `best_line_json`, `classification`, `missed_win`, `accuracy`, `phase`, `blunder_category`, `facts_json`, `template_text`.

### `positions`
- **Composite PK**: `(fen, depth)`. **Columns**: `multipv_json`, `created_at`. Global engine cache shared across Stage 1 game analysis, `/api/eval`, `/api/drills/*/answer`, `/api/ask`, practice post-game reports, and course trap checks.

### `explanations`
- **PK**: `id`. **FK**: `game_id -> games.id` (`ON DELETE CASCADE`, nullable for `ask`/`focus`). **Unique**: `input_hash`. **Index**: `game_id`.
- **Columns**: `ply`, `kind` (`move`|`game`|`ask`|`focus`), `provider`, `model`, `prompt_version`, `text`, `created_at`.

### `analysis_jobs`
- **PK**: `id`. **FK**: `game_id -> games.id` (`ON DELETE CASCADE`). **Index**: `game_id`.
- **Columns**: `depth`, `status` (`queued`|`running`|`done`|`failed`), `progress` (`0.0..1.0`), `error`, `created_at`, `started_at`, `finished_at`.

### `llm_usage`
- **Composite PK**: `(date, provider)`. **Columns**: `requests`, `tokens_in`, `tokens_out`.

### `drills` & `drill_reviews`
- `drills`: **PK**: `id`, **FK**: `game_id -> games.id` (`ON DELETE CASCADE`). Deduplicated by `fen` in application service (`generate_drills`). Note: `fen` has no DB-level unique constraint or index yet.
- `drill_reviews`: **PK**: `id`, **FK**: `drill_id -> drills.id` (`ON DELETE CASCADE`, **Unique**). Stores `due_at`, `box` (`0..5`), `last_result`, `last_time_ms`, `attempts`, `successes`.

### `eco`, `openings_catalog`, `openings_catalog_eco`, `opening_progress`
- `eco`: **PK**: `epd`. **Index**: `code`. Columns: `code`, `name`, `pgn`.
- `openings_catalog`: **PK**: `family_id`. **Indexes**: `name`, `first_move_group`, `chooser`. Stores family ECO range, `entry_pgn`, `line_count`, `theory`, `style`, `level`, `tags_source`, `rare`, `has_gambit`, `primer_status` (`none`|`draft`|`reviewed`), `primer_json`, `primer_provider`, `primer_model`, `updated_at`.
- `openings_catalog_eco`: Join table **PK**: `epd` (`FK -> eco.epd`), `family_id` (`FK -> openings_catalog.family_id`, indexed).
- `opening_progress`: **PK**: `line_id` (course line ID or `line:<sha256>`). Unlinked via FK because it tracks both file-based JSON courses and dynamic ECO tree branches.

### `practice_sessions`
- **PK**: `id`. **FK**: `family_id -> openings_catalog.family_id` (`ON DELETE CASCADE`). **Indexes**: `family_id`, `status`.
- **Columns**: `variation_id`, `variation_name`, `opening_moves_json`, `variation_queue_json`, `user_side`, `difficulty`, `mode`, `status` (`in_opening`|`deviated`|`free_play`|`completed`), `phase` (`opening`|`engine`|`ended`), `moves_json`, `current_fen`, `opening_ply_index`, `opening_completed`, `opening_completed_fen`, `opening_completed_at_ply`, `correct_opening_moves`, `deviation_count`, `deviations_json`, `result`, `termination`, `state_version`, `report_json`, `created_at`, `updated_at`, `finished_at`.

---

## 4. Query Patterns & Indexing Recommendations
- `drills.fen`: Add a `UniqueConstraint` or index on `drills.fen` instead of loading all existing FENs into Python on `generate_drills`.
- `practice_sessions.updated_at`: Add an index for `GET /api/practice/history` ordering (`updated_at DESC, id DESC`).
- `analysis_jobs.status`: Add a composite index `(status, id)` for worker polling.
- `openings_catalog` / `games`: Consider storing attributed `family_id` on `games` at import/rebook time to avoid re-scanning `moves.fen_after` across all games on every `/api/openings/catalog` and `/api/practice/recommendations` load.
