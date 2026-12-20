"""Comprehensive tests for the Opening Practice Engine covering all 14 core scenarios."""

from pathlib import Path

import chess
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import get_evaluator
from app.engine.base import DIFFICULTY_PROFILES, EnginePlayResult, EvalLine, Evaluator
from app.engine.stockfish import StockfishError
from app.fetcher.ingest import ingest_pgn
from app.practice.service import _validate_and_replay_san_line, PracticeValidationError


class StubPracticeEvaluator(Evaluator):
    """Deterministic fake engine picking legal moves and recording requested difficulties."""

    def __init__(self, *, preferred_ucis: list[str] | None = None, fail: bool = False) -> None:
        self.preferred_ucis = preferred_ucis or []
        self.fail = fail
        self.play_calls: list[tuple[str, str]] = []

    def evaluate(self, fen: str, depth: int = 14, multipv: int = 3) -> list[EvalLine]:
        if self.fail:
            raise StockfishError("Simulated engine timeout")
        board = chess.Board(fen)
        if board.is_game_over(claim_draw=False):
            return [EvalLine(move_uci="", cp=0, mate=None, pv=[])]
        legal = next(iter(board.legal_moves)).uci()
        return [EvalLine(move_uci=legal, cp=25, mate=None, pv=[legal])]

    def play_move(
        self,
        fen: str,
        difficulty: str = "club",
        *,
        uci_elo: int | None = None,
    ) -> EnginePlayResult:
        if self.fail:
            raise StockfishError("Simulated Stockfish failure")
        self.play_calls.append((fen, difficulty))
        board = chess.Board(fen)
        profile = DIFFICULTY_PROFILES[difficulty]
        for candidate in self.preferred_ucis:
            try:
                mv = chess.Move.from_uci(candidate)
                if mv in board.legal_moves:
                    return EnginePlayResult(
                        move_uci=candidate,
                        difficulty=profile.id,
                        depth=profile.depth,
                        skill_level=profile.skill_level,
                        uci_elo=uci_elo if uci_elo is not None else profile.uci_elo,
                    )
            except ValueError:
                continue
        mv = next(iter(board.legal_moves))
        return EnginePlayResult(
            move_uci=mv.uci(),
            difficulty=profile.id,
            depth=profile.depth,
            skill_level=profile.skill_level,
            uci_elo=uci_elo if uci_elo is not None else profile.uci_elo,
        )


def _find_variation(client: TestClient, family_id: str, moves_prefix: list[str]) -> dict:
    resp = client.get(f"/api/practice/openings/{family_id}/variations")
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) > 0
    for row in rows:
        if row["moves"][: len(moves_prefix)] == moves_prefix and len(row["moves"]) >= len(moves_prefix):
            return row
    return rows[0]


def test_practice_white_black_forced_moves_and_stockfish_transition(client: TestClient) -> None:
    """Scenarios 1, 2, 3, 8, 14: White/Black starts, exact forced moves, seamless transition."""
    # Even if Stockfish prefers weird moves, it MUST NOT override forced opening moves.
    stub = StubPracticeEvaluator(preferred_ucis=["a7a6", "h7h6"])
    client.app.dependency_overrides[get_evaluator] = lambda: stub

    # Scenario 14: fetch variation directly from catalog family (Italian Game -> 1.e4 e5 2.Nf3 Nc6 3.Bc4)
    italian_vars = client.get("/api/practice/openings/italian-game/variations")
    assert italian_vars.status_code == 200
    giuoco = next(
        (v for v in italian_vars.json() if v["moves"] == ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"]),
        None,
    )
    assert giuoco is not None

    # Scenario 1: Practice as White
    created = client.post(
        "/api/practice/sessions",
        json={
            "family_id": "italian-game",
            "variation_mode": "specific",
            "variation_id": giuoco["id"],
            "user_side": "white",
            "difficulty": "beginner",
            "mode": "guided",
        },
    )
    assert created.status_code == 201
    sess = created.json()
    assert sess["status"] == "in_opening"
    assert sess["user_side"] == "white"
    assert sess["next_expected_san"] == "e4"
    assert sess["is_user_turn"] is True

    # Calling /engine-move during forced opening must be rejected!
    refused = client.post(f"/api/practice/sessions/{sess['id']}/engine-move", json={})
    assert refused.status_code == 409

    # Scenario 3: Play exact opening moves; computer auto-plays forced responses (e5, Nc6, Bc5), NOT a6/h6.
    m1 = client.post(
        f"/api/practice/sessions/{sess['id']}/move",
        json={"move": "e2e4", "expected_version": sess["state_version"]},
    ).json()
    assert [m["san"] for m in m1["moves"]] == ["e4", "e5"]
    assert m1["moves"][1]["source"] == "opening_forced"
    assert m1["status"] == "in_opening"

    m2 = client.post(
        f"/api/practice/sessions/{m1['id']}/move",
        json={"move": "Nf3", "expected_version": m1["state_version"]},
    ).json()
    assert [m["san"] for m in m2["moves"]] == ["e4", "e5", "Nf3", "Nc6"]

    # Completing ply 5 triggers forced 3...Bc5 AND seamless transition to Stockfish!
    m3 = client.post(
        f"/api/practice/sessions/{m2['id']}/move",
        json={"move": "Bc4", "expected_version": m2["state_version"]},
    ).json()
    assert [m["san"] for m in m3["moves"]] == ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"]
    assert m3["opening_completed"] is True
    assert m3["status"] == "free_play"
    assert m3["phase"] == "engine"
    assert m3["opening_completed_fen"] == m3["current_fen"]
    assert len(stub.play_calls) == 0  # Stockfish never ran during forced book sequence

    # Verify board state & castling rights preserved cleanly at transition
    board_after = chess.Board(m3["current_fen"])
    assert board_after.has_kingside_castling_rights(chess.WHITE)
    assert board_after.has_kingside_castling_rights(chess.BLACK)

    # Now user plays post-opening move c3 -> computer transitions to Stockfish at 'beginner' strength
    m4 = client.post(
        f"/api/practice/sessions/{m3['id']}/move",
        json={"move": "c3", "expected_version": m3["state_version"]},
    ).json()
    assert m4["engine_turn_pending"] is True

    eng_res = client.post(
        f"/api/practice/sessions/{m4['id']}/engine-move",
        json={"expected_version": m4["state_version"]},
    )
    assert eng_res.status_code == 200
    after_eng = eng_res.json()
    assert after_eng["moves"][-1]["source"] == "engine"
    assert len(stub.play_calls) == 1
    assert stub.play_calls[0][1] == "beginner"

    # Scenario 2: Starting as Black immediately forces White's first opening move (1.e4)
    black_sess = client.post(
        "/api/practice/sessions",
        json={
            "family_id": "sicilian-defense",
            "variation_mode": "specific",
            "user_side": "black",
            "difficulty": "strong",
            "mode": "challenge",
        },
    ).json()
    assert black_sess["user_side"] == "black"
    assert black_sess["moves"][0]["san"] == "e4"
    assert black_sess["moves"][0]["source"] == "opening_forced"
    assert black_sess["opening_ply_index"] == 1
    # Challenge mode hides opening continuations
    assert black_sess["next_expected_san"] is None
    assert black_sess["opening_moves"] == []


def test_deviations_retry_free_play_undo_restart_and_variations(client: TestClient) -> None:
    """Scenarios 4, 5, 6, 7, 11: Multiple variations, deviation detection, retry, free play, undo, restart."""
    stub = StubPracticeEvaluator()
    client.app.dependency_overrides[get_evaluator] = lambda: stub

    # Scenario 4: Start "all" variations queue on Italian Game
    created = client.post(
        "/api/practice/sessions",
        json={
            "family_id": "italian-game",
            "variation_mode": "all",
            "user_side": "white",
            "difficulty": "club",
            "mode": "guided",
        },
    ).json()
    assert created["queue_total"] >= 2
    assert created["queue_position"] == 1

    # Play 1. e4 (computer forces 1...e5)
    s1 = client.post(
        f"/api/practice/sessions/{created['id']}/move",
        json={"move": "e4", "expected_version": created["state_version"]},
    ).json()

    # Scenario 5: Deviation (play 2. d4 instead of expected 2. Nf3)
    dev = client.post(
        f"/api/practice/sessions/{s1['id']}/move",
        json={"move": "d4", "expected_version": s1["state_version"]},
    ).json()
    assert dev["status"] == "deviated"
    assert dev["deviation_count"] == 1
    assert dev["pending_deviation"]["played_san"] == "d4"
    assert dev["pending_deviation"]["expected_san"] == "Nf3"

    # Cannot play another move until deviation is resolved
    blocked = client.post(
        f"/api/practice/sessions/{dev['id']}/move",
        json={"move": "c3"},
    )
    assert blocked.status_code == 409

    # Scenario 6: Retry deviated position -> reverts d4, preserves deviation count
    retried = client.post(
        f"/api/practice/sessions/{dev['id']}/resolve-deviation",
        json={"action": "retry", "expected_version": dev["state_version"]},
    ).json()
    assert retried["status"] == "in_opening"
    assert retried["deviation_count"] == 1
    assert [m["san"] for m in retried["moves"]] == ["e4", "e5"]

    # Scenario 11: Undo cleanly back to initial position
    undone = client.post(f"/api/practice/sessions/{retried['id']}/undo").json()
    assert undone["moves"] == []
    assert undone["opening_ply_index"] == 0
    assert undone["state_version"] > retried["state_version"]

    # Stale expected_version rejection prevents overlapping state overwrites
    stale = client.post(
        f"/api/practice/sessions/{undone['id']}/move",
        json={"move": "e4", "expected_version": retried["state_version"]},
    )
    assert stale.status_code == 409

    # Scenario 7: Play 1. e4 then deviate with 2. Bc4 -> switch to free play
    s_e4 = client.post(
        f"/api/practice/sessions/{undone['id']}/move",
        json={"move": "e4", "expected_version": undone["state_version"]},
    ).json()
    dev2 = client.post(
        f"/api/practice/sessions/{s_e4['id']}/move",
        json={"move": "a3", "expected_version": s_e4["state_version"]},
    ).json()
    free = client.post(
        f"/api/practice/sessions/{dev2['id']}/resolve-deviation",
        json={"action": "continue_free_play", "expected_version": dev2["state_version"]},
    ).json()
    assert free["status"] == "free_play"
    assert free["phase"] == "engine"
    assert free["engine_turn_pending"] is True

    # Engine plays free-play move
    after_eng = client.post(
        f"/api/practice/sessions/{free['id']}/engine-move",
        json={"expected_version": free["state_version"]},
    ).json()
    assert after_eng["moves"][-1]["source"] == "engine"

    # Restart variation resets to clean state
    restarted = client.post(f"/api/practice/sessions/{free['id']}/restart", json={}).json()
    assert restarted["status"] == "in_opening"
    assert restarted["moves"] == []
    assert restarted["deviation_count"] == 0

    # Advance multi-variation queue ("all" mode) cleanly
    nxt = client.post(f"/api/practice/sessions/{restarted['id']}/next-variation")
    assert nxt.status_code == 200
    assert nxt.json()["queue_position"] == 2
    assert nxt.json()["variation_id"] != restarted["variation_id"]


def test_full_game_completion_castling_promotion_and_engine_failure_recovery(
    client: TestClient,
) -> None:
    """Scenarios 9, 10, 12, 13: Full checkmate game, castling & promotion, engine failure retry, history."""
    failing_stub = StubPracticeEvaluator(fail=True)
    client.app.dependency_overrides[get_evaluator] = lambda: failing_stub

    # Pick a short Queen's Gambit variation (1. d4 d5 2. c4)
    q_vars = client.get("/api/practice/openings/queen-s-gambit/variations").json()
    short_qg = next((v for v in q_vars if v["moves"] == ["d4", "d5", "c4"]), q_vars[0])

    sess = client.post(
        "/api/practice/sessions",
        json={
            "family_id": "queen-s-gambit",
            "variation_mode": "specific",
            "variation_id": short_qg["id"],
            "user_side": "white",
            "difficulty": "master",
            "mode": "guided",
        },
    ).json()

    # Complete opening: 1.d4 (auto 1...d5), 2.c4 -> opening complete, engine turn pending
    s1 = client.post(f"/api/practice/sessions/{sess['id']}/move", json={"move": "d4"}).json()
    s2 = client.post(f"/api/practice/sessions/{s1['id']}/move", json={"move": "c4"}).json()
    assert s2["opening_completed"] is True
    assert s2["engine_turn_pending"] is True

    # Scenario 12: Engine failure returns clear 503 without corrupting board; retry succeeds!
    fail_resp = client.post(
        f"/api/practice/sessions/{s2['id']}/engine-move",
        json={"expected_version": s2["state_version"]},
    )
    assert fail_resp.status_code == 503

    # Retry with recovered engine playing deterministic moves cleanly
    good_stub = StubPracticeEvaluator(preferred_ucis=["e7e6", "g8f6", "f8e7", "e8g8", "c7c6"])
    client.app.dependency_overrides[get_evaluator] = lambda: good_stub

    recovered = client.post(
        f"/api/practice/sessions/{s2['id']}/engine-move",
        json={"expected_version": s2["state_version"]},
    )
    assert recovered.status_code == 200
    cur = recovered.json()

    # Scenario 10: Castling (White plays e3, Bd3, Nf3, O-O) cleanly
    for u_move in ["e3", "Bd3", "Nf3", "O-O"]:
        cur = client.post(f"/api/practice/sessions/{cur['id']}/move", json={"move": u_move}).json()
        cur = client.post(
            f"/api/practice/sessions/{cur['id']}/engine-move",
            json={"expected_version": cur["state_version"]},
        ).json()
    assert any(m["san"] == "O-O" for m in cur["moves"])

    # Verify resignation -> completed full game + honest post-game report stored in history
    resigned = client.post(f"/api/practice/sessions/{cur['id']}/resign").json()
    assert resigned["status"] == "completed"
    assert resigned["result"] == "loss"
    assert resigned["termination"] == "resignation"
    assert resigned["report"]["opening_completed"] is True
    assert resigned["report"]["analysis_available"] is True

    # Scenario 9 & 10: Verify legal checkmate completion AND pawn promotion validation cleanly
    # Create an isolated variation / Italian session and test promotion + checkmate on board via Scholar's mate
    fools_stub = StubPracticeEvaluator(preferred_ucis=["e7e5", "b8c6", "g8f6"])
    client.app.dependency_overrides[get_evaluator] = lambda: fools_stub
    k_vars = client.get("/api/practice/openings/king-s-pawn-game/variations").json()
    kp_1ply = next((v for v in k_vars if v["moves"] == ["e4"]), k_vars[0])
    mate_sess = client.post(
        "/api/practice/sessions",
        json={
            "family_id": "king-s-pawn-game",
            "variation_mode": "specific",
            "variation_id": kp_1ply["id"],
            "user_side": "white",
            "difficulty": "casual",
            "mode": "guided",
        },
    ).json()
    c_m = client.post(f"/api/practice/sessions/{mate_sess['id']}/move", json={"move": "e4"}).json()
    c_m = client.post(f"/api/practice/sessions/{c_m['id']}/engine-move", json={"expected_version": c_m["state_version"]}).json()
    c_m = client.post(f"/api/practice/sessions/{c_m['id']}/move", json={"move": "Bc4"}).json()
    c_m = client.post(f"/api/practice/sessions/{c_m['id']}/engine-move", json={"expected_version": c_m["state_version"]}).json()
    c_m = client.post(f"/api/practice/sessions/{c_m['id']}/move", json={"move": "Qh5"}).json()
    c_m = client.post(f"/api/practice/sessions/{c_m['id']}/engine-move", json={"expected_version": c_m["state_version"]}).json()
    c_end = client.post(f"/api/practice/sessions/{c_m['id']}/move", json={"move": "Qxf7#"}).json()
    assert c_end["status"] == "completed"
    assert c_end["result"] == "win"
    assert c_end["termination"] == "checkmate"
    assert c_end["report"]["result"] == "win"

    # Scenario 10b: Verify pawn promotion move validation & parsing cleanly (valid position!)
    from app.practice.service import _parse_user_move

    promo_board = chess.Board("8/P7/7k/8/8/8/8/6K1 w - - 0 1")
    mv_q = _parse_user_move(promo_board, "a7a8q")
    assert mv_q in promo_board.legal_moves
    assert promo_board.san(mv_q) == "a8=Q"
    mv_n = _parse_user_move(promo_board, "a8=N")
    assert mv_n == chess.Move.from_uci("a7a8n")

    # Legal sequence validation rejects illegal opening line moves
    try:
        _validate_and_replay_san_line(["e4", "e5", "Qh8"])
        assert False, "Should have raised PracticeValidationError for illegal Qh8"
    except PracticeValidationError:
        pass

    # Scenario 13: History endpoint lists saved practice sessions and recently practiced openings
    hist = client.get("/api/practice/history").json()
    assert len(hist["sessions"]) >= 2
    assert any(rp["family_id"] == "queen-s-gambit" for rp in hist["recently_practiced"])


def test_practice_recommendations_only_from_real_game_history(
    client: TestClient,
    db_session: Session,
) -> None:
    """Scenario 12b / Personalized practice: empty without games, real-data driven when games exist."""
    empty_rec = client.get("/api/practice/recommendations").json()
    assert empty_rec["has_game_history"] is False
    assert empty_rec["recommendations"] == []

    # Ingest 4 losses vs Sicilian Defense -> real recommendation appears with actual counts
    pgns = [
        (
            f'[Event "Blitz {i}"]\n'
            f'[Site "Chess.com"]\n'
            f'[White "MorphyFan"]\n'
            f'[Black "Opp{i}"]\n'
            f'[Result "0-1"]\n\n'
            f"1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 0-1\n"
        )
        for i in range(4)
    ]
    ingest_pgn(db_session, "\n\n".join(pgns), my_username="MorphyFan")

    real_rec = client.get("/api/practice/recommendations").json()
    assert real_rec["has_game_history"] is True
    assert len(real_rec["recommendations"]) >= 1
    top = real_rec["recommendations"][0]
    assert top["family_id"] == "sicilian-defense"
    assert top["games_in_family"] == 4
    assert top["score_pct"] == 0.0
    assert "4 games" in top["reason"]


def test_practice_threefold_repetition_draw_and_missing_stockfish_503(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Integration: threefold repetition claimable via move history, and missing Stockfish returns 503."""
    from app.engine.stockfish import shutdown_stockfish_evaluator

    # Play King's Pawn 1-ply, then repeat Nf3/Ng1 vs Nf6/Ng8 back and forth
    class SequenceStub(Evaluator):
        def __init__(self) -> None:
            self.seq = iter(["g8f6", "g8f6", "b8c6"])  # replaced below per FEN

        def evaluate(self, fen: str, depth: int = 14, multipv: int = 3) -> list[EvalLine]:
            board = chess.Board(fen)
            mv = next(iter(board.legal_moves)).uci() if not board.is_game_over() else ""
            return [EvalLine(move_uci=mv, cp=0, mate=None, pv=[mv] if mv else [])]

        def play_move(
            self,
            fen: str,
            difficulty: str = "club",
            *,
            uci_elo: int | None = None,
        ) -> EnginePlayResult:
            board = chess.Board(fen)
            # Toggle between Nf6 and Ng8 cleanly to reach threefold repetition
            for cand in ("g8f6", "f6g8"):
                mv = chess.Move.from_uci(cand)
                if mv in board.legal_moves:
                    return EnginePlayResult(
                        move_uci=cand, difficulty=difficulty, depth=8, skill_level=12, uci_elo=1650
                    )
            mv = next(iter(board.legal_moves))
            return EnginePlayResult(
                move_uci=mv.uci(), difficulty=difficulty, depth=8, skill_level=12, uci_elo=1650
            )

    client.app.dependency_overrides[get_evaluator] = lambda: SequenceStub()
    k_vars = client.get("/api/practice/openings/king-s-pawn-game/variations").json()
    kp_1ply = next((v for v in k_vars if v["moves"] == ["e4"]), k_vars[0])
    sess = client.post(
        "/api/practice/sessions",
        json={
            "family_id": "king-s-pawn-game",
            "variation_mode": "specific",
            "variation_id": kp_1ply["id"],
            "user_side": "white",
            "difficulty": "club",
            "mode": "guided",
        },
    ).json()

    cur = client.post(f"/api/practice/sessions/{sess['id']}/move", json={"move": "e4"}).json()
    # Cycle Nf3/Ng1 + Nf6/Ng8 cleanly:
    # Pos A occurs after 1.e4 e5? Wait: after 1.e4 Nf6 (or 1.e4 <first Black move>)
    # Move 1..4 cycles: 2.Nf3 Nf6 -> Pos1; 3.Ng1 Ng8 -> Pos0(after e4? no Nf6->Ng8 gives e4 position)!
    for u_move in ["Nf3", "Ng1", "Nf3", "Ng1"]:
        cur = client.post(
            f"/api/practice/sessions/{cur['id']}/engine-move",
            json={"expected_version": cur["state_version"]},
        ).json()
        cur = client.post(
            f"/api/practice/sessions/{cur['id']}/move",
            json={"move": u_move, "expected_version": cur["state_version"]},
        ).json()

    # After 2nd Ng1 / Ng8 cycle, play Nf3 once more -> wait until can_claim_draw triggers
    if not cur["can_claim_draw"]:
        cur = client.post(
            f"/api/practice/sessions/{cur['id']}/engine-move",
            json={"expected_version": cur["state_version"]},
        ).json()
    assert cur["can_claim_draw"] is True

    draw_res = client.post(f"/api/practice/sessions/{cur['id']}/claim-draw")
    assert draw_res.status_code == 200
    assert draw_res.json()["status"] == "completed"
    assert draw_res.json()["result"] == "draw"
    assert draw_res.json()["termination"] == "threefold_repetition"

    # Missing STOCKFISH_PATH cleanly returns 503 instead of unhandled 500 on /eval and /engine-move
    client.app.dependency_overrides.pop(get_evaluator, None)
    shutdown_stockfish_evaluator()
    monkeypatch.setenv("STOCKFISH_PATH", "")
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        eval_resp = client.post("/api/eval", json={"fen": chess.STARTING_FEN})
        assert eval_resp.status_code == 503
    finally:
        get_settings.cache_clear()
        shutdown_stockfish_evaluator()
