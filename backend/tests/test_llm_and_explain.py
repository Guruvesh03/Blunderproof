"""Tests for LLM provider chain, 429 fallback, caching, move validation, and endpoints."""

import json

import chess
from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.service import analyze_game
from app.api.deps import get_evaluator, get_llm_gateway
from app.core.config import Settings
from app.db.models import Explanation, Game, LlmUsage, Move
from app.explain.service import generate_game_explanations
from app.explain.validator import build_allowed_moves_for_position, validate_text_moves
from app.fetcher.ingest import ingest_pgn
from app.llm.client import LlmGateway, utc_day_str
from app.llm.config import ProviderConfig, load_provider_configs
from tests.conftest import FIXTURES_DIR
from tests.test_analysis_and_queue import FakeEvaluator


def _make_providers() -> list[ProviderConfig]:
    return [
        ProviderConfig(
            name="p1",
            base_url="https://p1.example/v1",
            api_key_env="GROQ_API_KEY",
            model="model-p1",
            daily_request_limit=5,
            enabled=True,
        ),
        ProviderConfig(
            name="p2",
            base_url="https://p2.example/v1",
            api_key_env="GEMINI_API_KEY",
            model="model-p2",
            daily_request_limit=5,
            enabled=True,
        ),
    ]


def _make_settings(db_url: str, *, ask_daily_limit: int = 25) -> Settings:
    return Settings(
        chesscom_username="Paul Morphy",
        groq_api_key="test-key-1",
        gemini_api_key="test-key-2",
        database_url=db_url,
        ask_daily_limit=ask_daily_limit,
    )


def test_example_providers_toml_has_empty_models_and_disabled() -> None:
    """Committed providers.example.toml leaves model IDs empty and disabled."""
    from app.core.config import BACKEND_DIR

    entries = load_provider_configs(BACKEND_DIR / "config" / "providers.example.toml")
    names = [p.name for p in entries]
    assert names == ["groq", "cerebras", "gemini", "openrouter"]
    assert all(p.model == "" and p.enabled is False for p in entries)


def test_validator_rejects_hallucinated_move_and_allows_square_refs() -> None:
    """Validator allows legal moves and square refs like 'on c3', rejects illegal moves."""
    fen = chess.STARTING_FEN
    allowed = build_allowed_moves_for_position(fen, played_uci="e2e4", extra_lines_ucis=[["e7e5", "g1f3"]])

    assert validate_text_moves("You played e4, and Black can answer e5 or Nf6.", allowed) is True
    assert validate_text_moves("Your knight on c3 would block the c-pawn.", allowed) is True
    # Hallucinated illegal move Qh5+ from starting position
    assert validate_text_moves("Play Qh5+ right away to win.", allowed) is False
    # Impossible coordinate hallucination
    assert validate_text_moves("Move Nf9 to attack.", allowed) is False


def test_gateway_429_fallback_usage_and_validation_retry(db_session: Session, db_url: str) -> None:
    """429 on p1 falls back to p2; hallucinated output on p1 retries once on p2."""
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.host)
        if request.url.host == "p1.example":
            if len(calls) == 1:
                return httpx.Response(429, json={"error": "rate limit"})
            # Second test case: p1 returns hallucinated illegal move
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "explanation": "Play Qxh7# immediately.",
                                        "lesson": "Checkmate.",
                                        "pattern": "missed_mate",
                                    }
                                )
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 20, "completion_tokens": 10},
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "explanation": "You played e4 and kept the center balanced.",
                                    "lesson": "Control central squares early.",
                                    "pattern": "opening",
                                }
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 40, "completion_tokens": 18},
            },
        )

    settings = _make_settings(db_url)
    gateway = LlmGateway(
        _make_providers(),
        settings=settings,
        transport=httpx.MockTransport(handler),
    )

    # First call: p1 returns 429 -> p2 succeeds
    res1 = gateway.complete_json(
        db_session,
        [{"role": "user", "content": "hi"}],
    )
    assert res1 is not None
    assert res1.provider == "p2"
    assert calls == ["p1.example", "p2.example"]

    today = utc_day_str()
    u2 = db_session.get(LlmUsage, (today, "p2"))
    assert u2 is not None
    assert u2.requests == 1
    assert u2.tokens_in == 40

    # Second call with move validator: p1 hallucinates Qxh7# -> retries once on p2 -> succeeds
    allowed = build_allowed_moves_for_position(chess.STARTING_FEN, played_uci="e2e4")
    res2 = gateway.complete_json(
        db_session,
        [{"role": "user", "content": "hi"}],
        validate_fn=lambda d: validate_text_moves(d.get("explanation", ""), allowed),
    )
    assert res2 is not None
    assert res2.provider == "p2"
    assert calls == ["p1.example", "p2.example", "p1.example", "p2.example"]


def test_explain_endpoint_cache_hit_and_fallback_when_unconfigured(
    client: TestClient,
    db_url: str,
) -> None:
    """Caching prevents duplicate network calls; unconfigured providers fall back to templates."""
    opera_pgn = (FIXTURES_DIR / "opera_game.pgn").read_text(encoding="utf-8")
    imp = client.post("/api/games/import-pgn", json={"pgn": opera_pgn, "my_username": "Paul Morphy"})
    game_id = imp.json()["game_ids"][0]

    # Analyze game using FakeEvaluator
    from app.db.session import create_db_engine
    from sqlalchemy.orm import sessionmaker

    engine = create_db_engine(db_url)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    try:
        with factory() as sess:
            analyze_game(sess, game_id, FakeEvaluator(), depth=10, multipv=3)
    finally:
        engine.dispose()

    # 1. With no enabled providers -> graceful template fallback
    empty_gw = LlmGateway([], settings=_make_settings(db_url))
    client.app.dependency_overrides[get_llm_gateway] = lambda: empty_gw

    usage_empty = client.get("/api/llm/usage").json()
    assert usage_empty["configured"] is False

    tpl_resp = client.post(f"/api/moves/{game_id}/1/explain", json={"deep": False})
    assert tpl_resp.status_code == 200
    assert tpl_resp.json()["source"] == "template"

    # 2. With mocked provider -> first call hits network, second hits cache
    network_calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal network_calls
        network_calls += 1
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "explanation": "You played e4 to claim central space.",
                                    "lesson": "Develop pieces toward the center.",
                                    "pattern": "opening",
                                }
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 50, "completion_tokens": 20},
            },
        )

    mock_gw = LlmGateway(
        [_make_providers()[1]],
        settings=_make_settings(db_url),
        transport=httpx.MockTransport(handler),
    )
    client.app.dependency_overrides[get_llm_gateway] = lambda: mock_gw

    r1 = client.post(f"/api/moves/{game_id}/1/explain", json={"deep": False})
    assert r1.status_code == 200
    assert r1.json()["source"] == "coach"
    assert r1.json()["cached"] is False
    assert network_calls == 1

    r2 = client.post(f"/api/moves/{game_id}/1/explain", json={"deep": False})
    assert r2.status_code == 200
    assert r2.json()["source"] == "coach"
    assert r2.json()["cached"] is True
    assert network_calls == 1  # Zero network call on cache hit!


def test_batched_generation_summary_and_ask_cap(
    client: TestClient,
    db_session: Session,
    db_url: str,
) -> None:
    """Batch <= 6 moves + 1 game summary; /api/ask enforces configurable daily cap."""
    # Create a game with 7 errors for White to verify 2 batches (6 + 1) + 1 summary = 3 calls
    game = Game(
        source="pgn",
        external_id="batch-test-game",
        my_color="white",
        my_username="Hero",
        opponent_username="Rival",
        result="loss",
        pgn="1. e4 e5 *",
        num_plies=7,
        analysis_status="done",
        accuracy_me=52.0,
        accuracy_opp=91.0,
    )
    for ply in range(1, 8):
        game.moves.append(
            Move(
                ply=ply,
                san="e4" if ply == 1 else "a3",
                uci="e2e4" if ply == 1 else "a2a3",
                fen_before=chess.STARTING_FEN,
                fen_after="rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
                color="white",
                classification="mistake",
                best_uci="d2d4",
                best_san="d4",
                blunder_category="other",
                phase="opening",
            )
        )
    db_session.add(game)
    db_session.commit()
    db_session.refresh(game)

    batch_sizes: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        user_msg = body["messages"][1]["content"]
        if "Moves:\n" in user_msg:
            raw_list = user_msg.split("Moves:\n", 1)[1]
            parsed_items = json.loads(raw_list)
            batch_sizes.append(len(parsed_items))
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "moves": [
                                            {
                                                "ply": item["ply"],
                                                "explanation": f"Prefer {item['best']} in this position.",
                                                "lesson": "Develop central pawns.",
                                                "pattern": "opening",
                                            }
                                            for item in parsed_items
                                        ]
                                    }
                                )
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 30, "completion_tokens": 20},
                },
            )
        if "Move facts:\n" in user_msg:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "explanation": "Prefer d4 in this position.",
                                        "lesson": "Develop central pawns.",
                                        "pattern": "opening",
                                    }
                                )
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 25, "completion_tokens": 15},
                },
            )
        if "Game facts:\n" in user_msg:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "strengths": ["Active opening intent."],
                                        "recurring_problems": [
                                            "Passive flank pawn pushes.",
                                            "Slow development.",
                                            "Missed central breaks.",
                                        ],
                                        "practice_focus": "Contest the center with d4.",
                                    }
                                )
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 35, "completion_tokens": 25},
                },
            )
        if "Question:" in user_msg:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {"answer": "Playing e4 claims central space immediately."}
                                )
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 20, "completion_tokens": 10},
                },
            )
        return httpx.Response(400)

    settings = _make_settings(db_url, ask_daily_limit=1)
    mock_gw = LlmGateway(
        [_make_providers()[1]],
        settings=settings,
        transport=httpx.MockTransport(handler),
    )
    generate_game_explanations(db_session, game.id, gateway=mock_gw, env_settings=settings)
    assert batch_sizes == [6]

    stored_moves = list(
        db_session.scalars(
            select(Explanation).where(Explanation.game_id == game.id, Explanation.kind == "move")
        ).all()
    )
    stored_sum = db_session.scalar(
        select(Explanation).where(Explanation.game_id == game.id, Explanation.kind == "game")
    )
    assert len(stored_moves) == 7
    assert stored_sum is not None

    # Test /api/games/{id} exposes both coach_explanation and game_summary
    detail = client.get(f"/api/games/{game.id}").json()
    assert detail["game_summary"]["practice_focus"] == "Contest the center with d4."
    assert detail["moves"][0]["coach_explanation"]["provider"] == "p2"

    # Test /api/ask + daily limit enforcement
    from app.api.deps import get_app_settings

    client.app.dependency_overrides[get_llm_gateway] = lambda: mock_gw
    client.app.dependency_overrides[get_app_settings] = lambda: settings
    client.app.dependency_overrides[get_evaluator] = lambda: FakeEvaluator()

    ask1 = client.post(
        "/api/ask",
        json={"fen": chess.STARTING_FEN, "question": "Is e4 good?"},
    )
    assert ask1.status_code == 200
    assert ask1.json()["source"] == "coach"

    # Second distinct question exceeds ask_daily_limit=1 -> 429
    ask2 = client.post(
        "/api/ask",
        json={"fen": chess.STARTING_FEN, "question": "What about d4?"},
    )
    assert ask2.status_code == 429
