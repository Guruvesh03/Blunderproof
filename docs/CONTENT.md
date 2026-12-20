# Opening Content Pipeline

Opening Academy combines two complementary data sources:

1. **ECO-driven catalog (`data/eco/*.tsv`)**: Lichess `chess-openings` positions (CC0-1.0) grouped into 154 families using `data/openings/tags.yml`, `data/openings/overrides.yml`, and `backend/config/openings_scoring.toml`. Run `python -m app.cli load-eco` and `python -m app.cli build-catalog` to populate `eco`, `openings_catalog`, and `openings_catalog_eco`.
2. **Curated Academy courses (`data/openings/*.json`)**: Rich structured courses containing ideas, plans, pawn structures, mistakes to avoid, annotated lines, and Stockfish-verified traps (`family_id` linked to `openings_catalog`).

## Commands

```bash
# Validate every course JSON against python-chess legality (and optionally Stockfish)
python scripts/validate_courses.py

# Draft a new course JSON from an opening config (requires configured LLM + Stockfish)
python scripts/generate_course.py

# Mark a reviewed course ready for display by default
cd backend
python -m app.cli review-course <course_id>
```

Unvalidated courses are hidden from the Academy by default.
