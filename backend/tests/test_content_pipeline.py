"""Tests for Opening content generation, caching/resume, Stockfish validation, and CLI."""

import json
from pathlib import Path

import chess
import httpx
import pytest

from app.cli import main as cli_main
from app.core.config import Settings
from app.db.models import Eco
from app.engine.base import EvalLine, Evaluator
from app.llm.client import LlmGateway
from app.llm.config import ProviderConfig
from app.openings.courses import load_all_courses
from app.openings.pipeline import (
    load_repertoire,
    mark_course_reviewed,
    run_generation_batch,
    validate_course_file_with_engine,
)


class RuleMappedEvaluator(Evaluator):
    """Deterministic Evaluator mapping FENs to specific centipawn/mate lines."""

    def __init__(
        self, map_cp_white: dict[str, tuple[int | None, int | None]], default_cp: int = 15
    ) -> None:
        self._map = map_cp_white
        self._default_cp = default_cp

    def evaluate(self, fen: str, depth: int = 14, multipv: int = 3) -> list[EvalLine]:
        board = chess.Board(fen)
        if board.is_checkmate():
            return [EvalLine(move_uci="", cp=None, mate=0, pv=[])]
        legal = list(board.legal_moves)
        mv_uci = legal[0].uci() if legal else ""
        if fen in self._map:
            cp, mate = self._map[fen]
            return [EvalLine(move_uci=mv_uci, cp=cp, mate=mate, pv=[mv_uci] if mv_uci else [])]
        return [
            EvalLine(move_uci=mv_uci, cp=self._default_cp, mate=None, pv=[mv_uci] if mv_uci else [])
        ]


def test_repertoire_yml_contains_expected_openings_and_traps():
    entries = load_repertoire()
    ids = {e.id for e in entries}
    for expected in (
        "italian-giuoco-piano-basics",
        "london-system",
        "queens-gambit",
        "caro-kann-defense",
        "french-defense",
        "sicilian-defense-open",
        "slav-defense",
        "queens-gambit-declined",
        "fried-liver-attack-both-sides",
        "legals-trap",
        "englund-gambit-traps",
        "elephant-trap",
        "lasker-trap",
        "siberian-trap",
        "blackburne-shilling-gambit",
    ):
        assert expected in ids
        entry = next(e for e in entries if e.id == expected)
        # Ensure prefix moves parse legally
        board = chess.Board()
        for san in entry.prefix:
            board.push_san(san)


def test_generate_course_uses_eco_raw_cache_and_resumes_safely(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    db_session.add(
        Eco(
            code="D02",
            name="London System",
            pgn="1. d4 d5 2. Bf4",
            epd=chess.Board().epd(),
        )
    )
    db_session.commit()

    rep_path = tmp_path / "repertoire.yml"
    rep_path.write_text(
        """
courses:
  - id: london-system
    title: "London System"
    side: white
    eco: ["D02"]
    prefix: ["d4", "d5", "Bf4"]
    notes: "Keep solid pyramid."
  - id: queens-gambit
    title: "Queen's Gambit"
    side: white
    eco: ["D06"]
    prefix: ["d4", "d5", "c4"]
""",
        encoding="utf-8",
    )

    llm_calls = 0

    def _handler(request: httpx.Request) -> httpx.Response:
        nonlocal llm_calls
        llm_calls += 1
        if llm_calls == 2:
            return httpx.Response(429, json={"error": "rate_limited"})
        payload = {
            "summary": "Build a solid pyramid and control e5.",
            "ideas": ["Contest e5."],
            "plans": ["Castle kingside and push c4 later."],
            "structures": [{"name": "London triangle", "description": "c3-d4-e3 pawn chain."}],
            "mistakes_to_avoid": ["Playing Bd3 without watching ...c5-c4."],
            "lines": [
                {
                    "id": "london-main",
                    "name": "Classical London",
                    "kind": "main",
                    "moves": ["d4", "d5", "Bf4", "Nf6", "e3", "e6"],
                    "notes": [{"ply": 3, "text": "Develop bishop before e3."}],
                    "side_to_benefit": "white",
                    "trap": None,
                }
            ],
        }
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(payload)}}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 100},
            },
        )

    provider = ProviderConfig(
        name="mock",
        base_url="https://mock.local/v1",
        api_key_env="MOCK_KEY",
        model="mock-1",
        daily_request_limit=50,
        enabled=True,
    )
    monkeypatch.setenv("MOCK_KEY", "secret-token")
    gw = LlmGateway(
        providers=[provider],
        settings=Settings(database_url="sqlite:///:memory:"),
        transport=httpx.MockTransport(_handler),
    )

    out_dir = tmp_path / "openings"
    raw_dir = tmp_path / "_raw"

    # First run: london-system succeeds and caches _raw; queens-gambit hits 429 cleanly
    res1 = run_generation_batch(
        db_session,
        repertoire_path=rep_path,
        openings_dir=out_dir,
        raw_cache_dir=raw_dir,
        sleep_seconds=0.0,
        gateway=gw,
    )
    assert res1[0]["status"] == "generated"
    assert res1[1]["status"] == "failed"
    assert (raw_dir / "london-system.json").is_file()
    generated_london = json.loads((out_dir / "london-system.json").read_text(encoding="utf-8"))
    assert generated_london["reviewed"] is False
    assert generated_london["validated"] is False

    # Second run: london-system uses _raw cache (no extra LLM call), queens-gambit retries
    calls_before_resume = llm_calls
    res2 = run_generation_batch(
        db_session,
        repertoire_path=rep_path,
        openings_dir=out_dir,
        raw_cache_dir=raw_dir,
        sleep_seconds=0.0,
        gateway=gw,
    )
    assert res2[0]["status"] == "cached"
    assert res2[1]["status"] == "generated"
    assert llm_calls == calls_before_resume + 1


def test_validate_courses_checks_main_bounds_traps_legality_and_hides_failures(
    db_session,
    tmp_path: Path,
):
    # Legal's Trap exact FENs at sucker_ply-1 (after 6. Nxe5) and sucker_ply (after 6...Bxd1)
    b = chess.Board()
    for m in ["e4", "e5", "Nf3", "Nc6", "Bc4", "d6", "Nc3", "Bg4", "h3", "Bh5", "Nxe5"]:
        b.push_san(m)
    before_sucker_fen = b.fen()
    b.push_san("Bxd1")
    after_sucker_fen = b.fen()

    # Main line end FEN
    b_main = chess.Board()
    for m in ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"]:
        b_main.push_san(m)
    main_end_fen = b_main.fen()

    evaluator = RuleMappedEvaluator(
        {
            before_sucker_fen: (20, None),  # Equal before Black takes queen (~48% Black)
            after_sucker_fen: (None, 2),  # Mate in 2 for White -> 0% Black (loss >= 15%)
            main_end_fen: (25, None),  # ~52% White win% -> inside 40-60%
        }
    )

    valid_course = tmp_path / "good-course.json"
    valid_course.write_text(
        json.dumps(
            {
                "id": "good-course",
                "title": "Good Course",
                "side": "white",
                "eco": ["C50"],
                "summary": "Valid course.",
                "ideas": [],
                "plans": [],
                "structures": [],
                "mistakes_to_avoid": [],
                "lines": [
                    {
                        "id": "main-1",
                        "name": "Italian Setup",
                        "kind": "main",
                        "moves": ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"],
                        "notes": [{"ply": 5, "text": "Develop bishop."}],
                        "side_to_benefit": "white",
                    },
                    {
                        "id": "trap-1",
                        "name": "Legal's Trap",
                        "kind": "trap",
                        "moves": [
                            "e4",
                            "e5",
                            "Nf3",
                            "Nc6",
                            "Bc4",
                            "d6",
                            "Nc3",
                            "Bg4",
                            "h3",
                            "Bh5",
                            "Nxe5",
                            "Bxd1",
                            "Bxf7+",
                            "Ke7",
                            "Nd5#",
                        ],
                        "notes": [{"ply": 11, "text": "Bait move."}],
                        "side_to_benefit": "white",
                        "trap": {
                            "bait_ply": 11,
                            "sucker_ply": 12,
                            "refutation_moves": ["Bxf7+", "Ke7", "Nd5#"],
                        },
                    },
                ],
                "reviewed": False,
                "validated": False,
            }
        ),
        encoding="utf-8",
    )

    report_ok = validate_course_file_with_engine(db_session, valid_course, evaluator, depth=12)
    assert report_ok.valid is True
    assert report_ok.errors == []
    saved_good = json.loads(valid_course.read_text(encoding="utf-8"))
    assert saved_good["lines"][1]["trap"]["strength"] == "forced"

    # Practical trap: victim loses >= 8 and < 15 win%, refutation holds -> valid with strength='practical'
    b_prac = chess.Board()
    for m in ["e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6", "Ng5", "d5", "exd5"]:
        b_prac.push_san(m)
    prac_before = b_prac.fen()
    b_prac.push_san("Nxd5")
    prac_after = b_prac.fen()
    for m in ["Nxf7", "Kxf7", "Qf3+", "Ke6", "Nc3"]:
        b_prac.push_san(m)
    prac_ref_end = b_prac.fen()

    prac_eval = RuleMappedEvaluator(
        {
            prac_before: (20, None),  # ~47% Black win%
            prac_after: (110, None),  # ~36% Black win% -> 11% loss (in 8..15 practical band)
            prac_ref_end: (180, None),  # ~66% White win% (>= 60%)
        }
    )
    prac_course = tmp_path / "prac-course.json"
    prac_course.write_text(
        json.dumps(
            {
                "id": "prac-course",
                "title": "Practical Trap Demo",
                "side": "black",
                "eco": ["C57"],
                "summary": "Practical trap band test.",
                "lines": [
                    {
                        "id": "fl-trap",
                        "name": "Fried Liver",
                        "kind": "trap",
                        "moves": [
                            "e4",
                            "e5",
                            "Nf3",
                            "Nc6",
                            "Bc4",
                            "Nf6",
                            "Ng5",
                            "d5",
                            "exd5",
                            "Nxd5",
                            "Nxf7",
                            "Kxf7",
                            "Qf3+",
                            "Ke6",
                            "Nc3",
                        ],
                        "notes": [],
                        "side_to_benefit": "white",
                        "trap": {
                            "bait_ply": 9,
                            "sucker_ply": 10,
                            "refutation_moves": ["Nxf7", "Kxf7", "Qf3+", "Ke6", "Nc3"],
                        },
                    }
                ],
                "reviewed": False,
                "validated": False,
            }
        ),
        encoding="utf-8",
    )
    prac_report = validate_course_file_with_engine(db_session, prac_course, prac_eval, depth=12)
    assert prac_report.valid is True
    assert (
        json.loads(prac_course.read_text(encoding="utf-8"))["lines"][0]["trap"]["strength"]
        == "practical"
    )

    # Course with out-of-range main eval (White +500 -> ~86% outside 40-60%) on a distinct FEN
    b_skew = chess.Board()
    for m in ["d4", "d5", "c4", "e6"]:
        b_skew.push_san(m)
    bad_course = tmp_path / "bad-course.json"
    bad_eval = RuleMappedEvaluator({b_skew.fen(): (500, None)})
    bad_course.write_text(
        json.dumps(
            {
                "id": "bad-course",
                "title": "Out-of-bounds Main",
                "side": "white",
                "eco": ["D30"],
                "summary": "Should fail main eval bound.",
                "ideas": [],
                "plans": [],
                "structures": [],
                "mistakes_to_avoid": [],
                "lines": [
                    {
                        "id": "main-skewed",
                        "name": "Skewed main",
                        "kind": "main",
                        "moves": ["d4", "d5", "c4", "e6"],
                        "notes": [],
                        "side_to_benefit": "white",
                    }
                ],
                "reviewed": False,
                "validated": True,
            }
        ),
        encoding="utf-8",
    )
    report_fail = validate_course_file_with_engine(db_session, bad_course, bad_eval, depth=12)
    assert report_fail.valid is False
    assert any("outside 40-60%" in err for err in report_fail.errors)
    saved_bad = json.loads(bad_course.read_text(encoding="utf-8"))
    assert saved_bad["validated"] is False
    assert saved_bad["validation_report"]["valid"] is False
    # Never silently deleted the failing line:
    assert len(saved_bad["lines"]) == 1

    # Academy default loader hides bad_course and keeps validated courses
    loaded = load_all_courses(courses_dir=tmp_path, include_drafts=False)
    assert sorted(c.id for c in loaded) == ["good-course", "prac-course"]


def test_review_course_helper_and_cli_missing_error(tmp_path: Path):
    course_file = tmp_path / "demo.json"
    course_file.write_text(
        json.dumps(
            {
                "id": "demo",
                "title": "Demo",
                "side": "white",
                "eco": ["C50"],
                "summary": "Demo",
                "lines": [
                    {"id": "l1", "name": "L1", "kind": "main", "moves": ["e4", "e5"], "notes": []}
                ],
                "reviewed": False,
                "validated": True,
            }
        ),
        encoding="utf-8",
    )

    mark_course_reviewed("demo", openings_dir=tmp_path)
    updated = json.loads(course_file.read_text(encoding="utf-8"))
    assert updated["reviewed"] is True

    assert cli_main(["review-course", "nonexistent-course-xyz"]) == 1
