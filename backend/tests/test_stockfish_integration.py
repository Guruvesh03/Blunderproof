"""Optional Stockfish integration tests (skipped unless STOCKFISH_PATH is set)."""

import os
from pathlib import Path

import chess
import pytest
from sqlalchemy.orm import Session

from app.analysis.service import analyze_game
from app.engine.stockfish import StockfishEvaluator
from app.fetcher.ingest import ingest_pgn
from tests.conftest import FIXTURES_DIR

STOCKFISH_PATH = os.environ.get("STOCKFISH_PATH", "").strip()
_STOCKFISH_EXISTS = bool(STOCKFISH_PATH and Path(STOCKFISH_PATH).exists())

pytestmark = pytest.mark.skipif(
    not _STOCKFISH_EXISTS,
    reason="STOCKFISH_PATH not set or missing on disk; skipping native Stockfish integration tests.",
)


def test_stockfish_evaluates_start_and_analyzes_opera_game(db_session: Session) -> None:
    """Run Stockfish on start position and analyze the full Opera Game fixture."""
    evaluator = StockfishEvaluator(STOCKFISH_PATH, threads=2, hash_mb=64)
    try:
        lines = evaluator.evaluate(chess.STARTING_FEN, depth=10, multipv=3)
        assert len(lines) == 3
        assert lines[0].move_uci != ""

        opera_pgn = (FIXTURES_DIR / "opera_game.pgn").read_text(encoding="utf-8")
        res = ingest_pgn(db_session, opera_pgn, my_username="Paul Morphy")
        game = analyze_game(db_session, res.game_ids[0], evaluator, depth=10, multipv=3)

        assert game.analysis_status == "done"
        assert game.accuracy_me is not None
        assert game.accuracy_me > 70.0
        assert len(game.moves) == 33
        assert game.moves[-1].san == "Rd8#"
        assert game.moves[-1].mate_after == 0
        assert game.moves[-1].win_pct_after == 100.0
        assert all(m.classification is not None for m in game.moves)

        # Verify configurable-strength play_move works and restores full strength cleanly
        play_res = evaluator.play_move(chess.STARTING_FEN, difficulty="casual")
        mv = chess.Move.from_uci(play_res.move_uci)
        assert mv in chess.Board().legal_moves
        assert play_res.difficulty == "casual"
        assert play_res.uci_elo == 1350
    finally:
        evaluator.close()
