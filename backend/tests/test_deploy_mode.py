"""Tests for Phase 11 deployment mode: Postgres URLs, Alembic SQL, auth, rate limits, and analysis-upload."""

from io import StringIO
from pathlib import Path

from alembic import command
from alembic.config import Config
import chess
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from app.core.config import BACKEND_DIR, parse_origins_value, resolve_database_url
from app.core.security import InMemoryRateLimiter
from app.db.models import Game, Move, Position
from app.db.session import create_db_engine, reset_engine_cache, run_migrations
from app.main import create_app


def test_postgres_url_normalization_and_origins_parsing():
    assert (
        resolve_database_url("postgres://user:pw@db.host:5432/app")
        == "postgresql+psycopg://user:pw@db.host:5432/app"
    )
    assert (
        resolve_database_url("postgresql://user:pw@db.host:5432/app?sslmode=require")
        == "postgresql+psycopg://user:pw@db.host:5432/app?sslmode=require"
    )
    assert (
        resolve_database_url("postgresql+psycopg://u:p@h:5432/db")
        == "postgresql+psycopg://u:p@h:5432/db"
    )
    assert resolve_database_url("sqlite:///data/chess.db").startswith("sqlite:///")

    assert parse_origins_value("https://a.example, https://b.example") == [
        "https://a.example",
        "https://b.example",
    ]
    assert parse_origins_value('["https://app.example"]') == ["https://app.example"]


def test_alembic_initial_migration_compiles_for_postgres_dialect():
    """Verify 0001_initial_schema generates valid Postgres offline DDL without SQLite-only syntax."""
    buf = StringIO()
    cfg = Config(str(Path(BACKEND_DIR) / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(BACKEND_DIR) / "alembic"))
    cfg.set_main_option("sqlalchemy.url", "postgresql+psycopg://user:pass@localhost:5432/blunderproof")
    cfg.output_buffer = buf
    command.upgrade(cfg, "head", sql=True)

    ddl = buf.getvalue()
    assert "CREATE TABLE games" in ddl
    assert "CREATE TABLE positions" in ddl
    assert "CREATE TABLE drills" in ddl
    assert "TIMESTAMP WITH TIME ZONE" in ddl


def test_app_token_auth_and_rate_limiter(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    db_file = tmp_path / "auth_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("APP_TOKEN", "top-secret-token-123")
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://study.example.com")
    monkeypatch.setenv("ENGINE_MODE", "browser")
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "3")
    reset_engine_cache()
    run_migrations(db_url)

    app = create_app()
    try:
        with TestClient(app) as client:
            # /api/health bypasses auth and rate limit
            health = client.get("/api/health")
            assert health.status_code == 200
            assert health.json() == {"status": "ok", "database": "ok"}

            # Protected endpoint rejects missing/wrong token while preserving CORS headers
            unauth = client.get(
                "/api/settings",
                headers={"Origin": "https://study.example.com"},
            )
            assert unauth.status_code == 401
            assert unauth.headers.get("access-control-allow-origin") == "https://study.example.com"

            bad_auth = client.get(
                "/api/settings",
                headers={"Authorization": "Bearer wrong-token"},
            )
            assert bad_auth.status_code == 401

            # Valid Bearer token succeeds until modest rate limit (3/min) trips
            for _ in range(3):
                ok = client.get(
                    "/api/settings",
                    headers={"Authorization": "Bearer top-secret-token-123"},
                )
                assert ok.status_code == 200

            limited = client.get(
                "/api/settings",
                headers={"Authorization": "Bearer top-secret-token-123"},
            )
            assert limited.status_code == 429
            assert "Retry-After" in limited.headers
    finally:
        reset_engine_cache()

    limiter = InMemoryRateLimiter(max_requests_per_minute=2, window_seconds=60.0)
    assert limiter.allow("ip1", now=100.0)[0] is True
    assert limiter.allow("ip1", now=101.0)[0] is True
    assert limiter.allow("ip1", now=102.0)[0] is False
    assert limiter.allow("ip1", now=161.0)[0] is True


def test_browser_mode_analysis_upload_and_native_endpoints_disabled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    db_file = tmp_path / "browser_mode.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("ENGINE_MODE", "browser")
    monkeypatch.setenv("STOCKFISH_PATH", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("CHESSCOM_USERNAME", "Hero")
    reset_engine_cache()
    run_migrations(db_url)

    app = create_app()
    try:
        with TestClient(app) as client:
            pgn = """[Event "Live Chess"]
[Site "Chess.com"]
[White "Hero"]
[Black "Opponent"]
[Result "0-1"]

1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7# 0-1
"""
            #Wait: valid Fool's/scholar's short game for upload: 1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 0-1
            pgn = """[Event "Browser Test"]
[Site "Chess.com"]
[White "Hero"]
[Black "Opponent"]
[Result "0-1"]

1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 0-1
"""
            imp = client.post("/api/games/import-pgn", json={"pgn": pgn, "my_username": "Hero"})
            assert imp.status_code == 200
            game_id = imp.json()["game_ids"][0]

            # Native engine endpoints are rejected cleanly in browser mode
            assert client.post(f"/api/games/{game_id}/analyze").status_code == 400
            assert client.post("/api/analyze/recent", json={"n": 5}).status_code == 400
            assert client.post("/api/eval", json={"fen": chess.STARTING_FEN}).status_code == 400

            detail = client.get(f"/api/games/{game_id}").json()
            moves = sorted(detail["moves"], key=lambda m: m["ply"])
            fens = [moves[0]["fen_before"]] + [m["fen_after"] for m in moves]

            # Build deterministic browser multi-PV payload
            positions_payload = []
            for idx, fen in enumerate(dict.fromkeys(fens)):
                b = chess.Board(fen)
                legal = list(b.legal_moves)
                top_uci = legal[0].uci() if legal else ""
                # Introduce a drop on ply 7 (Ba4) for White to trigger Stage 2 + facts
                cp_val = -280 if idx == 7 else 25
                positions_payload.append(
                    {
                        "fen": fen,
                        "lines": [
                            {
                                "move_uci": top_uci,
                                "cp": cp_val,
                                "mate": None,
                                "pv": [top_uci] if top_uci else [],
                            }
                        ],
                    }
                )

            # Incomplete payload fails with 400
            incomplete = client.post(
                f"/api/games/{game_id}/analysis-upload",
                json={"depth": 10, "positions": positions_payload[:2]},
            )
            assert incomplete.status_code == 400

            # Full payload succeeds, caches positions, and populates Stage 2 + facts + templates
            uploaded = client.post(
                f"/api/games/{game_id}/analysis-upload",
                json={"depth": 10, "positions": positions_payload},
            )
            assert uploaded.status_code == 200
            body = uploaded.json()
            assert body["analysis_status"] == "done"
            assert body["depth"] == 10
            assert body["positions_cached"] >= len(positions_payload)

            after_detail = client.get(f"/api/games/{game_id}").json()
            assert after_detail["analysis_status"] == "done"
            assert after_detail["accuracy_me"] is not None
            assert all(m["template_text"] for m in after_detail["moves"])
            assert after_detail["moves"][6]["classification"] in ("mistake", "blunder", "inaccuracy")

            # Verify drills generate & answer works in browser mode using uploaded precomputed evals
            gen = client.post("/api/drills/generate")
            assert gen.status_code == 200
            if gen.json()["total_drills"] > 0:
                nxt = client.get("/api/drills/next").json()
                drill = nxt["drill"]
                db_board = chess.Board(drill["fen"])
                legal_uci = next(iter(db_board.legal_moves)).uci()
                b_after = db_board.copy()
                b_after.push(chess.Move.from_uci(legal_uci))
                best_board = db_board.copy()
                # Check best move from game move 7
                game_best_uci = after_detail["moves"][drill["ply"] - 1]["best_uci"]
                evals_bundle = [
                    {
                        "fen": b_after.fen(),
                        "depth": 12,
                        "lines": [{"move_uci": "", "cp": 20, "mate": None, "pv": []}],
                    }
                ]
                if game_best_uci:
                    best_b = db_board.copy()
                    best_b.push(chess.Move.from_uci(game_best_uci))
                    evals_bundle.append(
                        {
                            "fen": best_b.fen(),
                            "depth": 12,
                            "lines": [{"move_uci": "", "cp": 20, "mate": None, "pv": []}],
                        }
                    )
                ans = client.post(
                    f"/api/drills/{drill['id']}/answer",
                    json={"move_uci": legal_uci, "time_ms": 2000, "evaluations": evals_bundle},
                )
                assert ans.status_code == 200
                assert ans.json()["accepted"] is True
    finally:
        reset_engine_cache()
