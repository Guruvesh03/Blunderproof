# Changelog

All notable changes to Blunderproof are documented in this file. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [1.0.0] — 2026-12-20

### Added
- **Import & Demo**: chess.com recent-games sync, pasted PGN import with deduplication, annotated PGN export, `export-analysis` anonymized demo bundle exporter, `seed-demo` Stockfish-free seeder, and `DEMO=1` support in `scripts/dev.py`.
- **Two-Stage Analysis**: Stockfish UCI subprocess wrapper with engine lock, FEN + depth SQLite cache, in-process background queue, win-probability move classification, accuracy formula, `missed_win`, conservative `great` (`!`) and `brilliant` (`!!`) highlights (`moves.highlight` migration `0004_move_highlight`), heuristic blunder taxonomy, clock analytics, and deterministic templates.
- **Optional LLM Coaching**: ordered OpenAI-compatible provider chain with fail-fast fallback, daily usage counters, DB response caching, and `python-chess` move validation.
- **Game Review Parity & Focus Mode**: pure `GET /api/games/{id}/review-summary`, key-moment navigation (`P`/`N`, Mine/Opponent/All chips, graph rings), auto-play (`Space`, `0.5s–3s`, pause at key moments), top-3 cached engine lines with Preview mode, Explore mode at depth 12 (`multipv` capped at 3), `POST /api/games/{id}/moves/{ply}/try-again`, `Show Great and Brilliant` settings toggle, `scrollRowWithin` auto-play scroll fix, sticky normal board column, and reusable `FocusShell` layout on Review, Drills, and Practice.
- **Patterns, Drills, Openings Academy & Practice**: cross-game blunder patterns and Focus recommendation, timed/untimed Leitner drills, Lichess ECO-driven 154-family catalog, variation trees, validated Academy course JSON pipeline, lazy AI primers, and Opening Practice Engine.
- **Design System & Typography**: Midnight steel (dark) and Frost (light) tokens verified by `scripts/check_contrast.py`, self-hosted `@fontsource` fonts (Allura, Plus Jakarta Sans, DM Sans, Instrument Sans, IBM Plex Mono), and motion design system honoring `prefers-reduced-motion`.
- **Docs, Tooling & Hygiene**: GPL-3.0-or-later relicensing, `THIRD_PARTY_NOTICES.md`, generated `docs/API.md` and `docs/DATA_MODEL.md` (`scripts/generate_docs.py --check`), ADRs in `docs/ENGINEERING_DECISIONS.md`, `docs/ANALYSIS_METHOD.md`, `docs/development-log/`, Vitest frontend unit tests, Ruff linting/formatting, and GitHub templates/SECURITY/CONTRIBUTING.
