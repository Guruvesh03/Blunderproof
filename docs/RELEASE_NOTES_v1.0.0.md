# Blunderproof v1.0.0

First public release of **Blunderproof**, a free, local-first personal chess coach built with FastAPI, SQLAlchemy, SQLite, Stockfish, React, TypeScript, and Vite.

## Highlights

- **Two-minute demo mode**: 20 anonymized real analyzed games (`demo/demo_games.json.gz`, 206 KB) seeded with `python -m app.cli seed-demo` — no Stockfish binary, no chess.com account, and no API keys required.
- **Game Review parity & Focus mode**: compact review summary table, key-moment navigation (`P`/`N`), auto-play (`Space`) with fixed internal scrolling, top-3 engine lines with Preview mode, Explore mode (depth 12, `multipv` 1–3), drill-style "Try again" on mistakes, conservative Great (`!`) and Brilliant (`!!`) highlights, and a `100dvh` `FocusShell` layout across Review, Drills, and Practice.
- **Cross-game analysis**: blunder taxonomy, clock-bucket error rates, phase/color/opening splits, and a single primary Focus recommendation.
- **Drills & Openings Academy**: timed/untimed Leitner spaced-repetition drills generated from your own mistakes, an ECO-driven 154-family catalog with variation trees, and a full-game Opening Practice Engine.
- **Validated optional LLM notes**: fail-fast provider chain where every move mentioned in generated text is verified against `python-chess`.
- **License**: relicensed to **GPL-3.0-or-later** to match `python-chess` (`GPL-3.0-or-later`) and optional Stockfish (`GPL-3.0`). See `THIRD_PARTY_NOTICES.md`.

## Known Limitations

- Hosted browser-WASM + Postgres mode is experimental and not deployed.
- Live PNG screenshots and `demo.gif` are not yet captured (run `scripts/capture_screenshots.py` with Playwright locally).
- Heuristic tactical detectors fall back to `other` on deep positional mistakes.

See [`CHANGELOG.md`](../CHANGELOG.md) and [`docs/development-log/release-audit.md`](./development-log/release-audit.md) for full details.
