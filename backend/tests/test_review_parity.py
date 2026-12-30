"""Synthetic unit and API tests for Review Parity features."""

from __future__ import annotations

import json

from alembic.config import Config
import chess
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from alembic import command
from app.analysis.classify import detect_move_highlight
from app.analysis.review_summary import compute_review_summary
from app.db.models import Game, Move, Position


def _seed_synthetic_game(db: Session) -> Game:
    game = Game(
        source="pgn",
        external_id="synthetic-review-parity-1",
        my_color="white",
        my_username="Hero",
        opponent_username="Rival",
        my_rating=1450,
        opponent_rating=1460,
        result="win",
        termination="resignation",
        eco="C50",
        opening_name="Italian Game",
        pgn="1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. d3 d6 1-0",
        num_plies=8,
        analysis_status="done",
        accuracy_me=78.5,
        accuracy_opp=71.2,
    )
    db.add(game)
    db.flush()

    b = chess.Board()
    rows = [
        # ply, san, is_book, cls, highlight, missed_win, acc, phase, wb, wa, cp_b, cp_a
        (1, "e4", True, "book", None, False, None, "opening", 52.0, 52.0, 20, 20),
        (2, "e5", True, "book", None, False, None, "opening", 48.0, 48.0, 20, 20),
        (3, "Nf3", False, "best", "great", False, 100.0, "opening", 52.0, 52.0, 20, 20),
        (
            4,
            "Nc6",
            False,
            "blunder",
            None,
            False,
            15.0,
            "opening",
            48.0,
            22.0,
            20,
            240,
        ),  # opp blunder!
        (
            5,
            "Bc4",
            False,
            "mistake",
            None,
            False,
            40.0,
            "middlegame",
            78.0,
            62.0,
            240,
            120,
        ),  # failed to punish!
        (6, "Bc5", False, "good", None, False, 90.0, "middlegame", 38.0, 35.0, 120, 140),
        (7, "d3", False, "best", "brilliant", False, 100.0, "endgame", 65.0, 65.0, 140, 140),
        (8, "d6", False, "best", None, False, 100.0, "endgame", 35.0, 35.0, 140, 140),
    ]
    for ply, san, is_book, cls, hl, mw, acc, phase, wb, wa, cpb, cpa in rows:
        fen_before = b.fen()
        mv = b.parse_san(san)
        b.push(mv)
        fen_after = b.fen()
        db.add(
            Move(
                game_id=game.id,
                ply=ply,
                san=san,
                uci=mv.uci(),
                fen_before=fen_before,
                fen_after=fen_after,
                color="white" if ply % 2 == 1 else "black",
                is_book=is_book,
                classification=cls,
                highlight=hl,
                missed_win=mw,
                accuracy=acc,
                phase=phase,
                win_pct_before=wb,
                win_pct_after=wa,
                eval_before_cp=cpb,
                eval_after_cp=cpa,
                best_uci=mv.uci(),
                best_san=san,
                best_line_json=json.dumps(
                    [{"move_uci": mv.uci(), "cp": cpb, "mate": None, "pv": [mv.uci()]}]
                ),
            )
        )
    db.commit()
    db.refresh(game)
    return game


def test_great_and_brilliant_thresholds() -> None:
    """Verify exact boundary behavior for Great (!) and Brilliant (!!)."""
    # Great: exact top move, gap >= 15, win% before in [20, 80]
    assert (
        detect_move_highlight(
            is_book=False,
            played_uci="e2e4",
            top_uci="e2e4",
            win_pct_before=50.0,
            win_pct_after=50.0,
            second_best_win_pct=35.0,  # exactly 15.0 gap
            best_line_material_delta_3ply=0,
        )
        == "great"
    )
    # Just below 15.0 gap -> None
    assert (
        detect_move_highlight(
            is_book=False,
            played_uci="e2e4",
            top_uci="e2e4",
            win_pct_before=50.0,
            win_pct_after=50.0,
            second_best_win_pct=35.1,
            best_line_material_delta_3ply=0,
        )
        is None
    )
    # Just below 20% or above 80% before -> None
    assert (
        detect_move_highlight(
            is_book=False,
            played_uci="e2e4",
            top_uci="e2e4",
            win_pct_before=19.9,
            win_pct_after=19.9,
            second_best_win_pct=0.0,
            best_line_material_delta_3ply=0,
        )
        is None
    )
    assert (
        detect_move_highlight(
            is_book=False,
            played_uci="e2e4",
            top_uci="e2e4",
            win_pct_before=80.1,
            win_pct_after=80.1,
            second_best_win_pct=50.0,
            best_line_material_delta_3ply=0,
        )
        is None
    )
    # Not top move -> never Great
    assert (
        detect_move_highlight(
            is_book=False,
            played_uci="d2d4",
            top_uci="e2e4",
            win_pct_before=50.0,
            win_pct_after=49.5,
            second_best_win_pct=20.0,
            best_line_material_delta_3ply=0,
        )
        is None
    )

    # Brilliant: top or <= 2 win% loss, before <= 80, after >= 45, material delta <= -2
    assert (
        detect_move_highlight(
            is_book=False,
            played_uci="f3g5",
            top_uci="e2e4",
            win_pct_before=60.0,
            win_pct_after=58.0,  # exactly 2.0 loss
            second_best_win_pct=55.0,
            best_line_material_delta_3ply=-2,  # exactly -2
        )
        == "brilliant"
    )
    # Sacrifice only -1 -> None
    assert (
        detect_move_highlight(
            is_book=False,
            played_uci="f3g5",
            top_uci="f3g5",
            win_pct_before=60.0,
            win_pct_after=60.0,
            second_best_win_pct=55.0,
            best_line_material_delta_3ply=-1,
        )
        is None
    )
    # Loss > 2.0 -> None
    assert (
        detect_move_highlight(
            is_book=False,
            played_uci="f3g5",
            top_uci="e2e4",
            win_pct_before=60.0,
            win_pct_after=57.9,
            second_best_win_pct=50.0,
            best_line_material_delta_3ply=-3,
        )
        is None
    )
    # Win% after < 45 -> NOT Brilliant (falls back to Great if gap >= 15, else None)
    assert (
        detect_move_highlight(
            is_book=False,
            played_uci="f3g5",
            top_uci="f3g5",
            win_pct_before=46.0,
            win_pct_after=44.9,
            second_best_win_pct=30.0,
            best_line_material_delta_3ply=-3,
        )
        == "great"
    )
    assert (
        detect_move_highlight(
            is_book=False,
            played_uci="f3g5",
            top_uci="f3g5",
            win_pct_before=46.0,
            win_pct_after=44.9,
            second_best_win_pct=40.0,
            best_line_material_delta_3ply=-3,
        )
        is None
    )
    # Book moves are never highlighted
    assert (
        detect_move_highlight(
            is_book=True,
            played_uci="e2e4",
            top_uci="e2e4",
            win_pct_before=52.0,
            win_pct_after=52.0,
            second_best_win_pct=10.0,
            best_line_material_delta_3ply=-3,
        )
        is None
    )


def test_review_summary_counts_and_key_moments(client: TestClient, db_session: Session) -> None:
    """GET /api/games/{id}/review-summary returns accurate counts, phase accuracies, swings, and key moments."""
    game = _seed_synthetic_game(db_session)

    # Pure function + HTTP endpoint match
    pure = compute_review_summary(game)
    resp = client.get(f"/api/games/{game.id}/review-summary")
    assert resp.status_code == 200
    data = resp.json()
    assert data["game_id"] == pure["game_id"]
    assert data["opening_name"] == "Italian Game"
    assert data["book_ended_ply"] == 2

    # Counts incl. book and highlights (base classifications unchanged)
    assert data["me"]["counts"]["book"] == 1
    assert data["me"]["counts"]["best"] == 2
    assert data["me"]["counts"]["mistake"] == 1
    assert data["me"]["counts"]["great"] == 1
    assert data["me"]["counts"]["brilliant"] == 1
    assert data["opponent"]["counts"]["book"] == 1
    assert data["opponent"]["counts"]["blunder"] == 1

    # Phase accuracies
    assert data["me"]["phase_accuracy"]["opening"] == 100.0
    assert data["me"]["phase_accuracy"]["middlegame"] == 40.0
    assert data["me"]["phase_accuracy"]["endgame"] == 100.0

    # Biggest swings sorted descending (ply 4 = 26%, ply 5 = 16%)
    assert data["biggest_swings"][0]["ply"] == 4
    assert data["biggest_swings"][0]["abs_swing"] == 26.0
    assert data["biggest_swings"][1]["ply"] == 5

    # Key moments: ply 4 (opponent unpunished blunder + >=15 swing), ply 5 (my mistake + >=15 swing)
    km_by_ply = {km["ply"]: km for km in data["key_moments"]}
    assert 4 in km_by_ply
    assert km_by_ply[4]["owner"] == "opponent"
    assert "unpunished_blunder" in km_by_ply[4]["reasons"]
    assert "big_swing" in km_by_ply[4]["reasons"]
    assert 5 in km_by_ply
    assert km_by_ply[5]["owner"] == "mine"
    assert "mistake" in km_by_ply[5]["reasons"]

    # 404 on missing game
    assert client.get("/api/games/999999/review-summary").status_code == 404


def test_eval_multipv_limit_and_try_again_grading(client: TestClient, db_session: Session) -> None:
    """POST /api/eval rejects multipv > 3; try-again grades with < 5 win% cache rule."""
    bad = client.post("/api/eval", json={"fen": chess.STARTING_FEN, "multipv": 4})
    assert bad.status_code == 422

    # Seed a game + cached candidate position eval for try-again
    game = _seed_synthetic_game(db_session)
    mv5 = next(m for m in game.moves if m.ply == 5)
    # Exact top move accepted with 0.0 loss
    ok = client.post(
        f"/api/games/{game.id}/moves/{mv5.ply}/try-again",
        json={"move_uci": mv5.best_uci},
    )
    assert ok.status_code == 200
    assert ok.json()["accepted"] is True
    assert ok.json()["win_pct_loss"] == 0.0

    # Cache a poor alternative (c2c3 losing > 5 win%)
    b = chess.Board(mv5.fen_before)
    bad_mv = b.parse_san("c3")
    b.push(bad_mv)
    db_session.add(
        Position(
            fen=b.fen(),
            depth=12,
            multipv_json=json.dumps([{"move_uci": "d7d6", "cp": 0, "mate": None, "pv": ["d7d6"]}]),
        )
    )
    db_session.commit()

    best_board = chess.Board(mv5.fen_before)
    best_board.push(chess.Move.from_uci(mv5.best_uci))
    db_session.add(
        Position(
            fen=best_board.fen(),
            depth=12,
            multipv_json=json.dumps(
                [{"move_uci": "d7d6", "cp": 240, "mate": None, "pv": ["d7d6"]}]
            ),
        )
    )
    db_session.commit()

    fail = client.post(
        f"/api/games/{game.id}/moves/{mv5.ply}/try-again",
        json={"move_uci": bad_mv.uci()},
    )
    assert fail.status_code == 200
    assert fail.json()["accepted"] is False
    assert fail.json()["win_pct_loss"] >= 5.0
    assert "win%" in fail.json()["reason"]

    # Illegal move rejected with 400
    illegal = client.post(
        f"/api/games/{game.id}/moves/{mv5.ply}/try-again",
        json={"move_uci": "e1e8"},
    )
    assert illegal.status_code == 400

    # Preview mode never alters game state (verify move rows remain identical)
    after_game = client.get(f"/api/games/{game.id}").json()
    assert len(after_game["moves"]) == 8
    assert after_game["moves"][4]["uci"] == mv5.uci


def test_alembic_upgrade_0004_move_highlight(tmp_path) -> None:
    """Verify Alembic migration 0004_move_highlight cleanly adds moves.highlight."""
    db_path = tmp_path / "highlight_upgrade.db"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")

    command.upgrade(cfg, "0003_opening_practice")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    cols_before = {c["name"] for c in inspect(engine).get_columns("moves")}
    assert "highlight" not in cols_before

    command.upgrade(cfg, "head")
    cols_after = {c["name"] for c in inspect(engine).get_columns("moves")}
    assert "highlight" in cols_after
    engine.dispose()
