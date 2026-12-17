"""Tests for per-game and aggregate clock and time-trouble analytics."""

from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.analysis.clock import compute_clock_stats, compute_game_clock_analytics
from app.db.models import Game, Move
from app.fetcher.ingest import ingest_pgn


def _build_synthetic_game(
    db: Session,
    *,
    external_id: str,
    played_at: datetime,
    base_seconds: int = 180,
    increment: int = 2,
    my_color: str = "white",
    result: str = "loss",
    termination: str = "Opponent won on time",
    analysis_status: str = "done",
    move_specs: list[tuple[str, str, int, int, str, str]],
) -> Game:
    """Create a synthetic game with explicit moves, clocks, phases, and classifications."""
    game = Game(
        source="pgn",
        external_id=external_id,
        played_at=played_at,
        time_class="blitz",
        time_control=f"{base_seconds}+{increment}",
        base_seconds=base_seconds,
        increment=increment,
        my_color=my_color,
        my_username="Hero",
        opponent_username="Rival",
        result=result,
        termination=termination,
        pgn="1. e4 e5 *",
        num_plies=len(move_specs),
        analysis_status=analysis_status,
    )
    for idx, (color, san, clock_ms, spent_ms, phase, cls) in enumerate(move_specs, start=1):
        game.moves.append(
            Move(
                ply=idx,
                san=san,
                uci="e2e4",
                fen_before="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
                fen_after="rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
                color=color,
                clock_remaining_ms=clock_ms,
                time_spent_ms=spent_ms,
                phase=phase,
                classification=cls,
            )
        )
    db.add(game)
    db.commit()
    db.refresh(game)
    return game


def test_per_game_clock_analytics_with_180_plus_2_increment(db_session: Session) -> None:
    """Verify increment time spent, threshold plies (<20% / <10%), and >15% opening move."""
    pgn = """
[Event "Live Blitz"]
[Site "Chess.com"]
[Date "2026.12.16"]
[White "Hero"]
[Black "Rival"]
[Result "0-1"]
[TimeControl "180+2"]
[Termination "Rival won on time"]
[Link "https://www.chess.com/game/live/5001"]

1. e4 {[%clk 0:03:00]} 1... e5 {[%clk 0:02:59]}
2. Nf3 {[%clk 0:02:30]} 2... Nc6 {[%clk 0:02:56]}
3. Bb5 {[%clk 0:00:34]} 3... a6 {[%clk 0:02:50]}
4. Ba4 {[%clk 0:00:15]} 4... Nf6 {[%clk 0:02:45]} 0-1
"""
    res = ingest_pgn(db_session, pgn, my_username="Hero")
    assert res.imported == 1
    game = db_session.get(Game, res.game_ids[0])
    assert game is not None

    # Mark phases explicitly as analysis would
    for m in game.moves:
        m.phase = "opening" if m.ply <= 6 else "middlegame"
    db_session.commit()

    analytics = compute_game_clock_analytics(game)
    assert analytics["has_clock_data"] is True
    assert analytics["base_seconds"] == 180
    assert analytics["increment"] == 2

    # Ply 3 (2. Nf3): prev=180s, curr=150s, inc=2s -> spent = 32s (> 15% of 180s = 27s)
    ply3 = next(p for p in analytics["series"] if p["ply"] == 3)
    assert ply3["time_spent_ms"] == 32_000
    assert analytics["spent_over_15pct_in_opening"] is True
    assert 3 in analytics["slow_opening_plies"]

    # 20% of 180s = 36s -> ply 5 has 34_000ms (< 36_000)
    assert analytics["first_below_20_ply"] == 5
    # 10% of 180s = 18s -> ply 7 has 15_000ms (< 18_000)
    assert analytics["first_below_10_ply"] == 7

    # Series starts at ply 0 with both clocks at 180_000ms
    assert analytics["series"][0]["ply"] == 0
    assert analytics["series"][0]["white_remaining_ms"] == 180_000
    assert analytics["series"][0]["black_remaining_ms"] == 180_000
    assert analytics["my_avg_time_by_phase_ms"]["opening"] is not None
    assert analytics["my_avg_time_by_phase_ms"]["middlegame"] == 21_000.0


def test_clock_stats_aggregation_coverage_buckets_and_findings(
    client: TestClient,
    db_session: Session,
) -> None:
    """GET /api/stats/clock computes coverage, bucket rates, time-trouble losses, and findings."""
    # 3 analyzed timed games + 1 unanalyzed game (newest)
    _build_synthetic_game(
        db_session,
        external_id="clock-g1",
        played_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
        result="loss",
        termination="Rival won on time",
        move_specs=[
            ("white", "e4", 170_000, 12_000, "opening", "best"),
            ("black", "e5", 175_000, 7_000, "opening", "best"),
            ("white", "Nf3", 50_000, 30_000, "middlegame", "good"),  # 20-40% (36s..72s)
            ("black", "Nc6", 170_000, 7_000, "middlegame", "best"),
            ("white", "Bc4", 12_000, 40_000, "endgame", "blunder"),  # <10% (<18s)
            ("black", "Bc5", 165_000, 7_000, "endgame", "best"),
        ],
    )
    _build_synthetic_game(
        db_session,
        external_id="clock-g2",
        played_at=datetime(2026, 12, 11, tzinfo=timezone.utc),
        result="win",
        termination="Hero won by checkmate",
        move_specs=[
            ("white", "d4", 160_000, 22_000, "opening", "best"),  # >40%
            ("black", "d5", 174_000, 8_000, "opening", "best"),
            ("white", "c4", 30_000, 15_000, "middlegame", "mistake"),  # 10-20% (18s..36s)
            ("black", "e6", 168_000, 8_000, "middlegame", "best"),
            ("white", "Nc3", 10_000, 22_000, "endgame", "mistake"),  # <10%
            ("black", "Nf6", 162_000, 8_000, "endgame", "best"),
        ],
    )
    _build_synthetic_game(
        db_session,
        external_id="clock-g3",
        played_at=datetime(2026, 12, 12, tzinfo=timezone.utc),
        result="loss",
        termination="Rival won on time",
        move_specs=[
            ("white", "e4", 175_000, 7_000, "opening", "best"),  # >40%
            ("black", "c5", 176_000, 6_000, "opening", "best"),
            ("white", "Nf3", 150_000, 27_000, "opening", "best"),  # >40%
            ("black", "d6", 170_000, 8_000, "opening", "best"),
            ("white", "d4", 15_000, 10_000, "middlegame", "blunder"),  # <10%
            ("black", "cxd4", 164_000, 8_000, "middlegame", "best"),
        ],
    )
    # Unanalyzed game within last=4 -> counted in recent_games_found but not included
    _build_synthetic_game(
        db_session,
        external_id="clock-g4-unanalyzed",
        played_at=datetime(2026, 12, 13, tzinfo=timezone.utc),
        analysis_status="not_analyzed",
        move_specs=[
            ("white", "e4", 175_000, 7_000, "opening", "best"),
        ],
    )

    stats = compute_clock_stats(db_session, last=4)
    assert stats["coverage"]["requested_last"] == 4
    assert stats["coverage"]["recent_games_found"] == 4
    assert stats["coverage"]["analyzed_games"] == 3
    assert stats["coverage"]["included_games"] == 3

    by_bucket = {b["bucket"]: b for b in stats["buckets"]}
    assert by_bucket[">40%"]["moves"] == 4
    assert by_bucket[">40%"]["errors"] == 0
    assert by_bucket[">40%"]["error_rate_pct"] == 0.0

    assert by_bucket["<10%"]["moves"] == 3
    assert by_bucket["<10%"]["errors"] == 3
    assert by_bucket["<10%"]["error_rate_pct"] == 100.0

    assert stats["error_share_under_10pct"] == {
        "errors_total": 4,
        "errors_under_10pct": 3,
        "share_pct": 75.0,
    }
    assert stats["time_trouble_games"] == 3
    assert stats["lost_on_time_games"] == 2
    assert stats["time_trouble_and_lost_on_time_games"] == 2
    assert stats["time_usage_vs_opponent"]["my_avg_time_ms"] > stats["time_usage_vs_opponent"]["opp_avg_time_ms"]
    assert len(stats["findings"]) == 3

    # Also test API endpoint + GameDetail clock_summary via client
    pgn = (
        '[Event "Live"]\n[White "Hero"]\n[Black "Rival"]\n[Result "1-0"]\n'
        '[TimeControl "180+2"]\n[Link "https://www.chess.com/game/live/5555"]\n\n'
        "1. e4 {[%clk 0:03:00]} e5 {[%clk 0:02:58]} 2. Nf3 {[%clk 0:02:57]} Nc6 {[%clk 0:02:55]} 1-0\n"
    )
    imp = client.post("/api/games/import-pgn", json={"pgn": pgn, "my_username": "Hero"})
    gid = imp.json()["game_ids"][0]
    detail = client.get(f"/api/games/{gid}").json()
    assert detail["clock_summary"]["has_clock_data"] is True
    assert len(detail["clock_summary"]["series"]) == 5  # ply 0..4

    resp = client.get("/api/stats/clock?last=10")
    assert resp.status_code == 200
    body = resp.json()
    assert body["coverage"]["included_games"] == 3
    assert len(body["findings"]) == 3


def test_clock_stats_empty_db_returns_zero_coverage(client: TestClient) -> None:
    """GET /api/stats/clock returns clean zero coverage and empty findings on an empty DB."""
    resp = client.get("/api/stats/clock?last=25")
    assert resp.status_code == 200
    body = resp.json()
    assert body["coverage"]["included_games"] == 0
    assert body["coverage"]["min_games_recommended"] == 3
    assert body["findings"] == []
