"""Tests for the Chess.com public API fetcher (mocked HTTP, zero network)."""

import json

import httpx
import pytest

from app.fetcher.chesscom import (
    ChessComFetcher,
    ChessComRateLimitError,
    ChessComUserNotFoundError,
)


def _sample_pgn(white: str, black: str, plies: int = 10, url: str = "") -> str:
    moves = [
        "1. e4 e5",
        "2. Nf3 Nc6",
        "3. Bb5 a6",
        "4. Ba4 Nf6",
        "5. O-O Be7",
        "6. Re1 b5",
    ]
    # Each pair is 2 plies; slice to requested ply count.
    tokens = []
    half_moves = [
        "e4",
        "e5",
        "Nf3",
        "Nc6",
        "Bb5",
        "a6",
        "Ba4",
        "Nf6",
        "O-O",
        "Be7",
        "Re1",
        "b5",
    ]
    for i in range(plies):
        if i % 2 == 0:
            tokens.append(f"{i // 2 + 1}. {half_moves[i]}")
        else:
            tokens.append(half_moves[i])
    movetext = " ".join(tokens) + " 1-0"
    _ = moves
    return (
        f'[Event "Live Chess"]\n'
        f'[Site "Chess.com"]\n'
        f'[Date "2026.12.01"]\n'
        f'[White "{white}"]\n'
        f'[Black "{black}"]\n'
        f'[Result "1-0"]\n'
        f'[TimeControl "180+2"]\n'
        f'[Link "{url}"]\n\n'
        f"{movetext}\n"
    )


def test_fetcher_sends_user_agent_retries_429_and_filters_games() -> None:
    """Verify User-Agent, 429 retry, chess960 skip, short game skip, and month ordering."""
    calls: list[tuple[str, str]] = []
    sleep_delays: list[float] = []
    feb_attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal feb_attempts
        calls.append((str(request.url), request.headers.get("User-Agent", "")))

        if request.url.path == "/pub/player/morphyfan/games/archives":
            return httpx.Response(
                200,
                json={
                    "archives": [
                        "https://api.chess.com/pub/player/morphyfan/games/2026/01",
                        "https://api.chess.com/pub/player/morphyfan/games/2026/02",
                    ]
                },
            )

        if request.url.path == "/pub/player/morphyfan/games/2026/02":
            feb_attempts += 1
            if feb_attempts == 1:
                return httpx.Response(429, headers={"Retry-After": "1"})
            return httpx.Response(
                200,
                json={
                    "games": [
                        # Older qualifying blitz game
                        {
                            "url": "https://www.chess.com/game/live/100",
                            "rules": "chess",
                            "time_class": "blitz",
                            "time_control": "180+2",
                            "end_time": 1700000100,
                            "rated": True,
                            "white": {"username": "MorphyFan", "rating": 1500},
                            "black": {"username": "Opponent1", "rating": 1490},
                            "pgn": _sample_pgn(
                                "MorphyFan",
                                "Opponent1",
                                plies=10,
                                url="https://www.chess.com/game/live/100",
                            ),
                        },
                        # Chess960 game -> must be skipped
                        {
                            "url": "https://www.chess.com/game/live/101",
                            "rules": "chess960",
                            "time_class": "blitz",
                            "time_control": "180",
                            "end_time": 1700000200,
                            "pgn": _sample_pgn("MorphyFan", "Opponent2", plies=10),
                        },
                        # Short game (< 8 plies) -> must be skipped
                        {
                            "url": "https://www.chess.com/game/live/102",
                            "rules": "chess",
                            "time_class": "blitz",
                            "time_control": "180",
                            "end_time": 1700000300,
                            "pgn": _sample_pgn("MorphyFan", "Opponent3", plies=4),
                        },
                        # Wrong time class -> must be skipped
                        {
                            "url": "https://www.chess.com/game/live/103",
                            "rules": "chess",
                            "time_class": "bullet",
                            "time_control": "60",
                            "end_time": 1700000400,
                            "pgn": _sample_pgn("MorphyFan", "Opponent4", plies=10),
                        },
                        # Newest qualifying blitz game
                        {
                            "url": "https://www.chess.com/game/live/104",
                            "rules": "chess",
                            "time_class": "blitz",
                            "time_control": "180+2",
                            "end_time": 1700000500,
                            "rated": True,
                            "white": {"username": "Opponent5", "rating": 1520},
                            "black": {"username": "MorphyFan", "rating": 1510},
                            "pgn": _sample_pgn(
                                "Opponent5",
                                "MorphyFan",
                                plies=10,
                                url="https://www.chess.com/game/live/104",
                            ),
                        },
                    ]
                },
            )

        if request.url.path == "/pub/player/morphyfan/games/2026/01":
            raise AssertionError(
                "Older month 2026/01 should not be fetched once limit=2 is reached"
            )

        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    with ChessComFetcher(
        user_agent="blunderproof-ci (contact: ci@example.com)",
        transport=transport,
        sleep_fn=sleep_delays.append,
    ) as fetcher:
        res = fetcher.fetch_recent_games("MorphyFan", limit=2, time_class="blitz")

    assert feb_attempts == 2
    assert sleep_delays == [1.0]
    assert res.months_fetched == 1
    assert [g.url for g in res.games] == [
        "https://www.chess.com/game/live/104",
        "https://www.chess.com/game/live/100",
    ]
    assert res.skipped_reasons == {
        "wrong_time_class": 1,
        "too_short": 1,
        "non_standard_rules": 1,
    }
    assert all(ua == "blunderproof-ci (contact: ci@example.com)" for _url, ua in calls)


def test_fetcher_walks_into_older_month_only_when_needed_and_skips_existing() -> None:
    """Walk newest month first, cross into prior month only if under limit, dedupe stored URLs."""
    requested_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_paths.append(request.url.path)
        if request.url.path.endswith("/archives"):
            return httpx.Response(
                200,
                json={
                    "archives": [
                        "https://api.chess.com/pub/player/u/games/2026/01",
                        "https://api.chess.com/pub/player/u/games/2026/02",
                    ]
                },
            )
        if request.url.path.endswith("/2026/02"):
            return httpx.Response(
                200,
                json={
                    "games": [
                        {
                            "url": "https://www.chess.com/game/live/202",
                            "rules": "chess",
                            "time_class": "blitz",
                            "end_time": 200,
                            "pgn": _sample_pgn("u", "opp", plies=10),
                        }
                    ]
                },
            )
        if request.url.path.endswith("/2026/01"):
            return httpx.Response(
                200,
                json={
                    "games": [
                        {
                            "url": "https://www.chess.com/game/live/201",
                            "rules": "chess",
                            "time_class": "blitz",
                            "end_time": 100,
                            "pgn": _sample_pgn("u", "opp", plies=10),
                        }
                    ]
                },
            )
        return httpx.Response(404)

    with ChessComFetcher(
        user_agent="blunderproof-test",
        transport=httpx.MockTransport(handler),
        sleep_fn=lambda _s: None,
    ) as fetcher:
        res = fetcher.fetch_recent_games(
            "u",
            limit=2,
            time_class="blitz",
            existing_external_ids={"https://www.chess.com/game/live/202"},
        )

    assert requested_paths == [
        "/pub/player/u/games/archives",
        "/pub/player/u/games/2026/02",
        "/pub/player/u/games/2026/01",
    ]
    assert res.duplicates == 1
    assert [g.url for g in res.games] == ["https://www.chess.com/game/live/201"]


def test_fetcher_unknown_user_and_exhausted_retries() -> None:
    """Clear error for unknown user (404) and max 4 tries on persistent 429/5xx."""

    def not_found_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"message": "User not found"})

    with ChessComFetcher(
        user_agent="blunderproof-test",
        transport=httpx.MockTransport(not_found_handler),
        sleep_fn=lambda _s: None,
    ) as fetcher:
        with pytest.raises(ChessComUserNotFoundError, match="ghostuser"):
            fetcher.fetch_recent_games("ghostuser")

    attempts = 0
    delays: list[float] = []

    def always_429(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(429, text=json.dumps({"error": "rate limited"}))

    with ChessComFetcher(
        user_agent="blunderproof-test",
        transport=httpx.MockTransport(always_429),
        max_tries=4,
        backoff_base=0.25,
        sleep_fn=delays.append,
    ) as fetcher:
        with pytest.raises(ChessComRateLimitError):
            fetcher.fetch_recent_games("someone")

    assert attempts == 4
    assert delays == [0.25, 0.5, 1.0]
