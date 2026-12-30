# Demo Dataset

This directory contains an anonymized, compressed snapshot of 20 real analyzed blitz games so anyone can run Blunderproof in under two minutes with **no Stockfish binary, no chess.com account, and no LLM API keys**.

## Files

| File | Description |
|------|-------------|
| `demo_games.json.gz` | Gzip-compressed JSON bundle containing 20 games, 1,287 moves, 1,245 cached multi-PV position evaluations, and 128 stored coach explanations (~206 KB). |
| `manifest.json` | Schema version and aggregate counts for the bundle. |

## Anonymization

Produced with:

```bash
cd backend
python -m app.cli export-analysis --limit 20 --anonymize --out ../demo
```

The exporter applies the following transformations:
- Replaces player usernames with `"You"` and `"Opponent"` across game metadata, PGN headers, `termination` strings, and explanation text.
- Removes `url`, `external_id`, `Link`, `ECOUrl`, `Date`, `UTCDate`, `UTCTime`, `StartTime`, `EndTime`, `EndDate`, and FIDE ID tags.
- Replaces `Event` and `Site` tags with `"Demo"`.
- Exports **no** settings, API keys, tokens, or provider configs.

## Seeding

```bash
cd backend
python -m app.cli seed-demo --dir ../demo --db ../data/demo.db
```

`seed-demo` applies Alembic migrations, loads ECO positions and the openings catalog, imports the cached evaluations, runs pure Stage 2 analysis (classification, highlights, facts, blunder taxonomy, templates, accuracy, and drill generation) without invoking Stockfish, and loads the stored explanations. Running it again is idempotent.
