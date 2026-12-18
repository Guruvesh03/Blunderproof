# Blunderproof — System Architecture & Data Flows

## 1. System Architecture Diagram

```mermaid
flowchart TB
    User(["Player / Browser"])

    subgraph Frontend["React 19 + Vite UI"]
        Router["AppShell + Lazy Routes"]
        Board["ChessBoardView (chess.js + react-chessboard)"]
        Charts["Recharts Eval / Clock / Trend"]
        WasmSF["Stockfish 19 WASM Worker (browser mode)"]
    end

    subgraph Security["FastAPI Middleware"]
        CORS["CORS (ALLOWED_ORIGINS)"]
        Auth["Bearer APP_TOKEN + InMemoryRateLimiter"]
    end

    subgraph Backend["FastAPI Domain Services"]
        Fetcher["Chess.com Fetcher & PGN Ingest"]
        EngineWrap["StockfishEvaluator (RLock Singleton)"]
        AnalysisSvc["Two-Stage Analyzer + Facts + Taxonomy + Templates"]
        ExplainSvc["Explanation & Ask Service + python-chess Validator"]
        StatsSvc["Patterns / Clock / Focus / Openings Report"]
        CatalogSvc["Catalog Builder + Fit Scoring + Tree + Primers"]
        PracticeSvc["Opening Practice Service + Deviation & Report"]
        DrillsSvc["Drill Generator + Leitner Scheduler"]
    end

    subgraph Workers["In-Process Daemon Threads"]
        AWorker["AnalysisWorker"]
        EWorker["ExplanationWorker"]
    end

    subgraph Storage["Data & Local Assets"]
        DB[("SQLite data/chess.db or Postgres")]
        NativeSF[["Native Stockfish Binary (UCI)"]]
        Assets["data/eco/*.tsv + tags.yml + courses/*.json + toml"]
    end

    subgraph External["External APIs"]
        ChessCom["Chess.com Public API"]
        LLM["OpenAI-Compatible Chain (Groq / Cerebras / Gemini / OpenRouter)"]
    end

    User --> Router
    Router --> Board
    Router --> Charts
    Router -->|"VITE_ENGINE_MODE=browser"| WasmSF
    Router -->|"HTTP JSON /api/*"| CORS
    CORS --> Auth
    Auth --> Backend

    Fetcher --> ChessCom
    Fetcher --> DB
    AnalysisSvc --> DB
    AWorker --> AnalysisSvc
    AWorker --> EngineWrap
    AWorker -->|"enqueue game_id"| EWorker
    EWorker --> ExplainSvc
    ExplainSvc --> LLM
    ExplainSvc --> DB
    EngineWrap --> NativeSF
    CatalogSvc --> Assets
    CatalogSvc --> DB
    PracticeSvc --> EngineWrap
    PracticeSvc --> CatalogSvc
    PracticeSvc --> DB
    DrillsSvc --> EngineWrap
    DrillsSvc --> DB
    StatsSvc --> DB
```

---

## 2. Architecture Explanation

1. **Presentation & Optional Browser Compute**: React renders UI components; `chess.js` enforces move legality interactively. Only when `VITE_ENGINE_MODE=browser` does the browser dynamically import `wasmEngine.ts` to run `stockfish-19-lite-single.wasm` locally and upload results via `POST /api/games/{id}/analysis-upload` or send `browser_move_uci` to `/api/practice/sessions/{id}/engine-move`.
2. **Backend Synchronous Request Layer + Daemon Workers**: FastAPI serves `/api/*`, persisting all long-lived state into SQLAlchemy 2 models. Heavy batch game analysis and LLM note generation decouple cleanly onto single background daemon threads (`AnalysisWorker`, `ExplanationWorker`), leaving HTTP endpoints non-blocking.
3. **Strict Rule & Hallucination Boundaries**: Every chess move across PGN ingestion, ECO trees, course JSONs, LLM primers, LLM coach explanations, drill answers, and Practice sessions is re-verified server-side with `python-chess`.

---

## 3. Core Process Sequence Diagrams

### A. Chess.com Sync & Game Analysis (`ENGINE_MODE=native`)
```mermaid
sequenceDiagram
    actor U as User
    participant FE as GamesPage
    participant API as FastAPI (/sync, /analyze)
    participant CC as ChessComFetcher
    participant DB as SQLite / Postgres
    participant AW as AnalysisWorker
    participant SF as Stockfish (UCI)
    participant EW as ExplanationWorker
    participant LLM as LLM Gateway

    U->>FE: Click "Sync from chess.com"
    FE->>API: POST /api/sync
    API->>CC: Fetch /archives newest-first (limit <= 200)
    CC-->>API: Qualifying unseen games
    API->>DB: Insert games + moves ([%clk], FENs)
    API-->>FE: {imported, duplicates, skipped}

    U->>FE: Click "Analyze"
    FE->>API: POST /api/games/{id}/analyze
    API->>DB: Insert analysis_jobs (status="queued")
    API-->>FE: AnalysisJobOut

    loop Poll every 1.5s while active
        FE->>API: GET /api/jobs
        API-->>FE: Job progress (0.0..1.0)
    end

    AW->>DB: Claim job -> status="running"
    AW->>DB: Check positions(fen, depth) cache
    AW->>SF: Evaluate cache misses (multipv=3, depth=14)
    SF-->>AW: CP/Mate + PV lines
    AW->>DB: Store positions, move classifications, facts, templates
    AW->>EW: Enqueue game_id
    EW->>LLM: Batched mistakes (<=6) + 1 game summary
    LLM-->>EW: JSON notes -> validate_text_moves()
    EW->>DB: Save cached Explanation rows
```

### B. Opening Practice Lifecycle (Forced Line -> Deviation / Seamless Stockfish Transition)
```mermaid
sequenceDiagram
    actor U as User
    participant UI as PracticeGameView
    participant API as Practice API
    participant SVC as PracticeService
    participant SF as Stockfish (play_move)
    participant DB as practice_sessions

    U->>UI: Start Practice (family, variation, side, difficulty, mode)
    UI->>API: POST /api/practice/sessions
    API->>SVC: Validate variation SANs with python-chess
    alt user_side == "black"
        SVC->>SVC: Auto-push White forced ply 1
    end
    SVC->>DB: Persist session (status="in_opening", state_version=1)
    API-->>UI: PracticeSessionOut

    alt User plays expected variation move
        U->>UI: Drop legal move
        UI->>API: POST /sessions/{id}/move {move, expected_version}
        API->>SVC: Push user move + auto-push computer forced moves
        alt Reached end of opening_moves
            SVC->>DB: opening_completed=true, status="free_play", phase="engine"
        end
        API-->>UI: PracticeSessionOut (exact FEN preserved)
    else User plays unexpected legal move
        UI->>API: POST /sessions/{id}/move
        API->>DB: status="deviated", record pending_deviation
        API-->>UI: Show Retry / Continue free play / Restart
    end

    opt Free play engine turn pending
        UI->>API: POST /sessions/{id}/engine-move {expected_version}
        API->>SF: play_move(fen, difficulty) inside RLock
        SF-->>API: Legal UCI move (full strength restored in finally)
        API->>SVC: Verify state_version unchanged
        API->>DB: Append engine move + finalize checkmate/draw if terminal
        API-->>UI: Updated board + report if ended
    end
```

### C. End-to-End Flow Checklist (Processes 1–15)
1. **User Auth**: Single-user app (`APP_TOKEN` unset locally). When `APP_TOKEN` is set, `401` triggers modal in `AppShell` storing token in `localStorage`.
2. **Connecting Chess Account**: User enters `username` and `my_rating_label` in `/settings` -> `PUT /api/settings` -> saved in `settings` table.
3. **Importing Games**: `POST /api/sync` or `POST /api/games/import-pgn` parses PGNs cleanly via `ingest.py`, extracts clocks, detects side/result, dedupes on `external_id`.
4. **Historical Sync**: Walks `/archives` newest-first stopping at `limit` (`<= 200`); dedicated historical date-range/older cursors are not implemented.
5. **Analyzing Single Game**: Stage 1 (`StockfishEvaluator` or browser `wasmEngine`) + `(fen, depth)` cache -> Stage 2 classification, facts, taxonomy, templates -> optional background LLM notes.
6. **Analyzing Collections**: `POST /api/analyze/recent {n <= 200}` enqueues up to `n` non-done games sequentially onto `AnalysisWorker`; browser mode pages `/api/games` in chunks of 100.
7. **Personalized Insights**: `compute_patterns_stats`, `compute_clock_stats`, `compute_focus_recommendation`, and `get_practice_recommendations` aggregate directly over stored `done` games.
8. **Opening Identification**: Contiguous ECO EPD prefix matching (`eco.py`) detects longest named opening and sets `is_book`.
9. **Opening Recommendations**: `fit.py` weights Relevance (`40`), Struggle (`20`), Practicality (`25`), Preference (`15`) across all `154` catalog families and fills 4 repertoire slots (`suggestion`).
10. **Browsing Openings Academy**: `/openings` fetches `/api/openings/catalog` + `/suggestion`, opens `/catalog/{id}` + `/tree`, optional AI primer (`/primer`), and validated full courses (`/courses/{id}`).
11–15. **Practice Session -> Forced Moves -> Transition -> History -> Report**: Handled via `practice_sessions` and `PracticeService` as shown in Sequence Diagram B, culminating in `build_practice_report` persisted in `report_json` and listed in `/api/practice/history`.
