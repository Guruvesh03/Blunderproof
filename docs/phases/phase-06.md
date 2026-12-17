# Phase 6: LLM Gateway and Detailed Explanations

## What was built
- **Provider Configuration & Model Discovery**:
  - Added committed `backend/config/providers.example.toml` with ordered OpenAI-compatible entries for `groq`, `cerebras`, `gemini`, and `openrouter` (leaving `model = ""` and `enabled = false` in the example).
  - Added `backend/config/providers.toml` to `.gitignore` for local configuration.
  - Added `scripts/list_models.py` to query `GET {base_url}/models` for every provider with a configured key and print available model IDs.
- **LLM Gateway (`backend/app/llm/config.py`, `backend/app/llm/client.py`)**:
  - `httpx` client failing fast on `429` / `4xx` / `5xx` / timeouts without sleeping retries, moving immediately to the next provider in order.
  - Tracks daily requests and token counts in `llm_usage`, enforces `daily_request_limit` per provider, and never logs API keys.
- **Prompts, Validation & Caching (`backend/app/explain/`)**:
  - `app/explain/prompts/__init__.py` (`PROMPT_VERSION = "v1"`): direct blitz-coach system prompt using `my_rating_label` from settings, single/deep move prompt, batched move prompt (`<= 6` moves), game summary prompt (`strengths`, `recurring_problems`, `practice_focus`), and Ask prompt.
  - `app/explain/validator.py`: extracts SAN/UCI move mentions from LLM output and verifies every move is legal in the position or present in the supplied engine line; retries once on the next provider on failure, otherwise falls back to deterministic templates.
  - `app/explain/service.py`: provider-independent `input_hash` caching in `explanations`, batched post-analysis generation (`<= 6` moves per request) + one game summary, on-demand `explain_single_move(..., deep=...)`, `ask_position_question(...)` with configurable `ASK_DAILY_LIMIT` (default 25), and `get_llm_usage_summary(...)`.
  - `app/explain/queue.py`: dedicated non-blocking background `ExplanationWorker` thread triggered after `AnalysisWorker` completes a game.
- **Endpoints (`backend/app/api/explain.py`, `games.py`, `schemas.py`)**:
  - `POST /api/moves/{game_id}/{ply}/explain` (`{deep?}`)
  - `POST /api/ask` (`{fen, question}`)
  - `GET /api/llm/usage`
  - Extended `GET /api/games/{id}` with `game_summary` and `MoveOut.coach_explanation`.
- **Tests (`backend/tests/test_llm_and_explain.py`)**:
  - Mocked-provider tests covering `providers.example.toml`, move validator rejection of hallucinated moves, `429` fallback, `llm_usage` tracking, `input_hash` cache hits, 6-move batching + game summary, `/api/ask` daily cap `429`, and template fallback when unconfigured.
- **Frontend (`ReviewPage.tsx`, `SettingsPage.tsx`, `api.ts`)**:
  - Added `Game summary` block at the top of the Review right column, `Coach note` (explanation + lesson) below `template_text`, `Go deeper` action, `Ask about this position` input/output, and graceful template-only notice when no provider is configured.
  - Added `LLM usage today` table and `Ask` counter on `SettingsPage`.

## Files
- `.gitignore`, `backend/config/providers.example.toml`, `scripts/list_models.py`
- `backend/app/core/config.py`, `backend/app/main.py`, `backend/app/analysis/queue.py`
- `backend/app/llm/__init__.py`, `backend/app/llm/config.py`, `backend/app/llm/client.py`
- `backend/app/explain/__init__.py`, `backend/app/explain/prompts/__init__.py`, `backend/app/explain/validator.py`, `backend/app/explain/service.py`, `backend/app/explain/queue.py`
- `backend/app/api/explain.py`, `backend/app/api/__init__.py`, `backend/app/api/deps.py`, `backend/app/api/games.py`, `backend/app/api/schemas.py`
- `backend/tests/test_llm_and_explain.py`
- `frontend/src/lib/api.ts`, `frontend/src/pages/ReviewPage.tsx`, `frontend/src/pages/ReviewPage.module.css`, `frontend/src/pages/SettingsPage.tsx`, `frontend/src/pages/SettingsPage.module.css`
- `README.md`, `docs/ROADMAP.md`, `docs/phases/phase-06.md`

## How to run
1. Add your API key in `.env` (e.g. `GEMINI_API_KEY=...`).
2. Copy `backend/config/providers.example.toml` to `backend/config/providers.toml`.
3. Run `.\backend\.venv\Scripts\python.exe scripts/list_models.py` from the repo root to see available model IDs, then set `model = "..."` and `enabled = true` in `backend/config/providers.toml`.
4. Start backend (`uvicorn app.main:app --reload --port 8000`) and frontend (`npm.cmd run dev` in `frontend/`).

## How to verify
1. Run `.\.venv\Scripts\python.exe -m pytest -v` in `backend/` (all 62 tests pass).
2. Run `npm.cmd run build` in `frontend/` (`tsc -b && vite build` succeeds cleanly).
3. Open `http://127.0.0.1:5173/settings` to confirm provider readiness and today's usage counters.
4. Open `http://127.0.0.1:5173/games/1`, select an error move, click **Go deeper** to fetch a validated Coach note, and test **Ask about this position**.

## Deviations
- `phase-06-llm` was branched from `main` and fast-forward merged with `phase-05-clock` because Phases 1–5 have not yet been merged into `main`.

## Known issues
- None observed in mocked-provider tests or frontend build. Note that `backend/config/providers.toml` requires a selected `model` ID from `scripts/list_models.py` before live LLM requests become active.

## What the next phase must know
- `Explanation` records with `kind="move"` and `kind="game"` store JSON payloads validated by `app/explain/validator.py`, and `GET /api/games/{id}` merges them directly into `MoveOut.coach_explanation` and `GameDetail.game_summary`.
- `LlmGateway` and `get_llm_usage_summary` live in `app/llm/client.py` and `app/explain/service.py` and read `.env` + `backend/config/providers.toml` dynamically.
