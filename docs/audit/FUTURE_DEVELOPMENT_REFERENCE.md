# Blunderproof — Future Development Reference

This guide summarizes what already exists in Blunderproof so future enhancements extend rather than duplicate existing architecture.

---

## 1. Non-Negotiable Architecture Constraints

1. **Import & Two-Stage Analysis Separation**: Never couple Chess.com/PGN ingestion directly to engine runs. Stage 1 (`Evaluator` or WASM upload) outputs `list[EvalLine]`; Stage 2 (`analysis/classify.py`, `facts.py`, `taxonomy.py`, `templates.py`) stays pure so both native Stockfish and browser WASM share identical outputs.
2. **Single Opening Source of Truth**: Always read opening families from `openings_catalog`, ECO positions from `eco` / `openings_catalog_eco`, and variation trees from `build_family_tree` ([tree.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/openings/tree.py)) + validated JSON courses (`load_all_courses`). Never hardcode opening trees in the frontend or create secondary catalogs.
3. **LLM Grounding Rule**: Never send a bare FEN/board to an LLM without structured `python-chess` / Stockfish facts, and always validate generated prose through `validate_text_moves` ([validator.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/explain/validator.py)) and `validate_course_legality` ([schema.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/openings/schema.py)).
4. **Design System Compliance**: Use ONLY CSS Modules + CSS custom properties from [tokens.css](file:///d:/Coding%20Projects/Blunderproof/frontend/src/styles/tokens.css), verify changes with `scripts/check_contrast.py`, and obey [DESIGN.md](file:///d:/Coding%20Projects/Blunderproof/docs/DESIGN.md) (no Tailwind, UI libraries, gradients, glassmorphism, or emoji icons).

---

## 2. Reusable Services & Helpers (Do Not Duplicate)

### Backend
- **Settings**: `read_runtime_settings` / `update_runtime_settings` / `rating_band_from_label` ([settings_store.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/core/settings_store.py)).
- **PGN Ingestion & Time Controls**: `ingest_pgn`, `parse_time_control`, `parse_clock_remaining_ms` ([ingest.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/fetcher/ingest.py)).
- **Engine Lock & Caching**: `get_stockfish_evaluator` ([stockfish.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/engine/stockfish.py)) + `evaluate_with_cache` ([cache.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/engine/cache.py)) + `DIFFICULTY_PROFILES` ([base.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/engine/base.py)).
- **Win% & Metrics**: `eval_to_mover_win_pct`, `classify_move`, `compute_move_accuracy`, `detect_phase` ([classify.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/analysis/classify.py)).
- **ECO Lookup & Rebooking**: `fen_to_epd`, `detect_opening_and_book`, `rebook_games` ([eco.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/openings/eco.py)).
- **Leitner Scheduling**: `LEITNER_INTERVAL_DAYS`, `compute_next_leitner_state` ([drills/service.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/drills/service.py), already shared with `openings/courses.py`).
- **Practice Variation Extraction**: `list_family_variations` ([practice/service.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/practice/service.py)) and `line_id_hash` ([tree.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/openings/tree.py)).
- **LLM Gateway**: `LlmGateway.complete_json` ([llm/client.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/llm/client.py)) + `compute_input_hash` ([explain/service.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/explain/service.py)).

### Frontend
- **Board & Pieces**: `ChessBoardView` ([ChessBoardView.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/components/ChessBoardView.tsx)), `ACTIVE_PIECE_SET` ([PieceSet.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/components/PieceSet.tsx)).
- **API & Auth**: `api`, `ApiError`, `getStoredAppToken` ([api.ts](file:///d:/Coding%20Projects/Blunderproof/frontend/src/lib/api.ts)).
- **Browser/Native Eval Switch**: `evaluatePositionUnified`, `analyzeGameInBrowser` ([engine/index.ts](file:///d:/Coding%20Projects/Blunderproof/frontend/src/engine/index.ts)).
- **Formatting**: `chessFormat.ts`, `theme.ts` (`resolveCssColor` for Recharts).

---

## 3. Clean Integration Points for Next Features

1. **Large-Scale Sync & Import Jobs**:
   - Extend [chesscom.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/fetcher/chesscom.py) with `before_timestamp` / `after_timestamp` / `mode` filters while still feeding all parsed games into shared [ingest.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/fetcher/ingest.py).
   - Add an `import_jobs` table modeled on `AnalysisJob` and a dedicated daemon worker or unified job status endpoint alongside `/api/jobs`.
2. **Analysis Queue ETA & Statistical Confidence Tiers**:
   - Extend `AnalysisJob` (`avg_ms_per_position` / `estimated_seconds_remaining`) in [queue.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/analysis/queue.py) without breaking `AnalysisJobOut` backwards compatibility.
   - Add sample-size confidence helpers inside [patterns.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/analysis/patterns.py), [clock.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/analysis/clock.py), and [fit.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/openings/fit.py) using existing `analyzed_games` / move count evidence.
3. **Materialized Opening Family Attribution on `games`**:
   - Populate `games.family_id` inside [eco.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/openings/eco.py) (`rebook_games` & ingestion) so [fit.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/openings/fit.py) and [report.py](file:///d:/Coding%20Projects/Blunderproof/backend/app/openings/report.py) can aggregate hundreds of games in a single indexed SQL `GROUP BY`.
4. **Practice Engine -> Game Archive Promotion**:
   - Completed `PracticeSession` rows contain complete UCI/SAN move sequences (`moves_json`); a "Save to Archive / Analyze Game" button can convert `moves_json` into a PGN and pass it straight into `ingest_pgn` (`source="pgn"`) to reuse the full Stage 1/2 analysis, drills, and LLM coach pipeline cleanly.
