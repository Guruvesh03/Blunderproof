"""Tests for FEN position cache, ECO loader/book detection, analysis worker, and endpoints."""

from pathlib import Path

import chess
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.analysis.queue import AnalysisWorker
from app.analysis.service import analyze_game
from app.api.deps import get_evaluator
from app.db.models import AnalysisJob, Game, Move
from app.db.session import create_db_engine
from app.engine.base import EvalLine, Evaluator
from app.engine.cache import evaluate_with_cache
from app.fetcher.ingest import ingest_pgn
from app.openings.eco import (
    detect_opening_and_book,
    ensure_eco_loaded,
    load_eco_directory,
    rebook_games,
)
from tests.conftest import FIXTURES_DIR


class FakeEvaluator(Evaluator):
    """Deterministic in-memory Evaluator counting evaluate() calls."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, int, int]] = []

    def evaluate(self, fen: str, depth: int = 14, multipv: int = 3) -> list[EvalLine]:
        self.calls.append((fen, depth, multipv))
        board = chess.Board(fen)
        if board.is_checkmate():
            return [EvalLine(move_uci="", cp=None, mate=0, pv=[])]
        if board.is_game_over(claim_draw=False):
            return [EvalLine(move_uci="", cp=0, mate=None, pv=[])]

        legal = list(board.legal_moves)
        lines: list[EvalLine] = []
        # Deterministic score based on move count; legal[0] is "best".
        for idx, mv in enumerate(legal[:multipv]):
            cp = 40 - idx * 35 if board.turn == chess.WHITE else -40 + idx * 35
            lines.append(EvalLine(move_uci=mv.uci(), cp=cp, mate=None, pv=[mv.uci()]))
        return lines


def test_position_cache_hits_on_repeat_fen_and_depth(db_session: Session) -> None:
    """positions(fen, depth) caches multi-PV lines and avoids repeat engine calls."""
    fake = FakeEvaluator()
    fen = chess.STARTING_FEN

    lines1 = evaluate_with_cache(db_session, fake, fen, depth=14, multipv=3)
    lines2 = evaluate_with_cache(db_session, fake, fen, depth=14, multipv=3)
    lines_d10 = evaluate_with_cache(db_session, fake, fen, depth=10, multipv=3)

    assert len(lines1) == 3
    assert [(ln.move_uci, ln.cp) for ln in lines1] == [(ln.move_uci, ln.cp) for ln in lines2]
    assert len(lines_d10) == 3
    assert len(fake.calls) == 2


def test_eco_loader_longest_match_and_book_detection(
    db_session: Session,
    tmp_path: Path,
) -> None:
    """load-eco fills eco table; Opera Game detects longest matching line and book cutoff."""
    eco_dir = tmp_path / "eco"
    eco_dir.mkdir()
    (eco_dir / "c.tsv").write_text(
        "eco\tname\tpgn\n"
        "C40\tKing's Knight Opening\t1. e4 e5 2. Nf3\n"
        "C41\tPhilidor Defense\t1. e4 e5 2. Nf3 d6\n"
        "C41\tPhilidor Defense: Exchange Variation\t1. e4 e5 2. Nf3 d6 3. d4\n",
        encoding="utf-8",
    )

    loaded = load_eco_directory(db_session, eco_dir=eco_dir)
    assert loaded == 3

    opera_pgn = (FIXTURES_DIR / "opera_game.pgn").read_text(encoding="utf-8")
    res = ingest_pgn(db_session, opera_pgn, my_username="Paul Morphy")
    game_id = res.game_ids[0]
    moves = list(
        db_session.scalars(select(Move).where(Move.game_id == game_id).order_by(Move.ply)).all()
    )

    eco, name, book_flags = detect_opening_and_book(db_session, moves)
    assert eco == "C41"
    assert name == "Philidor Defense: Exchange Variation"
    # Plies 1..2 not in sample TSV? Wait: 1. e4 e5 2. Nf3 (ply 3) IS in sample TSV,
    # so plies 1-2 would break book unless 1. e4 and 1... e5 are also in TSV.
    # Let's verify contiguous book behavior explicitly:
    assert book_flags[0] is False  # ply 1 (1. e4) wasn't in our 3-line mini TSV

    # Now add ply 1 & 2 into TSV and verify plies 1..5 are book and ply 6+ are non-book
    (eco_dir / "b.tsv").write_text(
        "eco\tname\tpgn\n"
        "B00\tKing's Pawn Game\t1. e4\n"
        "C20\tKing's Pawn Game\t1. e4 e5\n"
        "C40\tKing's Knight Opening\t1. e4 e5 2. Nf3\n",
        encoding="utf-8",
    )
    load_eco_directory(db_session, eco_dir=eco_dir)
    eco2, name2, book_flags2 = detect_opening_and_book(db_session, moves)
    assert eco2 == "C41"
    assert name2 == "Philidor Defense: Exchange Variation"
    assert book_flags2[:5] == [True, True, True, True, True]
    assert all(flag is False for flag in book_flags2[5:])

    # ensure_eco_loaded skips when already populated, and rebook_games updates moves without engine
    assert ensure_eco_loaded(db_session, eco_dir=eco_dir) == 0
    rebook_summary = rebook_games(db_session)
    assert rebook_summary["games_updated"] == 1
    assert rebook_summary["book_moves"] == 5

    db_session.expire_all()
    updated_moves = list(
        db_session.scalars(select(Move).where(Move.game_id == game_id).order_by(Move.ply)).all()
    )
    assert [m.is_book for m in updated_moves[:6]] == [True, True, True, True, True, False]
    assert updated_moves[0].classification is None

    # For already-evaluated moves, rebook_games updates classification to "book" without the engine
    updated_moves[0].eval_before_cp = 15
    updated_moves[0].eval_after_cp = 20
    updated_moves[0].classification = "good"
    updated_moves[0].accuracy = 95.0
    db_session.commit()

    rebook_games(db_session, game_id=game_id)
    db_session.expire_all()
    refreshed_ply1 = db_session.scalar(select(Move).where(Move.game_id == game_id, Move.ply == 1))
    assert refreshed_ply1 is not None
    assert refreshed_ply1.classification == "book"
    assert refreshed_ply1.accuracy is None


def test_worker_recovery_and_analysis_endpoints(
    client: TestClient,
    db_url: str,
) -> None:
    """Queue endpoints, worker processing, /api/eval, and startup job recovery work."""
    fake = FakeEvaluator()
    client.app.dependency_overrides[get_evaluator] = lambda: fake

    opera_pgn = (FIXTURES_DIR / "opera_game.pgn").read_text(encoding="utf-8")
    imp = client.post(
        "/api/games/import-pgn", json={"pgn": opera_pgn, "my_username": "Paul Morphy"}
    )
    assert imp.status_code == 200
    game_id = imp.json()["game_ids"][0]

    # /api/eval (what-if)
    bad_eval = client.post("/api/eval", json={"fen": "not-a-fen"})
    assert bad_eval.status_code == 400

    good_eval = client.post(
        "/api/eval", json={"fen": chess.STARTING_FEN, "depth": 12, "multipv": 2}
    )
    assert good_eval.status_code == 200
    assert good_eval.json()["depth"] == 12
    assert len(good_eval.json()["lines"]) == 2

    # Queue game analysis via POST /api/games/{id}/analyze
    queued = client.post(f"/api/games/{game_id}/analyze", json={"quick": True})
    assert queued.status_code == 200
    job_data = queued.json()
    assert job_data["game_id"] == game_id
    assert job_data["depth"] == 10
    assert job_data["status"] == "queued"

    # Simulate worker run with FakeEvaluator
    engine = create_db_engine(db_url)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    try:
        worker = AnalysisWorker(session_factory=factory, evaluator_factory=lambda: fake)
        assert worker.process_next_job() is True
        assert worker.process_next_job() is False

        jobs = client.get("/api/jobs")
        assert jobs.status_code == 200
        assert jobs.json()[0]["status"] == "done"
        assert jobs.json()[0]["progress"] == 1.0

        detail = client.get(f"/api/games/{game_id}").json()
        assert detail["analysis_status"] == "done"
        assert detail["accuracy_me"] is not None
        assert detail["moves"][0]["classification"] is not None
        assert detail["moves"][-1]["mate_after"] == 0

        # POST /api/analyze/recent skips games already marked 'done'
        recent = client.post("/api/analyze/recent", json={"n": 5})
        assert recent.status_code == 200
        assert recent.json()["queued_count"] == 0

        # Test interrupted job recovery (running -> queued)
        with factory() as sess:
            stuck = AnalysisJob(game_id=game_id, depth=14, status="running", progress=0.4)
            g = sess.get(Game, game_id)
            assert g is not None
            g.analysis_status = "running"
            sess.add(stuck)
            sess.commit()
            stuck_id = stuck.id

        recovered = worker.recover_interrupted_jobs()
        assert recovered == 1
        with factory() as sess:
            reloaded = sess.get(AnalysisJob, stuck_id)
            assert reloaded is not None
            assert reloaded.status == "queued"
            assert reloaded.progress == 0.0
    finally:
        engine.dispose()


def test_analyze_game_direct_populates_all_fields(db_session: Session) -> None:
    """Direct analyze_game populates Stage 2 columns and handles checkmate cleanly."""
    opera_pgn = (FIXTURES_DIR / "opera_game.pgn").read_text(encoding="utf-8")
    res = ingest_pgn(db_session, opera_pgn, my_username="Paul Morphy")
    game_id = res.game_ids[0]

    fake = FakeEvaluator()
    game = analyze_game(db_session, game_id, fake, depth=10, multipv=3)
    assert game.analysis_status == "done"
    assert game.accuracy_me is not None
    assert game.accuracy_opp is not None
    assert len(game.moves) == 33
    assert game.moves[-1].mate_after == 0
    assert game.moves[-1].win_pct_after == 100.0
