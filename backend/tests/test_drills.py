"""Tests for drill generation, Leitner scheduling, and depth-12 answer grading."""

from datetime import UTC, datetime, timedelta
import json

import chess
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.deps import get_evaluator
from app.core.config import get_settings
from app.core.settings_store import update_runtime_settings
from app.db.models import Drill, DrillReview, Explanation, Game, Move, Position
from app.drills.service import LEITNER_INTERVAL_DAYS, compute_next_leitner_state
from app.engine.base import EvalLine, Evaluator


class MappedEvaluator(Evaluator):
    """Deterministic evaluator mapping FEN -> EvalLine(cp/mate)."""

    def __init__(self, eval_by_fen: dict[str, list[EvalLine]], default_cp: int = 0) -> None:
        self._eval_by_fen = eval_by_fen
        self._default_cp = default_cp
        self.calls: list[tuple[str, int, int]] = []

    def evaluate(self, fen: str, depth: int = 14, multipv: int = 3) -> list[EvalLine]:
        self.calls.append((fen, depth, multipv))
        if fen in self._eval_by_fen:
            return self._eval_by_fen[fen][:multipv]
        board = chess.Board(fen)
        legal = list(board.legal_moves)
        first = legal[0].uci() if legal else ""
        return [
            EvalLine(move_uci=first, cp=self._default_cp, mate=None, pv=[first] if first else [])
        ]


def _seed_analyzed_game_for_drills(db_session) -> dict[str, str]:
    now = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    game = Game(
        source="pgn",
        external_id="drill-seed-game-1",
        played_at=now,
        time_class="blitz",
        time_control="180+0",
        base_seconds=180,
        increment=0,
        rated=True,
        my_color="white",
        my_username="hero",
        opponent_username="villain",
        my_rating=1500,
        opponent_rating=1510,
        result="loss",
        opening_name="Italian Game",
        pgn="1. e4 e5 2. Nf3 Nc6",
        num_plies=4,
        analysis_status="done",
    )
    db_session.add(game)
    db_session.flush()

    # Position 1: starting position for a missed win / mistake by white
    b1 = chess.Board()
    fen1_before = b1.fen()
    m1_played = chess.Move.from_uci("e2e3")
    b1_after = b1.copy()
    b1_after.push(m1_played)
    fen1_after = b1_after.fen()

    b1_best = b1.copy()
    b1_best.push(chess.Move.from_uci("e2e4"))
    fen1_best_after = b1_best.fen()

    b1_alt_good = b1.copy()
    b1_alt_good.push(chess.Move.from_uci("d2d4"))
    fen1_alt_after = b1_alt_good.fen()

    b1_bad = b1.copy()
    b1_bad.push(chess.Move.from_uci("g2g4"))
    fen1_bad_after = b1_bad.fen()

    # Move 1: White inaccuracy (should NOT generate a drill unless missed_win=True)
    db_session.add(
        Move(
            game_id=game.id,
            ply=1,
            san="e3",
            uci="e2e3",
            fen_before=fen1_before,
            fen_after=fen1_after,
            color="white",
            is_book=False,
            eval_before_cp=30,
            eval_after_cp=0,
            win_pct_before=53.0,
            win_pct_after=50.0,
            best_uci="e2e4",
            best_san="e4",
            best_line_json=json.dumps(["e2e4", "e7e5"]),
            classification="inaccuracy",
            missed_win=False,
            phase="opening",
            blunder_category="other",
            template_text="e3 was slightly passive.",
        )
    )

    # Move 2: Opponent blunder (Black, should NOT generate a drill for MY side)
    opp_fen_before = fen1_after
    b2 = chess.Board(opp_fen_before)
    m2 = chess.Move.from_uci("e7e5")
    b2_after = b2.copy()
    b2_after.push(m2)
    db_session.add(
        Move(
            game_id=game.id,
            ply=2,
            san="e5",
            uci="e7e5",
            fen_before=opp_fen_before,
            fen_after=b2_after.fen(),
            color="black",
            is_book=False,
            eval_before_cp=0,
            eval_after_cp=400,
            win_pct_before=50.0,
            win_pct_after=15.0,
            best_uci="d7d5",
            best_san="d5",
            best_line_json=json.dumps(["d7d5"]),
            classification="blunder",
            missed_win=False,
            phase="opening",
            blunder_category=None,
            template_text="Opponent blundered.",
        )
    )

    # Move 3: White mistake (should generate a drill, category=hung_piece)
    fen3_before = b2_after.fen()
    b3 = chess.Board(fen3_before)
    m3_played = chess.Move.from_uci("f1c4")
    b3_after = b3.copy()
    b3_after.push(m3_played)
    b3_best = b3.copy()
    b3_best.push(chess.Move.from_uci("d2d4"))
    db_session.add(
        Move(
            game_id=game.id,
            ply=3,
            san="Bc4",
            uci="f1c4",
            fen_before=fen3_before,
            fen_after=b3_after.fen(),
            color="white",
            is_book=False,
            eval_before_cp=350,
            eval_after_cp=40,
            win_pct_before=78.0,
            win_pct_after=53.7,
            best_uci="d2d4",
            best_san="d4",
            best_line_json=json.dumps(["d2d4", "e5d4", "d1d4"]),
            classification="mistake",
            missed_win=False,
            phase="opening",
            blunder_category="hung_piece",
            template_text="Bc4 hung a piece.",
        )
    )
    db_session.add(
        Explanation(
            game_id=game.id,
            ply=3,
            kind="move",
            provider="gemini",
            model="gemini-test",
            prompt_version="v1",
            input_hash="hash-game1-ply3",
            text=json.dumps(
                {
                    "explanation": "Play d4 instead of Bc4 to keep the extra control.",
                    "lesson": "Check what your bishop targets before developing.",
                    "pattern": "hung_piece",
                }
            ),
        )
    )

    # Move 5: White missed win (inaccuracy/good eval swing flagged missed_win=True -> generates drill)
    fen5_before = "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"
    b5 = chess.Board(fen5_before)
    m5_played = chess.Move.from_uci("b1c3")
    b5_after = b5.copy()
    b5_after.push(m5_played)
    db_session.add(
        Move(
            game_id=game.id,
            ply=5,
            san="Nc3",
            uci="b1c3",
            fen_before=fen5_before,
            fen_after=b5_after.fen(),
            color="white",
            is_book=False,
            eval_before_cp=420,
            eval_after_cp=60,
            win_pct_before=82.5,
            win_pct_after=55.5,
            best_uci="f1b5",
            best_san="Bb5",
            best_line_json=json.dumps(["f1b5", "a7a6", "b5a4"]),
            classification="inaccuracy",
            missed_win=True,
            phase="opening",
            blunder_category="walked_into_tactic",
            template_text="You missed Bb5, keeping decisive pressure.",
        )
    )

    # Second game with duplicate FEN of Move 3 -> must be deduped on generation
    game2 = Game(
        source="pgn",
        external_id="drill-seed-game-2",
        played_at=now - timedelta(hours=1),
        time_class="blitz",
        time_control="180+0",
        base_seconds=180,
        increment=0,
        rated=True,
        my_color="white",
        my_username="hero",
        opponent_username="other",
        result="loss",
        opening_name="King's Pawn",
        pgn="1. e3 e5 2. Qh5",
        num_plies=3,
        analysis_status="done",
    )
    db_session.add(game2)
    db_session.flush()
    db_session.add(
        Move(
            game_id=game2.id,
            ply=3,
            san="Qh5",
            uci="d1h5",
            fen_before=fen3_before,
            fen_after=fen3_before,
            color="white",
            is_book=False,
            eval_before_cp=200,
            eval_after_cp=-300,
            win_pct_before=67.0,
            win_pct_after=25.0,
            best_uci="d2d4",
            best_san="d4",
            best_line_json=json.dumps(["d2d4"]),
            classification="blunder",
            missed_win=False,
            phase="opening",
            blunder_category="hung_piece",
            template_text="Qh5 blundered.",
        )
    )
    db_session.commit()

    return {
        "fen1_best_after": fen1_best_after,
        "fen1_alt_after": fen1_alt_after,
        "fen1_bad_after": fen1_bad_after,
        "fen3_before": fen3_before,
        "fen3_best_after": b3_best.fen(),
        "fen5_before": fen5_before,
    }


def test_leitner_box_intervals_and_transitions():
    base = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)
    assert LEITNER_INTERVAL_DAYS == (0, 1, 3, 7, 14, 30)

    # Box 0 correct & fast -> Box 1 (+1 day)
    box, due, verdict = compute_next_leitner_state(0, is_correct=True, within_time=True, now=base)
    assert (box, due, verdict) == (1, base + timedelta(days=1), "correct")

    # Box 2 correct & fast -> Box 3 (+7 days)
    box, due, verdict = compute_next_leitner_state(2, is_correct=True, within_time=True, now=base)
    assert (box, due, verdict) == (3, base + timedelta(days=7), "correct")

    # Box 5 caps at Box 5 (+30 days)
    box, due, verdict = compute_next_leitner_state(5, is_correct=True, within_time=True, now=base)
    assert (box, due, verdict) == (5, base + timedelta(days=30), "correct")

    # Correct but slow: stays in Box 3 (+7 days)
    box, due, verdict = compute_next_leitner_state(3, is_correct=True, within_time=False, now=base)
    assert (box, due, verdict) == (3, base + timedelta(days=7), "slow")

    # Wrong: back to Box 1 (+1 day) even from Box 4
    box, due, verdict = compute_next_leitner_state(4, is_correct=False, within_time=True, now=base)
    assert (box, due, verdict) == (1, base + timedelta(days=1), "wrong")


def test_generate_drills_dedupes_and_includes_missed_wins(client: TestClient, db_session):
    _seed_analyzed_game_for_drills(db_session)

    res1 = client.post("/api/drills/generate")
    assert res1.status_code == 200
    body1 = res1.json()
    assert body1["created"] == 2
    assert body1["skipped_duplicates"] == 1
    assert body1["total_drills"] == 2

    # Second run creates nothing new
    res2 = client.post("/api/drills/generate")
    assert res2.status_code == 200
    assert res2.json()["created"] == 0
    assert res2.json()["total_drills"] == 2

    drills = list(db_session.scalars(select(Drill).order_by(Drill.id.asc())).all())
    assert len(drills) == 2
    assert {d.category for d in drills} == {"hung_piece", "walked_into_tactic"}
    for d in drills:
        review = db_session.scalar(select(DrillReview).where(DrillReview.drill_id == d.id))
        assert review is not None
        assert review.box == 0
        assert review.attempts == 0


def test_next_drill_prioritizes_due_and_filters_by_category(client: TestClient, db_session):
    _seed_analyzed_game_for_drills(db_session)
    assert client.post("/api/drills/generate").status_code == 200

    # Mark second drill as attempted and due in the past so it sorts ahead of new drills
    drills = list(db_session.scalars(select(Drill).order_by(Drill.id.asc())).all())
    second_review = db_session.scalar(
        select(DrillReview).where(DrillReview.drill_id == drills[1].id)
    )
    assert second_review is not None
    second_review.attempts = 1
    second_review.box = 1
    second_review.due_at = datetime.now(UTC) - timedelta(hours=2)
    db_session.commit()

    # Without filter, due reviewed drill comes first
    next_res = client.get("/api/drills/next")
    assert next_res.status_code == 200
    payload = next_res.json()
    assert payload["drill"]["id"] == drills[1].id
    assert payload["due_count"] == 2
    assert payload["new_count"] == 1
    assert payload["total_count"] == 2

    # Category filter restricts to hung_piece (drills[0], which is new fallback)
    cat_res = client.get("/api/drills/next?category=hung_piece")
    assert cat_res.status_code == 200
    cat_payload = cat_res.json()
    assert cat_payload["drill"]["id"] == drills[0].id
    assert cat_payload["drill"]["category"] == "hung_piece"
    assert cat_payload["drill"]["previous_move_uci"] == "e7e5"


def test_submit_answer_legality_depth12_grading_and_leitner_updates(client: TestClient, db_session):
    _seed_analyzed_game_for_drills(db_session)
    assert client.post("/api/drills/generate").status_code == 200

    hung_drill = db_session.scalar(select(Drill).where(Drill.category == "hung_piece"))
    assert hung_drill is not None

    b3 = chess.Board(hung_drill.fen)
    b3_best = b3.copy()
    b3_best.push(chess.Move.from_uci("d2d4"))
    b3_close = b3.copy()
    b3_close.push(chess.Move.from_uci("g1f3"))
    b3_blunder = b3.copy()
    b3_blunder.push(chess.Move.from_uci("f2f3"))

    evaluator = MappedEvaluator(
        {
            b3_best.fen(): [EvalLine(move_uci="d7d6", cp=220, mate=None, pv=["d7d6"])],
            b3_close.fen(): [
                EvalLine(move_uci="d7d6", cp=200, mate=None, pv=["d7d6"])
            ],  # ~1.7% loss (< 5)
            b3_blunder.fen(): [
                EvalLine(move_uci="d7d6", cp=-250, mate=None, pv=["d7d6"])
            ],  # huge loss (>= 5)
        }
    )
    client.app.dependency_overrides[get_evaluator] = lambda: evaluator
    update_runtime_settings(db_session, get_settings(), drill_time_seconds=10)

    try:
        # 1. Illegal move rejected cleanly
        bad_move = client.post(
            f"/api/drills/{hung_drill.id}/answer",
            json={"move_uci": "e1e8", "time_ms": 2000},
        )
        assert bad_move.status_code == 400

        # 2. Close alternative move (< 5 win% loss) within 10s -> correct & box 0 -> 1
        close_ok = client.post(
            f"/api/drills/{hung_drill.id}/answer",
            json={"move_uci": "g1f3", "time_ms": 4200},
        )
        assert close_ok.status_code == 200
        d1 = close_ok.json()
        assert d1["accepted"] is True
        assert d1["within_time"] is True
        assert d1["verdict"] == "correct"
        assert d1["win_pct_loss"] < 5.0
        assert d1["new_box"] == 1
        assert d1["interval_days"] == 1
        assert d1["best_uci"] == "d2d4"
        assert d1["best_line"] == ["d2d4", "e5d4", "d1d4"]
        assert d1["template_text"] == "Bc4 hung a piece."
        assert d1["coach_explanation"]["explanation"].startswith("Play d4")

        # Confirm depth-12 result cached in positions table
        cached_pos = db_session.get(Position, (b3_close.fen(), 12))
        assert cached_pos is not None

        # 3. Best move played too slowly (15000 ms > 10000 ms) -> slow, stays in box 1
        slow_ok = client.post(
            f"/api/drills/{hung_drill.id}/answer",
            json={"move_uci": "d2d4", "time_ms": 15000},
        )
        assert slow_ok.status_code == 200
        d2 = slow_ok.json()
        assert d2["accepted"] is True
        assert d2["within_time"] is False
        assert d2["verdict"] == "slow"
        assert d2["new_box"] == 1

        # 4. Advance to box 2 cleanly via fast best move, then test wrong move resets to box 1
        fast_promote = client.post(
            f"/api/drills/{hung_drill.id}/answer",
            json={"move_uci": "d2d4", "time_ms": 1800},
        )
        assert fast_promote.status_code == 200
        assert fast_promote.json()["new_box"] == 2
        assert fast_promote.json()["interval_days"] == 3

        wrong_res = client.post(
            f"/api/drills/{hung_drill.id}/answer",
            json={"move_uci": "f2f3", "time_ms": 1200},
        )
        assert wrong_res.status_code == 200
        d4 = wrong_res.json()
        assert d4["accepted"] is False
        assert d4["verdict"] == "wrong"
        assert d4["win_pct_loss"] >= 5.0
        assert d4["new_box"] == 1
        assert d4["interval_days"] == 1

        # 5. Untimed mode (time_limit_ms=0) accepts slow move without penalty
        untimed = client.post(
            f"/api/drills/{hung_drill.id}/answer",
            json={"move_uci": "d2d4", "time_ms": 45000, "time_limit_ms": 0},
        )
        assert untimed.status_code == 200
        assert untimed.json()["accepted"] is True
        assert untimed.json()["within_time"] is True
        assert untimed.json()["verdict"] == "correct"
        assert untimed.json()["new_box"] == 2

        # Verify depth 12 was passed to evaluator
        assert any(depth == 12 for _, depth, _ in evaluator.calls)
    finally:
        client.app.dependency_overrides.pop(get_evaluator, None)


def test_parse_best_line_supports_analysis_multipv_dict_json(db_session):
    """Integration: drill generation parses best_line_json emitted by analysis/service.py."""
    from app.db.models import Move
    from app.drills.service import _parse_best_line

    mv = Move(
        game_id=1,
        ply=1,
        san="e4",
        uci="e2e4",
        fen_before=chess.STARTING_FEN,
        fen_after=chess.STARTING_FEN,
        color="white",
        best_uci="d2d4",
        best_line_json=json.dumps(
            [
                {"move_uci": "d2d4", "cp": 25, "mate": None, "pv": ["d2d4", "d7d5", "c2c4"]},
                {"move_uci": "e2e4", "cp": 20, "mate": None, "pv": ["e2e4", "e7e5"]},
            ]
        ),
    )
    assert _parse_best_line(mv) == ["d2d4", "d7d5", "c2c4"]
