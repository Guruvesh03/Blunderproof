"""Tests for Stockfish-free demo seeding and Stage 2 classification fidelity."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import PROJECT_ROOT
from app.db.models import Game, Move
from app.demo import DEMO_BUNDLE_NAME, seed_demo


def test_seed_demo_without_stockfish_is_idempotent_and_matches_classifications(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """seed-demo works with STOCKFISH_PATH unset, is idempotent, and matches stored classifications."""
    demo_dir = PROJECT_ROOT / "demo"
    bundle_path = demo_dir / DEMO_BUNDLE_NAME
    assert bundle_path.is_file(), "demo/demo_games.json.gz must exist"

    monkeypatch.setenv("STOCKFISH_PATH", "")
    db_path = tmp_path / "demo_test.db"

    first = seed_demo(demo_dir=demo_dir, db_path=db_path)
    assert first["imported"] == 20
    assert first["skipped"] == 0
    assert first["drills_total"] > 0

    second = seed_demo(demo_dir=demo_dir, db_path=db_path)
    assert second["imported"] == 0
    assert second["skipped"] == 20

    bundle = json.loads(gzip.open(bundle_path, "rt", encoding="utf-8").read())
    expected_by_ext: dict[str, dict[int, str | None]] = {
        g["external_id"]: {m["ply"]: m["expected_classification"] for m in g["moves"]}
        for g in bundle["games"]
    }

    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    SessionLocal = sessionmaker(bind=engine)
    with SessionLocal() as db:
        games = list(db.scalars(select(Game)).all())
        assert len(games) == 20
        for g in games:
            assert g.analysis_status == "done"
            assert g.my_username == "You"
            assert g.opponent_username == "Opponent"
            assert g.url is None
            moves = list(db.scalars(select(Move).where(Move.game_id == g.id)).all())
            expected_map = expected_by_ext[g.external_id]
            for mv in moves:
                assert mv.classification == expected_map[mv.ply]
    engine.dispose()
