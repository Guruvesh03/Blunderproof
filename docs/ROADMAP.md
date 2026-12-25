# Blunderproof Roadmap

## Done in v1.0.0

- **Import & Export**: chess.com recent-games sync (public API, last N), pasted PGN import with deduplication, annotated PGN export, anonymized demo export and Stockfish-free `seed-demo`.
- **Analysis Engine**: two-stage analysis pipeline, native Stockfish UCI wrapper with single engine lock, FEN + depth SQLite cache, in-process background job queue, win% classification, conservative Great (`!`) and Brilliant (`!!`) highlights, heuristic blunder taxonomy, deterministic templates, clock analytics.
- **Game Review**: board-synced review, eval bar, eval & clock graphs, pure `review-summary` table, key-moment navigation (`P`/`N`), auto-play (`Space`, `0.5s–3s`, no page scroll), top-3 engine lines with non-destructive Preview mode, Explore mode at depth 12, "Try again" grading on mistakes (< 5 win% loss), and `FocusShell` Focus mode (`Z`/`Esc`, Fullscreen, `?focus=1`).
- **Patterns**: cross-game blunder breakdown, phase/color/opening splits, clock-bucket error rates, accuracy trend, and primary Focus recommendation.
- **Drills**: timed or untimed Leitner spaced-repetition drills generated from your own mistakes, blunders, and missed wins.
- **Openings Academy & Practice**: ECO-driven 154-family catalog with fit scoring, playable variation trees, validated Academy courses, lazy AI primers, and full-game Opening Practice Engine (exact forced lines transitioning to Stockfish play).
- **LLM Coaching**: optional ordered provider chain with fail-fast fallback, DB caching, daily usage tracking, and `python-chess` move validation.
- **Release Assets & Docs**: 8 verified `1440×900` Midnight steel demo screenshots, `social-preview.png`, `demo.gif`, generated `API.md` / `DATA_MODEL.md`, ADRs, and Stockfish-free `seed-demo` bundle.

## Next

- Merge and reconcile `feature/gameplay-learning-refinements` (custom Stockfish ELO selector, natural computer move delay, and hybrid practice mistake coaching) with `release-v1-docs` (re-chaining Alembic revision `0004_*`).
- Re-run Stage 2 `reclassify` across bulk games from the CLI (`reclassify --all`).
- Add automated Playwright end-to-end smoke checks for Review auto-play and Focus mode.

## Ideas

- PGN import of Lichess games alongside chess.com.
- Optional board themes and additional open-licensed piece sets behind `PieceSet.tsx`.
- Endgame tablebase lookup for positions with `<= 7` pieces.
- Deeper positional fact detectors (bad bishop, weak outpost, pawn majority imbalance).
