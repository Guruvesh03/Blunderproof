"""Tests for cross-game patterns dashboard, focus recommendations, and caching."""

from datetime import datetime, timedelta, timezone
import json

import chess
from fastapi.testclient import TestClient
import httpx
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_llm_gateway
from app.core.config import Settings
from app.db.models import Game, Move
from app.llm.client import LlmGateway
from app.llm.config import ProviderConfig


def _seed_patterns_dataset(db: Session) -> list[int]:
    """Create 10 analyzed games + 2 unanalyzed games across openings, colors, and motifs."""
    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    created_ids: list[int] = []

    for idx in range(10):
        my_color = "white" if idx % 2 == 0 else "black"
        opening = (
            "Sicilian Defense: Najdorf Variation"
            if idx < 4
            else ("Sicilian Defense: Dragon Variation" if idx < 6 else "Italian Game")
        )
        eco = "B90" if idx < 6 else "C50"
        result = "loss" if idx < 4 else ("win" if idx % 3 == 0 else "loss")
        accuracy_me = 65.0 + idx * 2.0

        game = Game(
            source="pgn",
            external_id=f"pat-game-{idx}",
            played_at=start + timedelta(days=idx),
            time_class="blitz",
            time_control="180+2",
            base_seconds=180,
            increment=2,
            my_color=my_color,
            my_username="Hero",
            opponent_username=f"Rival{idx}",
            result=result,
            termination="Rival won on time" if idx in (0, 1) else "Checkmate",
            eco=eco,
            opening_name=opening,
            pgn="1. e4 c5 *",
            num_plies=4,
            analysis_status="done",
            accuracy_me=accuracy_me,
            accuracy_opp=82.0,
        )

        # Ply 1: normal move
        game.moves.append(
            Move(
                ply=1,
                san="e4",
                uci="e2e4",
                fen_before=chess.STARTING_FEN,
                fen_after="rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
                color=my_color,
                clock_remaining_ms=170_000,
                time_spent_ms=10_000,
                phase="opening",
                classification="best",
                win_pct_before=52.0,
                win_pct_after=52.0,
            )
        )

        # Ply 2: hung_piece blunder on c3 (first 6 games -> high total win% lost!)
        if idx < 6:
            facts = {
                "hanging_mine_after": [
                    {"piece": "knight", "square": "c3", "value": 3, "net_gain": 3}
                ],
                "tactic_subtype": None,
            }
            game.moves.append(
                Move(
                    ply=2,
                    san="Nc3",
                    uci="b1c3" if my_color == "white" else "b8c6",
                    fen_before=chess.STARTING_FEN,
                    fen_after=chess.STARTING_FEN,
                    color=my_color,
                    clock_remaining_ms=12_000 if idx < 4 else 110_000,
                    time_spent_ms=15_000,
                    phase="middlegame",
                    classification="blunder",
                    blunder_category="hung_piece",
                    win_pct_before=60.0,
                    win_pct_after=25.0 - idx,  # 35..40% loss each
                    best_san="Nf3",
                    template_text="Your knight on c3 was left undefended.",
                    facts_json=json.dumps(facts),
                )
            )
        else:
            # Last 4 games: walked_into_tactic (fork) mistake with smaller loss
            facts = {
                "hanging_mine_after": [],
                "tactic_subtype": "fork",
                "tactics_after_reply": {"forks": [{"square": "c2"}]},
            }
            game.moves.append(
                Move(
                    ply=2,
                    san="a3",
                    uci="a2a3",
                    fen_before=chess.STARTING_FEN,
                    fen_after=chess.STARTING_FEN,
                    color=my_color,
                    clock_remaining_ms=120_000,
                    time_spent_ms=8_000,
                    phase="middlegame",
                    classification="mistake",
                    blunder_category="walked_into_tactic",
                    win_pct_before=55.0,
                    win_pct_after=40.0,
                    best_san="d4",
                    template_text="You walked into a fork.",
                    facts_json=json.dumps(facts),
                )
            )

        db.add(game)
        db.flush()
        created_ids.append(game.id)

    # 2 newer unanalyzed games
    for extra in range(2):
        db.add(
            Game(
                source="pgn",
                external_id=f"pat-unanalyzed-{extra}",
                played_at=start + timedelta(days=12 + extra),
                time_class="blitz",
                my_color="white",
                pgn="1. e4 e5 *",
                num_plies=2,
                analysis_status="not_analyzed",
            )
        )
    db.commit()
    return created_ids


def test_patterns_endpoint_aggregates_motifs_openings_and_coverage(
    client: TestClient,
    db_session: Session,
    db_url: str,
) -> None:
    """GET /api/stats/patterns returns weighted categories, opening families, trend, motifs, and coverage."""
    _seed_patterns_dataset(db_session)

    # Put 12 as recent_games_limit to verify default settings limit when ?last omitted
    client.put("/api/settings", json={"recent_games_limit": 12})

    resp = client.get("/api/stats/patterns")
    assert resp.status_code == 200
    data = resp.json()

    assert data["coverage"]["requested_last"] == 12
    assert data["coverage"]["recent_games_found"] == 12
    assert data["coverage"]["included_games"] == 10
    assert data["coverage"]["label"] == "10 of your last 12 games analyzed"
    assert data["errors_per_game"] == 1.0

    # hung_piece had 6 blunders (~225 total win% lost) > walked_into_tactic (4 mistakes, 60%)
    cats = data["blunder_categories"]
    assert cats[0]["category"] == "hung_piece"
    assert cats[0]["count"] == 6
    assert cats[0]["total_win_pct_lost"] > cats[1]["total_win_pct_lost"]

    # Opening families merged Najdorf + Dragon into "Sicilian Defense" (6 games)
    openings = {op["family"]: op for op in data["by_opening"]}
    assert openings["Sicilian Defense"]["games"] == 6
    assert openings["Italian Game"]["games"] == 4

    # Accuracy trend is chronological (oldest -> newest)
    trend = data["accuracy_trend"]
    assert len(trend) == 10
    assert trend[0]["accuracy_me"] < trend[-1]["accuracy_me"]
    assert data["average_accuracy"] == 74.0

    # Recurring motifs detect repeated hung knight + fork + c3 square
    motif_kinds = {m["kind"] for m in data["recurring_motifs"]}
    assert "hung_piece_type" in motif_kinds
    assert "tactic_type" in motif_kinds
    assert "square" in motif_kinds


def test_focus_endpoint_evidence_and_optional_cached_llm(
    client: TestClient,
    db_session: Session,
    db_url: str,
) -> None:
    """GET /api/stats/focus selects top weighted category, 3 evidence moves, and caches optional LLM."""
    _seed_patterns_dataset(db_session)

    # 1. Without any LLM provider -> rule-based focus still succeeds cleanly
    empty_gw = LlmGateway([], settings=Settings(database_url=db_url))
    client.app.dependency_overrides[get_llm_gateway] = lambda: empty_gw

    res1 = client.get("/api/stats/focus?last=12")
    assert res1.status_code == 200
    f1 = res1.json()
    assert f1["primary_category"] == "hung_piece"
    assert f1["error_count"] == 6
    assert len(f1["evidence"]) == 3
    assert all("game_id" in ev and "ply" in ev for ev in f1["evidence"])
    # Highest win_pct_lost evidence comes first
    assert f1["evidence"][0]["win_pct_lost"] >= f1["evidence"][1]["win_pct_lost"]
    assert f1["secondary"] is not None
    assert f1["coach_paragraph"] is None

    # 2. With mocked LLM provider -> generates paragraph once and caches it
    calls = 0

    def handler(_req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "paragraph": (
                                        "Before moving a minor piece, verify its defenders so you stop "
                                        "leaving knights loose in the middlegame."
                                    )
                                }
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 40, "completion_tokens": 22},
            },
        )

    settings = Settings(gemini_api_key="test-key", database_url=db_url)
    mock_gw = LlmGateway(
        [
            ProviderConfig(
                name="gemini",
                base_url="https://mock.local/v1",
                api_key_env="GEMINI_API_KEY",
                model="mock-flash",
                daily_request_limit=100,
                enabled=True,
            )
        ],
        settings=settings,
        transport=httpx.MockTransport(handler),
    )
    client.app.dependency_overrides[get_llm_gateway] = lambda: mock_gw
    client.app.dependency_overrides[get_app_settings] = lambda: settings

    res2 = client.get("/api/stats/focus?last=12")
    assert res2.status_code == 200
    assert res2.json()["coach_paragraph"] is not None
    assert calls == 1

    res3 = client.get("/api/stats/focus?last=12")
    assert res3.status_code == 200
    assert res3.json()["coach_paragraph"] == res2.json()["coach_paragraph"]
    assert calls == 1  # Cached in explanations!
