"""Tests for opponent ELO controls, persistence, and hybrid practice mistake coaching."""

from __future__ import annotations

import chess
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from app.api.deps import get_evaluator
from app.engine.base import (
    DIFFICULTY_PROFILES,
    STOCKFISH_UCI_ELO_MAX,
    STOCKFISH_UCI_ELO_MIN,
    EnginePlayResult,
    EvalLine,
    Evaluator,
    resolve_strength_label,
    validate_custom_elo,
)
from app.llm.client import LlmCompletion
from app.practice.coaching import coach_practice_move


class RecordingEvaluator(Evaluator):
    """Stub evaluator returning controllable evals and recording play_move ELO calls."""

    def __init__(
        self,
        *,
        eval_map: dict[str, list[EvalLine]] | None = None,
        default_cp: int = 20,
        preferred_uci: str | None = None,
    ) -> None:
        self.eval_map = eval_map or {}
        self.default_cp = default_cp
        self.preferred_uci = preferred_uci
        self.play_calls: list[tuple[str, str, int | None]] = []

    def evaluate(self, fen: str, depth: int = 14, multipv: int = 3) -> list[EvalLine]:
        if fen in self.eval_map:
            return self.eval_map[fen]
        board = chess.Board(fen)
        if board.is_game_over(claim_draw=False):
            return [EvalLine(move_uci="", cp=0, mate=None, pv=[])]
        mv = next(iter(board.legal_moves)).uci()
        return [EvalLine(move_uci=mv, cp=self.default_cp, mate=None, pv=[mv])]

    def play_move(
        self,
        fen: str,
        difficulty: str = "club",
        *,
        uci_elo: int | None = None,
    ) -> EnginePlayResult:
        self.play_calls.append((fen, difficulty, uci_elo))
        board = chess.Board(fen)
        profile = DIFFICULTY_PROFILES[difficulty]
        mv = None
        if self.preferred_uci:
            try:
                cand = chess.Move.from_uci(self.preferred_uci)
                if cand in board.legal_moves:
                    mv = cand
            except ValueError:
                pass
        if mv is None:
            mv = next(iter(board.legal_moves))
        return EnginePlayResult(
            move_uci=mv.uci(),
            difficulty=profile.id,
            depth=profile.depth,
            skill_level=profile.skill_level,
            uci_elo=uci_elo if uci_elo is not None else profile.uci_elo,
        )


class StubGateway:
    """Fake LLM gateway returning canned completions or simulating outage."""

    def __init__(
        self,
        *,
        configured: bool = True,
        response: dict | None = None,
        provider: str = "mock-llm",
        model: str = "mock-model",
    ) -> None:
        self._configured = configured
        self._response = response
        self._provider = provider
        self._model = model
        self.calls = 0

    def has_configured_provider(self) -> bool:
        return self._configured

    def complete_json(self, db, messages, *, validate_fn=None):
        self.calls += 1
        if self._response is None:
            return None
        if validate_fn is not None and not validate_fn(self._response):
            return None
        return LlmCompletion(
            data=self._response,
            raw_text="{}",
            provider=self._provider,
            model=self._model,
            tokens_in=50,
            tokens_out=60,
        )


def test_custom_elo_validation_and_persistence(client: TestClient) -> None:
    """ELO bounds enforced honestly, persisted across sessions/restarts/queue and settings."""
    assert validate_custom_elo(None) is None
    assert validate_custom_elo(1500) == 1500
    assert resolve_strength_label("club", 1500) == "Custom (1500 ELO)"

    with pytest.raises(ValueError):
        validate_custom_elo(STOCKFISH_UCI_ELO_MIN - 1)
    with pytest.raises(ValueError):
        validate_custom_elo(STOCKFISH_UCI_ELO_MAX + 1)

    # /difficulties returns presets and verified bounds
    diffs = client.get("/api/practice/difficulties")
    assert diffs.status_code == 200
    rows = diffs.json()
    assert len(rows) == 5
    assert rows[0]["elo_min"] == STOCKFISH_UCI_ELO_MIN
    assert rows[0]["elo_max"] == STOCKFISH_UCI_ELO_MAX

    # Out-of-range ELO rejected with 400
    bad_sess = client.post(
        "/api/practice/sessions",
        json={
            "family_id": "italian-game",
            "variation_mode": "specific",
            "user_side": "white",
            "difficulty": "club",
            "opponent_elo": 900,
            "mode": "guided",
        },
    )
    assert bad_sess.status_code == 400

    # Settings persistence including clearing custom ELO back to null
    put1 = client.put(
        "/api/settings",
        json={"default_practice_difficulty": "strong", "default_practice_elo": 1820},
    )
    assert put1.status_code == 200
    assert put1.json()["default_practice_difficulty"] == "strong"
    assert put1.json()["default_practice_elo"] == 1820

    bad_put = client.put("/api/settings", json={"default_practice_elo": 500})
    assert bad_put.status_code == 400

    put2 = client.put(
        "/api/settings",
        json={"default_practice_difficulty": "casual", "default_practice_elo": None},
    )
    assert put2.status_code == 200
    assert put2.json()["default_practice_difficulty"] == "casual"
    assert put2.json()["default_practice_elo"] is None

    # Valid custom ELO applied to engine after forced opening ends & preserved in queue/restart
    stub = RecordingEvaluator()
    client.app.dependency_overrides[get_evaluator] = lambda: stub

    created = client.post(
        "/api/practice/sessions",
        json={
            "family_id": "king-s-pawn-game",
            "variation_mode": "all",
            "user_side": "white",
            "difficulty": "club",
            "opponent_elo": 1740,
            "mode": "guided",
        },
    )
    assert created.status_code == 201
    sess = created.json()
    assert sess["opponent_elo"] == 1740
    assert sess["difficulty_label"] == "Custom (1740 ELO)"

    # Deviate into free play -> engine receives exact custom ELO 1740
    m1 = client.post(
        f"/api/practice/sessions/{sess['id']}/move",
        json={"move": "h3", "expected_version": sess["state_version"]},
    ).json()
    if m1["status"] == "deviated":
        m1 = client.post(
            f"/api/practice/sessions/{m1['id']}/resolve-deviation",
            json={"action": "continue_free_play", "expected_version": m1["state_version"]},
        ).json()
    eng = client.post(
        f"/api/practice/sessions/{m1['id']}/engine-move",
        json={"expected_version": m1["state_version"]},
    )
    assert eng.status_code == 200
    assert stub.play_calls[-1][2] == 1740

    # Stale engine move request ignored with 409
    stale = client.post(
        f"/api/practice/sessions/{m1['id']}/engine-move",
        json={"expected_version": m1["state_version"]},
    )
    assert stale.status_code == 409

    # Restart preserves custom ELO
    restarted = client.post(f"/api/practice/sessions/{sess['id']}/restart", json={}).json()
    assert restarted["opponent_elo"] == 1740

    # Next variation in queue preserves custom ELO
    nxt = client.post(f"/api/practice/sessions/{sess['id']}/next-variation").json()
    assert nxt["opponent_elo"] == 1740


def test_coaching_quiet_on_good_move_and_explains_blunder_deterministically(
    client: TestClient,
    db_session: Session,
) -> None:
    """Good moves stay quiet; hanging-piece blunders produce 5-part beginner explanations."""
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

    # Play normal 1.e4 -> engine likes it -> should_coach=False
    s1 = client.post(
        f"/api/practice/sessions/{sess['id']}/move",
        json={"move": "e4", "expected_version": sess["state_version"]},
    ).json()
    good_ev = RecordingEvaluator(
        eval_map={
            chess.STARTING_FEN: [EvalLine(move_uci="e2e4", cp=30, mate=None, pv=["e2e4", "e7e5"])],
            s1["current_fen"]: [EvalLine(move_uci="e7e5", cp=30, mate=None, pv=["e7e5", "g1f3"])],
        }
    )
    quiet = coach_practice_move(db_session, sess["id"], ply=1, evaluator=good_ev)
    assert quiet["should_coach"] is False
    assert quiet["classification"] == "best"

    # Now play a blunder where White leaves the queen hanging on h5 to ...Nxh5?
    # Let's play 1...e5 via stub, then 2. Qh5? Wait, simpler: 1...f6 then 2. Qh5?
    # Even simpler: 1...Nc6 then 2. Qh5? No, test exact hanging queen: 1. e4 e5 -> 2. Qg4? d6?
    # Let's set up 1.e4 d5 2. Nf3 -> no, 2. Qh5 Nf6 3. Qe5? Just feed exact real board eval dropping +300 -> -400!
    stub_e5 = RecordingEvaluator(preferred_uci="e7e5")
    client.app.dependency_overrides[get_evaluator] = lambda: stub_e5
    s2 = client.post(
        f"/api/practice/sessions/{s1['id']}/engine-move",
        json={"expected_version": s1["state_version"]},
    ).json()
    s3 = client.post(
        f"/api/practice/sessions/{s2['id']}/move",
        json={"move": "Qh5", "expected_version": s2["state_version"]},
    ).json()
    # Now play 2...Nc6 (forced via stub), then hang the queen with 3. Qxe5+? (No, use 3. Qf5 leaving it to d6/Bxf5, OR simply 3. Bc4 g6 4. Qf3)
    # Better yet: 2. Ba6? No, Ba6 is immediately attacked by b7!
    s4 = client.post(
        f"/api/practice/sessions/{s3['id']}/move",
        json={"move": "Ba6", "expected_version": s3["state_version"]},
    )
    # Handle if turn is engine's
    if s4.status_code == 409:
        pass
    # Clean fresh session for hanging bishop on a6: 1.e4 e5 2.Bc4 Nf6? No: 1.e4 e5 2.Ba6! (bxa6)
    s_hang = client.post(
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
    h1 = client.post(f"/api/practice/sessions/{s_hang['id']}/move", json={"move": "e4"}).json()
    h2 = client.post(
        f"/api/practice/sessions/{h1['id']}/engine-move",
        json={"expected_version": h1["state_version"]},
    ).json()
    h3 = client.post(
        f"/api/practice/sessions/{h2['id']}/move",
        json={"move": "Ba6", "expected_version": h2["state_version"]},
    ).json()
    fen_before = h3["moves"][-1]["fen_before"]
    fen_after = h3["moves"][-1]["fen_after"]

    blunder_ev = RecordingEvaluator(
        eval_map={
            fen_before: [EvalLine(move_uci="g1f3", cp=40, mate=None, pv=["g1f3", "b8c6"])],
            fen_after: [EvalLine(move_uci="b7a6", cp=-350, mate=None, pv=["b7a6", "d2d3"])],
        }
    )

    # First: LLM gateway rejects illegal move -> falls back cleanly to deterministic template!
    bad_llm = StubGateway(
        configured=True,
        response={
            "what_happened": "You played Ba6.",
            "why_mistake": "It allows Qh8 right away.",  # ILLEGAL hallucinated move!
            "what_missed": "They take.",
            "better_move": "Play Nf3.",
            "takeaway": "Check undefended squares.",
        },
    )
    res_fallback = coach_practice_move(
        db_session,
        s_hang["id"],
        ply=3,
        use_llm=True,
        evaluator=blunder_ev,
        gateway=bad_llm,
    )
    assert bad_llm.calls == 1
    assert res_fallback["should_coach"] is True
    assert res_fallback["classification"] == "blunder"
    assert res_fallback["blunder_category"] == "hung_piece"
    assert res_fallback["source"] == "template"  # fell back cleanly!
    assert "bishop on a6" in res_fallback["headline"].lower()
    assert res_fallback["what_happened"]
    assert res_fallback["why_mistake"]
    assert res_fallback["what_missed"]
    assert "Nf3" in res_fallback["better_move"]
    assert res_fallback["takeaway"]
    assert "a6" in res_fallback["highlight_squares"]

    # Second: valid LLM completion referencing only real moves succeeds
    good_llm = StubGateway(
        configured=True,
        response={
            "what_happened": "You moved your bishop to a6 without protection.",
            "why_mistake": "Black can capture it with bxa6 for free.",
            "what_missed": "The b7 pawn attacks a6 directly.",
            "better_move": "Developing with Nf3 keeps everything safe.",
            "takeaway": "Check if a square is attacked before dropping a piece there.",
        },
    )
    res_llm = coach_practice_move(
        db_session,
        s_hang["id"],
        ply=3,
        use_llm=True,
        evaluator=blunder_ev,
        gateway=good_llm,
    )
    assert res_llm["source"] == "coach"
    assert res_llm["provider"] == "mock-llm"

    # Third: inaccuracy on a fresh position does NOT call LLM even when use_llm=True
    s_inacc = client.post(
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
    i1 = client.post(f"/api/practice/sessions/{s_inacc['id']}/move", json={"move": "e4"}).json()
    i2 = client.post(
        f"/api/practice/sessions/{i1['id']}/engine-move",
        json={"expected_version": i1["state_version"]},
    ).json()
    i3 = client.post(
        f"/api/practice/sessions/{i2['id']}/move",
        json={"move": "h3", "expected_version": i2["state_version"]},
    ).json()
    i_before = i3["moves"][-1]["fen_before"]
    i_after = i3["moves"][-1]["fen_after"]
    inacc_ev = RecordingEvaluator(
        eval_map={
            i_before: [EvalLine(move_uci="g1f3", cp=40, mate=None, pv=["g1f3"])],
            i_after: [EvalLine(move_uci="b8c6", cp=-50, mate=None, pv=["b8c6"])],
        }
    )
    never_called = StubGateway(configured=True, response=None)
    res_inacc = coach_practice_move(
        db_session,
        s_inacc["id"],
        ply=3,
        use_llm=True,
        evaluator=inacc_ev,
        gateway=never_called,
    )
    assert res_inacc["classification"] == "inaccuracy"
    assert never_called.calls == 0


def test_coaching_distinguishes_opening_deviation_from_blunder(
    client: TestClient,
    db_session: Session,
) -> None:
    """Legal deviation with sound eval returns 'deviation' note; missing engine still coaches deviation."""
    italian_vars = client.get("/api/practice/openings/italian-game/variations").json()
    giuoco = next(
        (v for v in italian_vars if v["moves"] == ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"]),
        italian_vars[0],
    )
    sess = client.post(
        "/api/practice/sessions",
        json={
            "family_id": "italian-game",
            "variation_mode": "specific",
            "variation_id": giuoco["id"],
            "user_side": "white",
            "difficulty": "club",
            "mode": "guided",
        },
    ).json()
    s1 = client.post(f"/api/practice/sessions/{sess['id']}/move", json={"move": "e4"}).json()
    dev = client.post(
        f"/api/practice/sessions/{s1['id']}/move",
        json={"move": "d4", "expected_version": s1["state_version"]},
    ).json()
    assert dev["status"] == "deviated"
    dev_ply = dev["moves"][-1]["ply"]

    # Case A: engine absent -> still returns helpful deviation note (no crash)
    no_eng = coach_practice_move(db_session, sess["id"], ply=dev_ply, evaluator=None)
    assert no_eng["should_coach"] is True
    assert no_eng["is_deviation"] is True
    assert no_eng["classification"] == "deviation"
    assert "Nf3" in no_eng["better_move"]

    # Case B: engine likes d4 objectively -> still classified as 'deviation', not blunder
    sound_ev = RecordingEvaluator(default_cp=20)
    sound_res = coach_practice_move(db_session, sess["id"], ply=dev_ply, evaluator=sound_ev)
    assert sound_res["should_coach"] is True
    assert sound_res["is_deviation"] is True
    assert sound_res["classification"] == "deviation"


def test_alembic_upgrade_from_0003_adds_opponent_elo(tmp_path) -> None:
    """Verify Alembic migration 0004 cleanly upgrades an existing 0003 SQLite DB."""
    db_path = tmp_path / "upgrade_test.db"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")

    command.upgrade(cfg, "0003_opening_practice")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    cols_before = {c["name"] for c in inspect(engine).get_columns("practice_sessions")}
    assert "opponent_elo" not in cols_before

    command.upgrade(cfg, "head")
    cols_after = {c["name"] for c in inspect(engine).get_columns("practice_sessions")}
    assert "opponent_elo" in cols_after
    engine.dispose()
