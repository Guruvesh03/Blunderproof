"""Tests for database schema coverage, FastAPI endpoints, and CLI commands."""

from fastapi.testclient import TestClient
import httpx
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.api.deps import get_chesscom_fetcher
from app.cli import main as cli_main
from app.core.config import Settings
from app.db.session import create_db_engine, run_migrations
from app.fetcher.chesscom import ChessComFetcher
from tests.conftest import FIXTURES_DIR

EXPECTED_TABLES = {
    "alembic_version",
    "settings",
    "games",
    "moves",
    "positions",
    "explanations",
    "analysis_jobs",
    "llm_usage",
    "drills",
    "drill_reviews",
    "opening_progress",
    "eco",
}


def test_migration_creates_all_architecture_tables(db_url: str) -> None:
    """Alembic initial migration creates every table defined in docs/ARCHITECTURE.md."""
    run_migrations(db_url)
    engine = create_db_engine(db_url)
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()

    assert EXPECTED_TABLES.issubset(tables)


def test_health_and_settings_endpoints(client: TestClient) -> None:
    """Health endpoint works and settings GET/PUT persist values."""
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "database": "ok"}

    initial = client.get("/api/settings")
    assert initial.status_code == 200
    assert initial.json() == {
        "username": "MorphyFan",
        "recent_games_limit": 25,
        "time_class": "blitz",
        "my_rating_label": "",
        "drill_time_seconds": 10,
        "preferred_style": "none",
        "theory_tolerance": "medium",
        "rating_band": "intermediate",
        "default_practice_difficulty": "club",
        "default_practice_elo": None,
    }

    updated = client.put(
        "/api/settings",
        json={
            "username": "NewPlayer",
            "recent_games_limit": 15,
            "time_class": "rapid",
            "my_rating_label": "Rapid 1750",
            "drill_time_seconds": 15,
            "preferred_style": "sharp",
            "theory_tolerance": "high",
        },
    )
    assert updated.status_code == 200
    assert updated.json() == {
        "username": "NewPlayer",
        "recent_games_limit": 15,
        "time_class": "rapid",
        "my_rating_label": "Rapid 1750",
        "drill_time_seconds": 15,
        "preferred_style": "sharp",
        "theory_tolerance": "high",
        "rating_band": "advanced",
        "default_practice_difficulty": "club",
        "default_practice_elo": None,
    }

    fetched_again = client.get("/api/settings")
    assert fetched_again.json()["username"] == "NewPlayer"
    assert fetched_again.json()["recent_games_limit"] == 15


def test_import_pgn_list_filter_pagination_and_detail(client: TestClient) -> None:
    """Import Opera Game twice via API, filter games, paginate, and fetch game detail."""
    opera_pgn = (FIXTURES_DIR / "opera_game.pgn").read_text(encoding="utf-8")

    r1 = client.post(
        "/api/games/import-pgn",
        json={"pgn": opera_pgn, "my_username": "Paul Morphy"},
    )
    assert r1.status_code == 200
    assert r1.json()["imported"] == 1
    assert r1.json()["duplicates"] == 0
    game_id = r1.json()["game_ids"][0]

    r2 = client.post(
        "/api/games/import-pgn",
        json={"pgn": opera_pgn, "my_username": "Paul Morphy"},
    )
    assert r2.status_code == 200
    assert r2.json()["imported"] == 0
    assert r2.json()["duplicates"] == 1

    listed = client.get("/api/games", params={"color": "white", "result": "win", "limit": 10, "offset": 0})
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == game_id
    assert body["items"][0]["opening_name"] == "Philidor Defense"

    empty_filter = client.get("/api/games", params={"color": "black"})
    assert empty_filter.status_code == 200
    assert empty_filter.json()["total"] == 0

    detail = client.get(f"/api/games/{game_id}")
    assert detail.status_code == 200
    detail_json = detail.json()
    assert detail_json["num_plies"] == 33
    assert len(detail_json["moves"]) == 33
    assert detail_json["moves"][0]["san"] == "e4"
    assert detail_json["moves"][-1]["san"] == "Rd8#"

    missing = client.get("/api/games/99999")
    assert missing.status_code == 404


def test_sync_endpoint_with_mocked_fetcher(client: TestClient) -> None:
    """POST /api/sync imports qualifying games and dedupes on repeated sync."""
    pgn = (
        '[Event "Live Chess"]\n'
        '[Site "Chess.com"]\n'
        '[Date "2026.12.15"]\n'
        '[White "MorphyFan"]\n'
        '[Black "Rival"]\n'
        '[Result "1-0"]\n'
        '[TimeControl "180+2"]\n'
        '[Link "https://www.chess.com/game/live/777"]\n\n'
        "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. c3 Nf6 5. d4 exd4 1-0\n"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/archives"):
            return httpx.Response(
                200,
                json={"archives": ["https://api.chess.com/pub/player/morphyfan/games/2026/12"]},
            )
        if request.url.path.endswith("/2026/12"):
            return httpx.Response(
                200,
                json={
                    "games": [
                        {
                            "url": "https://www.chess.com/game/live/777",
                            "rules": "chess",
                            "time_class": "blitz",
                            "time_control": "180+2",
                            "end_time": 1765800000,
                            "rated": True,
                            "white": {"username": "MorphyFan", "rating": 1550},
                            "black": {"username": "Rival", "rating": 1540},
                            "pgn": pgn,
                        }
                    ]
                },
            )
        return httpx.Response(404)

    def _mock_fetcher():
        with ChessComFetcher(
            user_agent="blunderproof-test",
            transport=httpx.MockTransport(handler),
            sleep_fn=lambda _s: None,
        ) as fetcher:
            yield fetcher

    client.app.dependency_overrides[get_chesscom_fetcher] = _mock_fetcher

    first = client.post("/api/sync", json={"limit": 5, "time_class": "blitz"})
    assert first.status_code == 200
    assert first.json()["imported"] == 1
    assert first.json()["duplicates"] == 0

    second = client.post("/api/sync", json={"limit": 5, "time_class": "blitz"})
    assert second.status_code == 200
    assert second.json()["imported"] == 0
    assert second.json()["duplicates"] == 1


def test_cli_migrate_and_import_pgn(
    monkeypatch,
    db_url: str,
    capsys,
) -> None:
    """CLI migrate and import-pgn work end-to-end against an isolated DB."""
    from app.db.session import reset_engine_cache

    monkeypatch.setenv("DATABASE_URL", db_url)
    reset_engine_cache()

    assert cli_main(["migrate"]) == 0
    out_migrate = capsys.readouterr().out
    assert "Migrations applied" in out_migrate

    opera_file = str(FIXTURES_DIR / "opera_game.pgn")
    assert cli_main(["import-pgn", opera_file, "--username", "Paul Morphy"]) == 0
    out_import = capsys.readouterr().out
    assert '"imported": 1' in out_import

    assert cli_main(["import-pgn", opera_file, "--username", "Paul Morphy"]) == 0
    out_dupe = capsys.readouterr().out
    assert '"duplicates": 1' in out_dupe

    reset_engine_cache()
