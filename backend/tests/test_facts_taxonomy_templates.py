"""Hand-built tactical FEN tests (16+ patterns), taxonomy, templates, reclassify, and PGN export."""

import io
import json

import chess
import chess.pgn
from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.analysis.facts import compute_clock_bucket, extract_move_facts
from app.analysis.service import analyze_game, reclassify_game
from app.analysis.taxonomy import classify_blunder_category
from app.analysis.templates import render_move_template
from app.cli import main as cli_main
from app.db.session import create_db_engine, reset_engine_cache
from app.fetcher.ingest import ingest_pgn
from tests.conftest import FIXTURES_DIR
from tests.test_analysis_and_queue import FakeEvaluator


def _check_pattern(
    *,
    fen_before: str,
    played_uci: str,
    best_uci: str,
    opp_reply_uci: str | None,
    best_pv: list[str] | None = None,
    fen_before_prev: str | None = None,
    classification: str = "blunder",
    mate_before: int | None = None,
    mate_after: int | None = None,
    material_loss_next_2_plies: int = 0,
) -> tuple[dict, str | None, str | None]:
    board = chess.Board(fen_before)
    assert board.is_valid()
    played = chess.Move.from_uci(played_uci)
    assert played in board.legal_moves
    color = "white" if board.turn == chess.WHITE else "black"

    board_after = board.copy()
    board_after.push(played)
    if opp_reply_uci:
        assert chess.Move.from_uci(opp_reply_uci) in board_after.legal_moves

    facts = extract_move_facts(
        fen_before=fen_before,
        uci=played_uci,
        ply=12,
        phase="middlegame",
        best_uci=best_uci,
        best_pv=best_pv or [best_uci],
        opp_best_reply_uci=opp_reply_uci,
        fen_before_prev=fen_before_prev,
    )
    cat, subtype = classify_blunder_category(
        classification=classification,
        color=color,
        my_color=color,
        mate_before=mate_before,
        mate_after=mate_after,
        facts=facts,
        opp_reply_uci=opp_reply_uci,
        material_loss_next_2_plies=material_loss_next_2_plies,
        fen_after=board_after.fen(),
    )
    return facts, cat, subtype


def test_hung_piece_knight_moved_to_undefended_square() -> None:
    """Moving knight onto an attacked, undefended square is classified as hung_piece."""
    fen = "4k3/8/4p3/8/8/2N5/8/4K3 w - - 0 1"
    facts, cat, _ = _check_pattern(
        fen_before=fen,
        played_uci="c3d5",
        best_uci="c3e4",
        opp_reply_uci="e6d5",
    )
    assert any(h["piece"] == "knight" and h["square"] == "d5" for h in facts["hanging_mine_after"])
    assert cat == "hung_piece"


def test_hung_piece_bishop_left_undefended_after_defender_moves() -> None:
    """Moving the sole defender away leaves a bishop hanging."""
    fen = "2r4k/8/8/8/2B5/3Q4/8/4K3 w - - 0 1"
    facts, cat, _ = _check_pattern(
        fen_before=fen,
        played_uci="d3g3",
        best_uci="c4b3",
        opp_reply_uci="c8c4",
    )
    assert any(h["piece"] == "bishop" and h["square"] == "c4" for h in facts["hanging_mine_after"])
    assert cat == "hung_piece"


def test_hung_piece_rook_attacked_by_lower_value_bishop() -> None:
    """A defended rook attacked by a bishop can be captured for net gain (hung_piece)."""
    fen = "4k3/8/1b6/8/8/2P5/8/3RK3 w - - 0 1"
    facts, cat, _ = _check_pattern(
        fen_before=fen,
        played_uci="d1d4",
        best_uci="d1e1",
        opp_reply_uci="b6d4",
    )
    assert any(
        h["piece"] == "rook" and h["square"] == "d4" and h["net_gain"] == 2
        for h in facts["hanging_mine_after"]
    )
    assert cat == "hung_piece"


def test_fork_knight_royal_fork_on_king_and_rook() -> None:
    """Allowing ...Nc2+ forking King on e1 and Rook on a1 yields walked_into_tactic (fork)."""
    fen = "4k3/8/8/8/1n6/7P/8/R3K3 w - - 0 1"
    facts, cat, subtype = _check_pattern(
        fen_before=fen,
        played_uci="h3h4",
        best_uci="a1c1",
        opp_reply_uci="b4c2",
    )
    assert len(facts["tactics_after_reply"]["forks"]) == 1
    assert cat == "walked_into_tactic"
    assert subtype == "fork"


def test_fork_queen_fork_on_king_and_knight() -> None:
    """Allowing a queen check that forks King and undefended Knight yields fork."""
    fen = "3qk3/8/8/8/N7/8/7P/6K1 w - - 0 1"
    facts, cat, subtype = _check_pattern(
        fen_before=fen,
        played_uci="h2h3",
        best_uci="a4c3",
        opp_reply_uci="d8d4",
    )
    assert len(facts["tactics_after_reply"]["forks"]) == 1
    assert cat == "walked_into_tactic"
    assert subtype == "fork"


def test_fork_pawn_fork_on_knight_and_bishop() -> None:
    """Allowing a pawn advance that attacks both Knight and Bishop yields fork."""
    fen = "4k3/8/3p4/8/2N1B3/8/7P/4K3 w - - 0 1"
    facts, cat, subtype = _check_pattern(
        fen_before=fen,
        played_uci="h2h3",
        best_uci="e4d5",
        opp_reply_uci="d6d5",
    )
    assert len(facts["tactics_after_reply"]["forks"]) == 1
    assert cat == "walked_into_tactic"
    assert subtype == "fork"


def test_pin_absolute_bishop_pin_to_king() -> None:
    """Allowing ...Bb4 pinning White Knight on c3 to King on e1 yields pin."""
    fen = "4k3/8/8/b7/8/2N5/1P5P/4K3 w - - 0 1"
    facts, cat, subtype = _check_pattern(
        fen_before=fen,
        played_uci="h2h3",
        best_uci="e1d1",
        opp_reply_uci="a5b4",
    )
    assert len(facts["tactics_after_reply"]["pins"]) >= 1
    assert cat == "walked_into_tactic"
    assert subtype == "pin"


def test_pin_relative_bishop_pin_to_queen() -> None:
    """Allowing ...Bg4 pinning Knight on f3 to Queen on d1 yields relative pin."""
    fen = "2b1k3/8/8/8/8/5N2/6PP/3QK3 w - - 0 1"
    facts, cat, subtype = _check_pattern(
        fen_before=fen,
        played_uci="h2h3",
        best_uci="h2h4",
        opp_reply_uci="c8g4",
    )
    assert any(
        p["pinned_piece"] == "knight" and not p["absolute"]
        for p in facts["tactics_after_reply"]["pins"]
    )
    assert cat == "walked_into_tactic"
    assert subtype == "pin"


def test_skewer_rook_skewers_king_to_queen() -> None:
    """Allowing ...Re8+ skewering White King on e4 to Queen on e1 yields skewer."""
    fen = "3r2k1/8/8/8/4K3/8/7P/4Q3 w - - 0 1"
    facts, cat, subtype = _check_pattern(
        fen_before=fen,
        played_uci="h2h3",
        best_uci="e4d4",
        opp_reply_uci="d8e8",
    )
    assert len(facts["tactics_after_reply"]["skewers"]) >= 1
    assert cat == "walked_into_tactic"
    assert subtype == "skewer"


def test_discovered_attack_knight_moves_revealing_bishop_on_queen() -> None:
    """Moving a blocking piece on opp_best_reply creates a discovered_attack."""
    fen = "4k3/1b6/8/3n4/8/5Q2/6PP/4K3 w - - 0 1"
    facts, cat, subtype = _check_pattern(
        fen_before=fen,
        played_uci="h2h3",
        best_uci="f3e4",
        opp_reply_uci="d5f4",
    )
    assert len(facts["tactics_after_reply"]["discovered_attacks"]) >= 1
    assert cat == "walked_into_tactic"
    assert subtype == "discovered_attack"


def test_back_rank_mate_threat_without_luft() -> None:
    """Leaving the back rank unguarded with no luft triggers back_rank category."""
    fen = "r1k5/8/8/8/8/8/4RPPP/6K1 w - - 0 1"
    facts, cat, _ = _check_pattern(
        fen_before=fen,
        played_uci="e2b2",
        best_uci="e2e1",
        opp_reply_uci="a8a1",
    )
    assert facts["tactics_after_reply"]["back_rank_weakness"] is True
    assert cat == "back_rank"


def test_back_rank_queen_invasion_on_first_rank() -> None:
    """Back-rank queen invasion while King lacks escape squares yields back_rank."""
    fen = "3qk3/8/8/8/8/8/2R2PPP/6K1 w - - 0 1"
    facts, cat, _ = _check_pattern(
        fen_before=fen,
        played_uci="c2b2",
        best_uci="c2c1",
        opp_reply_uci="d8d1",
    )
    assert facts["tactics_after_reply"]["back_rank_weakness"] is True
    assert cat == "back_rank"


def test_missed_mate_in_one_white() -> None:
    """Passing up a forced mate (mate_before=1, mate_after=None) yields missed_mate."""
    fen = "6k1/5ppp/8/8/8/5Q2/7P/6K1 w - - 0 1"
    _, cat, _ = _check_pattern(
        fen_before=fen,
        played_uci="h2h3",
        best_uci="f3a8",
        opp_reply_uci="g8f8",
        mate_before=1,
        mate_after=None,
    )
    assert cat == "missed_mate"


def test_missed_mate_for_black() -> None:
    """Black passing up a forced mate (mate_before=-1) yields missed_mate."""
    fen = "6k1/7p/8/8/8/8/r4PPP/6K1 b - - 0 1"
    _, cat, _ = _check_pattern(
        fen_before=fen,
        played_uci="h7h6",
        best_uci="a2a1",
        opp_reply_uci="g1f1",
        mate_before=-1,
        mate_after=None,
    )
    assert cat == "missed_mate"


def test_ignored_threat_rook_attacked_by_previous_move() -> None:
    """Ignoring an opponent's immediate attack from the prior move yields ignored_threat."""
    fen_before_prev = "4kb2/8/8/8/3R4/8/7P/4K3 b - - 0 1"
    b = chess.Board(fen_before_prev)
    b.push_uci("f8c5")
    fen_before = b.fen()

    facts, cat, _ = _check_pattern(
        fen_before=fen_before,
        played_uci="h2h3",
        best_uci="d4d8",
        opp_reply_uci="c5d4",
        fen_before_prev=fen_before_prev,
        material_loss_next_2_plies=5,
    )
    assert len(facts["newly_attacked_by_prev_move"]) >= 1
    assert cat == "ignored_threat"


def test_missed_capture_free_queen_passed_up() -> None:
    """Passing up a free Queen capture when nothing is hanging yields missed_capture."""
    fen = "4k3/8/8/3q4/8/5N2/7P/3QK3 w - - 0 1"
    facts, cat, _ = _check_pattern(
        fen_before=fen,
        played_uci="h2h3",
        best_uci="d1d5",
        opp_reply_uci="d5f5",
        best_pv=["d1d5"],
    )
    assert facts["best_move_is_capture"] is True
    assert facts["best_line_material_gain_3ply"] == 9
    assert cat == "missed_capture"


def test_king_safety_exposed_king_zone_under_check() -> None:
    """Leaving the king exposed to a multi-attacker check yields king_safety."""
    fen = "k7/8/3b4/8/7q/8/2P2P2/4R1K1 w - - 0 1"
    facts, cat, _ = _check_pattern(
        fen_before=fen,
        played_uci="c2c3",
        best_uci="e1e4",
        opp_reply_uci="h4h2",
    )
    assert facts["tactics_after_reply"]["king_safety_issue"] is True
    assert cat == "king_safety"


def test_clock_buckets_and_time_pressure_flag() -> None:
    """Clock buckets >40%, 20-40%, 10-20%, <10% and time_pressure flag work accurately."""
    assert compute_clock_bucket(150_000, 300) == (">40%", False)
    assert compute_clock_bucket(90_000, 300) == ("20-40%", False)
    assert compute_clock_bucket(45_000, 300) == ("10-20%", False)
    assert compute_clock_bucket(20_000, 300) == ("<10%", True)
    assert compute_clock_bucket(None, 300) == (None, False)


def test_template_determinism_variants_and_design_voice() -> None:
    """Templates are deterministic per (game_id, ply), have >=3 variants, and follow DESIGN voice."""
    facts = {
        "moved_piece": "knight",
        "from_square": "g1",
        "to_square": "f3",
        "captured_piece": None,
        "is_trade": False,
        "is_check": False,
        "is_checkmate": False,
        "is_castling": False,
        "castling_side": None,
        "promotion": None,
        "development": True,
    }
    outputs = {
        render_move_template(
            game_id=gid,
            ply=3,
            san="Nf3",
            color="white",
            my_color="white",
            classification="best",
            blunder_category=None,
            missed_win=False,
            opening_name="Philidor Defense",
            best_san="Nf3",
            eval_after_cp=26,
            mate_after=None,
            facts=facts,
        )
        for gid in range(1, 20)
    }
    assert len(outputs) == 3
    for text in outputs:
        assert text.startswith(("You", "Nf3"))
        assert "!" not in text
        assert "Oops" not in text

    first = render_move_template(
        game_id=7,
        ply=3,
        san="Nf3",
        color="white",
        my_color="white",
        classification="best",
        blunder_category=None,
        missed_win=False,
        opening_name="Philidor Defense",
        best_san="Nf3",
        eval_after_cp=26,
        mate_after=None,
        facts=facts,
    )
    second = render_move_template(
        game_id=7,
        ply=3,
        san="Nf3",
        color="white",
        my_color="white",
        classification="best",
        blunder_category=None,
        missed_win=False,
        opening_name="Philidor Defense",
        best_san="Nf3",
        eval_after_cp=26,
        mate_after=None,
        facts=facts,
    )
    assert first == second


def test_reclassify_cli_and_export_pgn_roundtrip(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    db_url: str,
) -> None:
    """Analyzing populates facts & templates; reclassify restores them; export.pgn is valid PGN."""
    opera_pgn = (FIXTURES_DIR / "opera_game.pgn").read_text(encoding="utf-8")
    imp = client.post(
        "/api/games/import-pgn",
        json={"pgn": opera_pgn, "my_username": "Paul Morphy"},
    )
    assert imp.status_code == 200
    game_id = imp.json()["game_ids"][0]

    fake = FakeEvaluator()
    engine = create_db_engine(db_url)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    try:
        with factory() as sess:
            game = analyze_game(sess, game_id, fake, depth=10, multipv=3)
            assert all(m.facts_json and m.template_text for m in game.moves)

            # Clear facts/templates, then restore via reclassify_game without running Stockfish
            for m in game.moves:
                m.facts_json = None
                m.template_text = None
                m.blunder_category = None
            sess.commit()

            reclassified = reclassify_game(sess, game_id)
            assert all(m.facts_json and m.template_text for m in reclassified.moves)
            parsed_facts = json.loads(reclassified.moves[0].facts_json or "{}")
            assert parsed_facts["moved_piece"] == "pawn"
            assert parsed_facts["clock_bucket"] == ">40%"
    finally:
        engine.dispose()

    monkeypatch.setenv("DATABASE_URL", db_url)
    reset_engine_cache()
    assert cli_main(["reclassify", "--game", str(game_id)]) == 0
    reset_engine_cache()

    export_resp = client.get(f"/api/games/{game_id}/export.pgn")
    assert export_resp.status_code == 200
    assert "application/x-chess-pgn" in export_resp.headers["content-type"]

    pgn_out = export_resp.text
    assert "[%eval" in pgn_out
    reparsed = chess.pgn.read_game(io.StringIO(pgn_out))
    assert reparsed is not None
    assert reparsed.errors == []
    first_node = reparsed.next()
    assert first_node is not None
    assert len(first_node.comments) >= 1
