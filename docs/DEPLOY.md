# Deploying Blunderproof (Free-Tier Mode)

> **Experimental hosted mode. Not deployed.** The supported way to run Blunderproof is locally.

Blunderproof supports two runtime modes controlled by environment variables while keeping local SQLite + native Stockfish development unchanged:

- **Local mode (default)**: `ENGINE_MODE=native`, `DATABASE_URL=sqlite:///data/chess.db`, Stockfish runs natively via `STOCKFISH_PATH`.
- **Deploy mode**: `ENGINE_MODE=browser`, hosted PostgreSQL (`DATABASE_URL=postgresql+psycopg://...`), slim container backend without Stockfish, static frontend running Stockfish WebAssembly inside a Web Worker.

---

## 1. Architecture Overview (Three Free-Tier Pieces)

1. **PostgreSQL database** (free managed Postgres host)
2. **Backend API container** (`backend/Dockerfile`, Python 3.12-slim, no Stockfish binary)
3. **Static frontend host** (`frontend/dist/`, built with `VITE_ENGINE_MODE=browser` and `VITE_API_BASE_URL`)

No secrets, LLM keys, or `APP_TOKEN` values are ever embedded in `frontend/dist/`.

---

## 2. Database Setup (Managed Postgres)

1. Provision a PostgreSQL database and copy its connection URI.
2. Blunderproof automatically converts `postgres://` or `postgresql://` URIs to `postgresql+psycopg://`, or you can set:
   ```env
   DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/blunderproof?sslmode=require
   ```
3. Tables are created on container start via `alembic upgrade head` inside `backend/Dockerfile`.

---

## 3. Backend Container Setup

Build and run `backend/Dockerfile` from the repository root:

```powershell
docker build -f backend/Dockerfile -t blunderproof-api .
```

Configure environment variables from `.env.production.example` inside your host's secret settings:

- `ENGINE_MODE=browser` (disables `/api/games/{id}/analyze`, `/api/analyze/recent`, and `/api/eval` on the backend; enables `POST /api/games/{id}/analysis-upload`)
- `DATABASE_URL=postgresql+psycopg://...`
- `APP_TOKEN=<long-random-token>` (protects every `/api/*` route except `GET /api/health` with `Authorization: Bearer <token>`)
- `ALLOWED_ORIGINS=https://your-frontend.example.com` (comma-separated URLs or JSON list)
- `RATE_LIMIT_PER_MINUTE=120` (in-memory per-client limiter excluding `/api/health`)
- Optional free LLM keys (`GEMINI_API_KEY`, `GROQ_API_KEY`, `CEREBRAS_API_KEY`, `OPENROUTER_API_KEY`) + `backend/config/providers.toml` if mounted or baked cleanly with non-secret model selections (`model = "..."`, no hardcoded keys).

---

## 4. Frontend Production Build (Static Host)

Build the static bundle inside `frontend/`:

```powershell
cd frontend
$env:VITE_ENGINE_MODE = "browser"
$env:VITE_API_BASE_URL = "https://your-backend.example.com"
npm.cmd ci
npm.cmd run build
```

Upload `frontend/dist/` to any static host (SPA fallback routing must serve `index.html` on all client routes such as `/games/1`, `/patterns`, `/drills`, `/openings`, `/settings`).

- Single-threaded Stockfish WASM runs in `src/engine/wasmEngine.ts` inside a standard Web Worker (`Threads = 1`, conservative default depth `10` for full games and `12` for single-move drill/what-if checks). No `Cross-Origin-Opener-Policy` or `SharedArrayBuffer` headers are required.
- When `APP_TOKEN` is enabled on the backend, the first protected API call returns `401` and prompts you once in the UI, saving the token in browser `localStorage`.

---

## 5. Free-Tier Host Verification Checklist

Free hosting limits change frequently. Check these items for every provider you pick:

- **Sleep / Cold-start behavior**: Verify whether free web containers sleep after 10–15 minutes of inactivity and how long first-request wakeups take; point any uptime check at `GET /api/health`.
- **RAM limits**: Free containers typically offer `256–512 MB` RAM. Run a single Uvicorn worker (`backend/Dockerfile` default); never run native Stockfish inside a small backend container.
- **Ephemeral filesystem**: Container disks wipe on redeploy/restart; never point `DATABASE_URL` at SQLite in deployed container hosts.
- **Postgres limits**: Verify free storage MB limits, active connection count caps (`pool_pre_ping=True` is already enabled in `db/session.py`), and automatic database suspension policies.
- **SPA rewrites & HTTPS**: Ensure static routes rewrite unknown paths to `/index.html` and `ALLOWED_ORIGINS` matches the exact HTTPS frontend origin with no trailing slash.

---

## 6. Pre-Public Security Check

Before pushing to a public repository, run the secret & history audit from the repo root:

```powershell
.\backend\.venv\Scripts\python.exe scripts/check_secrets.py
```

Ensure `.env`, `backend/config/providers.toml`, `*.db`, and `data/openings/_raw/` never appear in tracked files or commit history.

---

## 7. Stockfish License Obligations (GPLv3 — Browser WASM)

The `frontend/` browser mode distributes the compiled Stockfish WebAssembly engine from the `stockfish` npm package under the **GNU General Public License v3.0 (GPLv3)**.

When serving Stockfish WASM to users over HTTP/HTTPS:

1. **Preserve license notice**: Retain copyright notices and include the GPLv3 license text alongside distributed binaries or in your site's licensing notice.
2. **Provide corresponding source**: Under GPLv3 Sections 4–6, anyone receiving the Stockfish WASM binary over a network must also be offered access to the complete corresponding source code under GPLv3:
   - Official Stockfish C++ source: <https://github.com/official-stockfish/Stockfish>
   - Stockfish.js / WASM build wrapper source: <https://github.com/nmrugg/stockfish.js>
   - Full GPLv3 license text: <https://www.gnu.org/licenses/gpl-3.0.txt>

```text
Stockfish is free software: you can redistribute it and/or modify it under the
terms of the GNU General Public License as published by the Free Software
Foundation, either version 3 of the License, or (at your option) any later
version. Stockfish is distributed in the hope that it will be useful, but WITHOUT
ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
FOR A PARTICULAR PURPOSE. See the GNU General Public License for more details:
https://www.gnu.org/licenses/gpl-3.0.txt
```
