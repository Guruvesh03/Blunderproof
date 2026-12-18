"""Tests for openings repertoire stats, course schema/legality loader, and Academy progress."""

from datetime import datetime, timezone
import json
from pathlib import Path

import chess
from fastapi.testclient import TestClient
import pytest

from app.core.config import PROJECT_ROOT
from app.db.models import Game, Move
from app.openings.courses import CourseLoadError, load_all_courses, load_course_file
from app.openings.schema import export_course_json_schema, validate_course_legality


def test_sample_courses_load_and_every_move_is_legal_with_python_chess():
    """Both authored sample courses in data/openings/*.json pass python-chess legality checks."""
    courses = load_all_courses(include_drafts=False)
    ids = {c.id for c in courses}
    assert "italian-giuoco-piano-basics" in ids
    assert "fried-liver-attack-both-sides" in ids

    schema = export_course_json_schema()
    assert "lines" in schema["properties"]

    for course in courses:
        assert course.reviewed is False
        assert course.validated is True
        assert validate_course_legality(course) == []

        for line in course.lines:
            board = chess.Board()
            for san in line.moves:
                board.push_san(san)
            if line.trap is not None:
                check_board = chess.Board()
                for san in line.moves[: line.trap.sucker_ply]:
                    check_board.push_san(san)
                for ref_san in line.trap.refutation_moves:
                    check_board.push_san(ref_san)


def test_course_loader_rejects_illegal_moves(tmp_path: Path):
    """Loader raises CourseLoadError when a course JSON contains an illegal SAN move."""
    bad_file = tmp_path / "illegal-course.json"
    bad_file.write_text(
        json.dumps(
            {
                "id": "bad-course",
                "title": "Broken Line",
                "side": "white",
                "eco": ["C50"],
                "summary": "Broken test course.",
                "ideas": [],
                "plans": [],
                "structures": [],
                "mistakes_to_avoid": [],
                "lines": [
                    {
                        "id": "bad-line",
                        "name": "Illegal jump",
                        "kind": "main",
                        "moves": ["e4", "e5", "Qh8"],
                        "notes": [],
                    }
                ],
                "reviewed": False,
                "validated": True,
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(CourseLoadError, match="illegal move"):
        load_course_file(bad_file)


def test_courses_endpoint_hides_unvalidated_unless_drafts_requested(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """Unvalidated courses are hidden unless ?drafts=1 is passed."""
    draft_path = tmp_path / "draft-opening.json"
    draft_path.write_text(
        json.dumps(
            {
                "id": "draft-sicilian",
                "title": "Sicilian Draft",
                "side": "black",
                "eco": ["B20"],
                "summary": "Work in progress draft.",
                "ideas": ["Contest d4."],
                "plans": [],
                "structures": [],
                "mistakes_to_avoid": [],
                "lines": [
                    {
                        "id": "draft-sicilian-main",
                        "name": "1. e4 c5",
                        "kind": "main",
                        "moves": ["e4", "c5"],
                        "notes": [{"ply": 2, "text": "Fight asymmetrically for d4."}],
                    }
                ],
                "reviewed": False,
                "validated": False,
            }
        ),
        encoding="utf-8",
    )

    published_src = PROJECT_ROOT / "data" / "openings" / "italian-giuoco-piano-basics.json"
    (tmp_path / published_src.name).write_text(
        published_src.read_text(encoding="utf-8"), encoding="utf-8"
    )

    monkeypatch.setattr("app.openings.courses._default_courses_dir", lambda: tmp_path)

    default_res = client.get("/api/openings/courses")
    assert default_res.status_code == 200
    assert [c["id"] for c in default_res.json()] == ["italian-giuoco-piano-basics"]
    assert default_res.json()[0]["reviewed"] is False

    drafts_res = client.get("/api/openings/courses?drafts=1")
    assert drafts_res.status_code == 200
    assert {c["id"] for c in drafts_res.json()} == {
        "italian-giuoco-piano-basics",
        "draft-sicilian",
    }

    detail_res = client.get("/api/openings/courses/italian-giuoco-piano-basics")
    assert detail_res.status_code == 200
    assert len(detail_res.json()["lines"]) == 4

    missing = client.get("/api/openings/courses/does-not-exist")
    assert missing.status_code == 404


def test_openings_progress_leitner_updates(client: TestClient):
    """POST /api/openings/progress advances or resets Leitner boxes cleanly."""
    assert client.get("/api/openings/progress").json() == []

    first = client.post(
        "/api/openings/progress",
        json={"line_id": "italian-main-giuoco-piano", "correct": True},
    )
    assert first.status_code == 200
    assert first.json()["box"] == 1
    assert first.json()["interval_days"] == 1
    assert first.json()["attempts"] == 1
    assert first.json()["successes"] == 1

    second = client.post(
        "/api/openings/progress",
        json={"line_id": "italian-main-giuoco-piano", "correct": True},
    )
    assert second.status_code == 200
    assert second.json()["box"] == 2
    assert second.json()["interval_days"] == 3

    miss = client.post(
        "/api/openings/progress",
        json={"line_id": "italian-main-giuoco-piano", "correct": False},
    )
    assert miss.status_code == 200
    assert miss.json()["box"] == 1
    assert miss.json()["interval_days"] == 1
    assert miss.json()["attempts"] == 3
    assert miss.json()["successes"] == 2

    listing = client.get("/api/openings/progress")
    assert listing.status_code == 200
    assert len(listing.json()) == 1
    assert listing.json()[0]["box"] == 1


def _add_opening_test_game(
    db_session,
    *,
    external_id: str,
    my_color: str,
    result: str,
    opening_name: str,
    eco: str,
    analyzed: bool,
    accuracy_me: float | None,
    ply20_eval_cp: int | None,
    opp_ply2_or_4_san: str,
    leave_book_ply: int | None = None,
    leave_book_san: str | None = None,
) -> None:
    game = Game(
        source="pgn",
        external_id=external_id,
        played_at=datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc),
        time_class="blitz",
        time_control="180+0",
        base_seconds=180,
        increment=0,
        rated=True,
        my_color=my_color,
        my_username="hero",
        opponent_username="opp",
        result=result,
        eco=eco,
        opening_name=opening_name,
        pgn="1. e4 e5",
        num_plies=20 if analyzed else 6,
        analysis_status="done" if analyzed else "not_analyzed",
        accuracy_me=accuracy_me,
    )
    db_session.add(game)
    db_session.flush()

    moves = [
        Move(
            game_id=game.id,
            ply=1,
            san="e4",
            uci="e2e4",
            fen_before=chess.STARTING_FEN,
            fen_after=chess.STARTING_FEN,
            color="white",
            is_book=True,
        ),
        Move(
            game_id=game.id,
            ply=2,
            san=opp_ply2_or_4_san if my_color == "white" else "e5",
            uci="e7e5",
            fen_before=chess.STARTING_FEN,
            fen_after=chess.STARTING_FEN,
            color="black",
            is_book=True,
        ),
        Move(
            game_id=game.id,
            ply=3,
            san="Nf3" if my_color == "white" else opp_ply2_or_4_san,
            uci="g1f3",
            fen_before=chess.STARTING_FEN,
            fen_after=chess.STARTING_FEN,
            color="white",
            is_book=True,
        ),
    ]

    if leave_book_ply is not None and leave_book_san is not None:
        moves.append(
            Move(
                game_id=game.id,
                ply=leave_book_ply,
                san=leave_book_san,
                uci="a2a3",
                fen_before=chess.STARTING_FEN,
                fen_after=chess.STARTING_FEN,
                color=my_color,
                is_book=False,
            )
        )

    if analyzed and ply20_eval_cp is not None:
        moves.append(
            Move(
                game_id=game.id,
                ply=20,
                san="O-O",
                uci="e1g1",
                fen_before=chess.STARTING_FEN,
                fen_after=chess.STARTING_FEN,
                color="black",
                is_book=False,
                eval_after_cp=ply20_eval_cp,
            )
        )

    db_session.add_all(moves)
    db_session.commit()


def test_openings_report_aggregates_all_stored_games_by_side_and_family(
    client: TestClient, db_session
):
    """GET /api/stats/openings summarizes W/D/L, eval@ply20, book exit, replies, and course links."""
    # Two Italian Game games as White (1 analyzed win, 1 unanalyzed loss)
    _add_opening_test_game(
        db_session,
        external_id="op-w-1",
        my_color="white",
        result="win",
        opening_name="Italian Game: Giuoco Piano",
        eco="C50",
        analyzed=True,
        accuracy_me=88.0,
        ply20_eval_cp=110,
        opp_ply2_or_4_san="e5",
        leave_book_ply=7,
        leave_book_san="c3",
    )
    _add_opening_test_game(
        db_session,
        external_id="op-w-2",
        my_color="white",
        result="loss",
        opening_name="Italian Game: Two Knights",
        eco="C55",
        analyzed=False,
        accuracy_me=None,
        ply20_eval_cp=None,
        opp_ply2_or_4_san="e5",
        leave_book_ply=7,
        leave_book_san="c3",
    )

    # Two Sicilian Defense games as Black (both losses) -> worst performer
    _add_opening_test_game(
        db_session,
        external_id="op-b-1",
        my_color="black",
        result="loss",
        opening_name="Sicilian Defense: Najdorf",
        eco="B90",
        analyzed=True,
        accuracy_me=68.0,
        ply20_eval_cp=150,  # +150 white -> -150 from black perspective
        opp_ply2_or_4_san="Nf3",
        leave_book_ply=6,
        leave_book_san="a6",
    )
    _add_opening_test_game(
        db_session,
        external_id="op-b-2",
        my_color="black",
        result="loss",
        opening_name="Sicilian Defense: Classical",
        eco="B56",
        analyzed=False,
        accuracy_me=None,
        ply20_eval_cp=None,
        opp_ply2_or_4_san="Nc3",
    )

    res = client.get("/api/stats/openings")
    assert res.status_code == 200
    body = res.json()

    assert body["total_games"] == 4
    assert len(body["white"]) == 1
    assert len(body["black"]) == 1

    italian = body["white"][0]
    assert italian["family"] == "Italian Game"
    assert italian["games"] == 2
    assert italian["score_pct"] == 50.0
    assert italian["analyzed_games"] == 1
    assert italian["avg_accuracy"] == 88.0
    assert italian["avg_eval_ply20_cp"] == 110.0
    assert italian["common_leave_book"]["ply"] == 7
    assert italian["common_leave_book"]["move_san"] == "c3"
    assert italian["opponent_replies"][0]["san"] == "e5"
    assert italian["matching_course_id"] == "italian-giuoco-piano-basics"

    sicilian = body["black"][0]
    assert sicilian["family"] == "Sicilian Defense"
    assert sicilian["score_pct"] == 0.0
    assert sicilian["avg_eval_ply20_cp"] == -150.0
    assert sicilian["matching_course_id"] is None

    assert body["best_opening"]["family"] == "Italian Game"
    assert body["worst_opening"]["family"] == "Sicilian Defense"
    assert len(body["summary_lines"]) >= 2
