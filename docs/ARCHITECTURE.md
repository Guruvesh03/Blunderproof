# Blunderproof Architecture

Blunderproof is a local-first personal chess coach. Import and analysis are strictly separated, and analysis runs in two decoupled stages:

1. **Stage 1 (Evaluation)**: produces multi-PV lines per position (native Stockfish over UCI by default; cached demo evaluations in Demo mode; browser WASM in experimental hosted mode).
2. **Stage 2 (Pure analysis)**: turns evaluations into win%, classifications, highlights (`great`/`brilliant`), tactical facts, blunder taxonomy, deterministic templates, accuracy, and drills. Stage 2 never depends on how Stage 1 ran.

## System Diagram

```mermaid
flowchart LR
  ChessCom["chess.com Public API"] --> Fetcher["Fetcher & PGN Ingest"]
  PGN["Pasted PGN / demo bundle"] --> Fetcher
  Fetcher --> DB[("SQLite (data/chess.db)")]
  Queue["In-process AnalysisWorker"] --> Cache["Position Cache (fen, depth)"]
  Queue --> Engine["StockfishEvaluator (RLock)"]
  Cache <--> DB
  Queue --> Stage2["Stage 2 Pure Analysis"]
  Stage2 --> DB
  LLM["LLM Gateway (fail-fast chain)"] --> Validator["python-chess Move Validator"]
  Validator --> DB
  DB --> API["FastAPI (/api)"]
  API --> UI["React + Vite Frontend"]
```

## Sequence: Analyze a Game

```mermaid
sequenceDiagram
  participant U as Browser UI
  participant A as FastAPI (/api)
  participant Q as AnalysisWorker
  participant C as Position Cache
  participant E as Stockfish (UCI)
  participant S as Stage 2 Pure Functions
  participant D as SQLite DB

  U->>A: POST /api/games/{id}/analyze
  A->>D: Insert analysis_jobs (status=queued)
  A-->>U: 200 AnalysisJobOut
  Q->>D: Claim queued job (status=running)
  loop Each unique FEN
    Q->>C: Lookup (fen, depth)
    alt Cache miss
      C->>E: engine.analyse(board, depth, multipv=3)
      E-->>C: Multi-PV lines
      C->>D: Store in positions
    end
  end
  Q->>S: Classify, highlight, extract facts, render templates
  S->>D: Update moves + games.analysis_status=done
  U->>A: GET /api/jobs (poll)
  U->>A: GET /api/games/{id} & /review-summary
```

## Entity-Relationship Diagram

```mermaid
erDiagram
  games ||--o{ moves : has
  games ||--o{ analysis_jobs : queued_by
  games ||--o{ explanations : explained_by
  games ||--o{ drills : generates
  drills ||--|| drill_reviews : scheduled_by
  openings_catalog ||--o{ openings_catalog_eco : groups
  eco ||--|| openings_catalog_eco : mapped_to
  openings_catalog ||--o{ practice_sessions : practiced_in

  games {
    int id PK
    string source
    string external_id UK
    string my_color
    string eco
    string opening_name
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
    string classification
    string highlight
    bool missed_win
    float accuracy
    string phase
    string blunder_category
  }
  positions {
    string fen PK
    int depth PK
    text multipv_json
  }
  explanations {
    int id PK
    int game_id FK
    int ply
    string kind
    string input_hash UK
    text text
  }
  drills {
    int id PK
    int game_id FK
    int ply
    string fen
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
  practice_sessions {
    int id PK
    string family_id FK
    string variation_id
    string user_side
    string difficulty
    string status
  }
```

## Generated References

- All 50 HTTP endpoints: [API.md](./API.md) (generated from OpenAPI).
- All 14 database tables: [DATA_MODEL.md](./DATA_MODEL.md) (generated from SQLAlchemy metadata).
- Analysis math and worked example: [ANALYSIS_METHOD.md](./ANALYSIS_METHOD.md).
- Architecture Decision Records: [ENGINEERING_DECISIONS.md](./ENGINEERING_DECISIONS.md).
