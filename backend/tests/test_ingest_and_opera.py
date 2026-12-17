"""Tests for shared PGN ingestion, clock calculations, and the 1858 Opera Game fixture."""

import chess.pgn
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Game, Move
from app.fetcher.ingest import ingest_pgn
from tests.conftest import FIXTURES_DIR


def test_opera_game_fixture_parses_cleanly_and_dedupes(db_session: Session) -> None:
    """Opera Game parses with python-chess (zero errors) and importing twice yields one game."""
    opera_path = FIXTURES_DIR / "opera_game.pgn"
    pgn_text = opera_path.read_text(encoding="utf-8")

    # Verify raw parsing with python-chess
    with opera_path.open("r", encoding="utf-8") as fh:
        parsed = chess.pgn.read_game(fh)
    assert parsed is not None
    assert parsed.errors == []
    board = parsed.end().board()
    assert board.is_checkmate()

    # First import (case-insensitive username match against Paul Morphy)
    first = ingest_pgn(db_session, pgn_text, my_username="paul morphy")
    assert first.imported == 1
    assert first.duplicates == 0
    assert first.skipped == 0
    assert len(first.game_ids) == 1

    # Second import of the exact same PGN -> duplicate, still only 1 game in DB
    second = ingest_pgn(db_session, pgn_text, my_username="paul morphy")
    assert second.imported == 0
    assert second.duplicates == 1
    assert second.skipped == 0

    total_games = db_session.scalar(select(func.count(Game.id)))
    assert total_games == 1

    game = db_session.scalar(select(Game).where(Game.id == first.game_ids[0]))
    assert game is not None
    assert game.my_color == "white"
    assert game.result == "win"
    assert game.eco == "C41"
    assert game.opening_name == "Philidor Defense"
    assert game.base_seconds == 300
    assert game.increment == 2
    assert game.num_plies == 33

    moves = list(
        db_session.scalars(select(Move).where(Move.game_id == game.id).order_by(Move.ply)).all()
    )
    assert len(moves) == 33

    # Ply 1: 1. e4 {[%clk 0:05:00]}, base=300s, inc=2s -> prev=300s, curr=300s -> 300 - 300 + 2 = 2s
    assert moves[0].san == "e4"
    assert moves[0].uci == "e2e4"
    assert moves[0].color == "white"
    assert moves[0].clock_remaining_ms == 300_000
    assert moves[0].time_spent_ms == 2_000

    # Ply 2: 1... e5 {[%clk 0:04:59]}, prev=300s, curr=299s, inc=2s -> 300 - 299 + 2 = 3s
    assert moves[1].san == "e5"
    assert moves[1].color == "black"
    assert moves[1].clock_remaining_ms == 299_000
    assert moves[1].time_spent_ms == 3_000

    # Ply 3: 2. Nf3 {[%clk 0:04:58]}, prev=300s, curr=298s, inc=2s -> 300 - 298 + 2 = 4s
    assert moves[2].san == "Nf3"
    assert moves[2].time_spent_ms == 4_000

    # Final move: 17. Rd8#
    assert moves[-1].san == "Rd8#"
    assert moves[-1].uci == "d1d8"


def test_multi_game_pgn_ecourl_and_perspective(db_session: Session) -> None:
    """Support multi-game PGNs, ECOUrl opening extraction, and black loss perspective."""
    multi_pgn = """
[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.10"]
[White "OpponentA"]
[Black "MORPHYfan"]
[Result "1-0"]
[TimeControl "180"]
[ECO "B20"]
[ECOUrl "https://www.chess.com/openings/Sicilian-Defense-2.Nf3"]
[Link "https://www.chess.com/game/live/9001"]

1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 1-0

[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.11"]
[White "morphyfan"]
[Black "OpponentB"]
[Result "1/2-1/2"]
[TimeControl "600+5"]
[Link "https://www.chess.com/game/live/9002"]

1. d4 d5 2. c4 e6 1/2-1/2
"""
    res = ingest_pgn(db_session, multi_pgn, my_username="MorphyFan")
    assert res.imported == 2
    assert res.duplicates == 0

    games = list(db_session.scalars(select(Game).order_by(Game.id)).all())
    assert len(games) == 2

    g1, g2 = games
    assert g1.my_color == "black"
    assert g1.result == "loss"
    assert g1.time_class == "blitz"
    assert g1.opening_name == "Sicilian Defense 2.Nf3"

    assert g2.my_color == "white"
    assert g2.result == "draw"
    assert g2.time_class == "rapid"
    assert g2.base_seconds == 600
    assert g2.increment == 5
