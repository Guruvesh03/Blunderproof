# Engineering Decisions (ADRs)

## ADR-01: Local-first SQLite with optional Postgres URL
- **Context**: A personal chess coach should run offline on an 8 GB laptop with zero cloud setup.
- **Decision**: Default to `sqlite:///data/chess.db` managed by Alembic (`backend/app/db/session.py`), while normalizing `postgres://` / `postgresql://` URLs to `postgresql+psycopg://` for experimental hosted mode.
- **Alternatives**: Postgres-only (adds Docker requirement locally); raw JSON files (poor querying for cross-game patterns).
- **Consequences**: Zero-dependency local persistence and single-file demo databases (`data/demo.db`). Concurrent multi-user writes are intentionally out of scope.

## ADR-02: Native Stockfish via UCI with a single engine lock
- **Context**: Running multiple Stockfish subprocesses exhausts memory on an 8 GB laptop and causes race conditions on UCI options (`UCI_Elo`, `Skill Level`).
- **Decision**: Manage one persistent `StockfishEvaluator` guarded by `threading.RLock()` (`backend/app/engine/stockfish.py`).
- **Alternatives**: Per-request subprocess spawning (too slow); multi-worker engine pool (high RAM).
- **Consequences**: Modest memory footprint and predictable behavior; concurrent eval requests serialize cleanly.

## ADR-03: Two-stage analysis pipeline
- **Context**: Users need to inspect games, reclassify moves, and run demos without re-running Stockfish.
- **Decision**: Separate Stage 1 (produce multi-PV evals per FEN) from Stage 2 (pure classification, highlights, facts, taxonomy, templates, accuracy).
- **Alternatives**: Monolithic analysis function calling Stockfish inline.
- **Consequences**: Enables `reclassify`, `rebook`, `seed-demo`, and browser WASM uploads with identical Stage 2 logic.

## ADR-04: Win-probability classification instead of raw centipawns
- **Context**: Dropping 150 cp in a +9.00 position is less meaningful than dropping 150 cp in an equal position.
- **Decision**: Convert centipawn/mate scores to mover win probability and classify by win% loss (`backend/app/analysis/classify.py`).
- **Alternatives**: Fixed centipawn thresholds (penalizes winning endgames harshly).
- **Consequences**: Classifications and drill grading (`< 5` win% loss) track practical winning chances.

## ADR-05: FEN + depth position evaluation cache
- **Context**: Opening positions and repeated drill/what-if checks recur frequently across games.
- **Decision**: Store multi-PV JSON keyed by `(fen, depth)` in the `positions` table (`backend/app/engine/cache.py`).
- **Alternatives**: Re-evaluating every position on demand; in-memory LRU lost on restart.
- **Consequences**: Instant replay of opening positions, drill checks, and `try-again` grading across restarts.

## ADR-06: In-process background analysis queue
- **Context**: Game analysis takes seconds per game and must never block HTTP requests or imports.
- **Decision**: Run a single daemon thread worker inside FastAPI polling `analysis_jobs` (`backend/app/analysis/queue.py`), keeping import and analysis strictly separate.
- **Alternatives**: Celery + Redis (unnecessary operational complexity for a single-user local app).
- **Consequences**: Zero external broker required; jobs survive restarts by re-enqueuing pending rows.

## ADR-07: Fail-fast ordered LLM provider chain
- **Context**: Free-tier LLM APIs rate-limit (HTTP 429) and occasionally fail.
- **Decision**: Load an ordered provider chain from `backend/config/providers.toml`, track daily counts in `llm_usage`, fail fast to the next provider, and cache responses by `input_hash` (`backend/app/llm/client.py`).
- **Alternatives**: Single hardcoded provider (fragile); client-side API calls (leaks keys).
- **Consequences**: Graceful fallback to deterministic templates when quotas run out or no key is set.

## ADR-08: Move validation of all LLM-generated text
- **Context**: LLMs hallucinate illegal chess moves when asked to explain positions freely.
- **Decision**: Never pass a bare FEN alone. Always supply structured engine facts and verify every SAN/UCI token in LLM output against legal/supplied moves using `python-chess` (`backend/app/explain/validator.py`). Reject and fall back to templates on any mismatch.
- **Alternatives**: Displaying raw LLM output with a disclaimer.
- **Consequences**: Zero illegal move suggestions reach the UI; occasionally falls back to templates when an LLM mentions an out-of-line move.

## ADR-09: ECO-driven opening catalog over hand-curated lists
- **Context**: Hand-curating hundreds of openings is slow and error-prone.
- **Decision**: Import Lichess ECO TSVs (`data/eco/`, CC0-1.0) into `eco`, group them into 154 families with `tags.yml` and `overrides.yml`, and rank them with `openings_scoring.toml`.
- **Alternatives**: Static hardcoded opening dropdown.
- **Consequences**: Every family exposes verified legal variation trees for study and Opening Practice.

## ADR-10: CSS Modules + design tokens without a UI component library
- **Context**: Avoid generic dashboard bloat and keep bundle size and theme switching predictable.
- **Decision**: Use CSS Modules with custom properties in `frontend/src/styles/tokens.css`, enforced by `scripts/check_contrast.py` across Midnight steel and Frost.
- **Alternatives**: Tailwind or Material UI / Chakra.
- **Consequences**: Zero runtime CSS-in-JS overhead and strict WCAG contrast verification (`>= 4.5:1` text, `>= 3.0:1` dots/lines).

## ADR-11: Heuristic tactical fact layer (and explicit limits)
- **Context**: Explaining mistakes without requiring an LLM needs deterministic motif detection.
- **Decision**: Implement pure `python-chess` detectors for hanging pieces, ignored threats, missed captures, forks, pins, skewers, discovered attacks, back-rank weakness, and king safety (`backend/app/analysis/facts.py`).
- **Alternatives**: Deep neural commentary model (not free/local).
- **Consequences**: Fast, zero-cost, reproducible blunder categories. Deep positional concepts and multi-move prophylaxis still fall back to `other`.
