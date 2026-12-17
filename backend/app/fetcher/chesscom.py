"""Chess.com public API fetcher with newest-first archive traversal and retries."""

from collections.abc import Callable
from dataclasses import dataclass, field
import io
import logging
import time
from typing import Any

import chess.pgn
import httpx

logger = logging.getLogger(__name__)

CHESSCOM_ARCHIVES_URL = "https://api.chess.com/pub/player/{username}/games/archives"


class ChessComError(Exception):
    """Base error raised for Chess.com API failures."""


class ChessComUserNotFoundError(ChessComError):
    """Raised when the Chess.com username does not exist."""


class ChessComRateLimitError(ChessComError):
    """Raised when Chess.com rate limiting persists after all retries."""


@dataclass(slots=True)
class FetchedGame:
    """Raw qualifying game payload fetched from Chess.com."""

    url: str
    pgn: str
    time_class: str | None = None
    time_control: str | None = None
    rated: bool | None = None
    end_time: int | None = None
    white_username: str | None = None
    black_username: str | None = None
    white_rating: int | None = None
    black_rating: int | None = None
    rules: str | None = None


@dataclass(slots=True)
class FetchResult:
    """Result of fetching recent qualifying games from Chess.com."""

    games: list[FetchedGame] = field(default_factory=list)
    duplicates: int = 0
    skipped_reasons: dict[str, int] = field(default_factory=dict)
    months_fetched: int = 0


def _count_pgn_plies(pgn_text: str) -> int:
    """Return the number of mainline plies in a PGN string."""
    game = chess.pgn.read_game(io.StringIO(pgn_text))
    if game is None:
        return 0
    return sum(1 for _ in game.mainline_moves())


class ChessComFetcher:
    """Fetches recent qualifying games from the public Chess.com API."""

    def __init__(
        self,
        user_agent: str,
        *,
        client: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 15.0,
        max_tries: int = 4,
        backoff_base: float = 0.5,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.user_agent = user_agent or "blunderproof"
        self.max_tries = max(1, max_tries)
        self.backoff_base = backoff_base
        self.sleep_fn = sleep_fn
        self._owns_client = client is None
        self._client = client or httpx.Client(
            timeout=timeout,
            transport=transport,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "application/json",
            },
        )

    def close(self) -> None:
        """Close the underlying HTTP client if owned by this fetcher."""
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "ChessComFetcher":
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def _retry_delay(self, attempt: int, response: httpx.Response | None = None) -> float:
        if response is not None and response.status_code == 429:
            retry_after = response.headers.get("Retry-After")
            if retry_after is not None:
                try:
                    return max(0.0, min(float(retry_after), 30.0))
                except ValueError:
                    pass
        return self.backoff_base * (2 ** (attempt - 1))

    def _get_json(self, url: str, *, username: str) -> dict[str, Any]:
        """Perform a GET request with exponential backoff on 429 and 5xx."""
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "application/json",
        }
        last_error: Exception | None = None

        for attempt in range(1, self.max_tries + 1):
            try:
                response = self._client.get(url, headers=headers)
            except httpx.RequestError as exc:
                last_error = exc
                if attempt == self.max_tries:
                    raise ChessComError(
                        f"Network error calling Chess.com ({url}) after {self.max_tries} tries: {exc}"
                    ) from exc
                delay = self._retry_delay(attempt)
                logger.warning(
                    "chess.com request error, retrying",
                    extra={"url": url, "attempt": attempt, "delay_s": delay, "error": str(exc)},
                )
                self.sleep_fn(delay)
                continue

            if response.status_code in (404, 410):
                raise ChessComUserNotFoundError(
                    f"Chess.com user '{username}' was not found (HTTP {response.status_code})."
                )

            if response.status_code == 429 or 500 <= response.status_code < 600:
                if attempt == self.max_tries:
                    if response.status_code == 429:
                        raise ChessComRateLimitError(
                            f"Chess.com rate limited after {self.max_tries} attempts for {url}."
                        )
                    raise ChessComError(
                        f"Chess.com server error HTTP {response.status_code} after {self.max_tries} attempts."
                    )
                delay = self._retry_delay(attempt, response)
                logger.warning(
                    "chess.com transient HTTP error, retrying",
                    extra={
                        "url": url,
                        "status_code": response.status_code,
                        "attempt": attempt,
                        "delay_s": delay,
                    },
                )
                self.sleep_fn(delay)
                continue

            if response.status_code >= 400:
                raise ChessComError(
                    f"Chess.com API returned HTTP {response.status_code} for {url}."
                )

            return response.json()

        raise ChessComError(f"Failed to fetch {url}: {last_error}")

    def fetch_recent_games(
        self,
        username: str,
        *,
        limit: int = 25,
        time_class: str = "blitz",
        min_plies: int = 8,
        existing_external_ids: set[str] | None = None,
    ) -> FetchResult:
        """Fetch up to `limit` newest qualifying games, stopping as soon as reached."""
        clean_username = username.strip()
        if not clean_username:
            raise ChessComError("Chess.com username is not configured.")
        if limit < 1:
            raise ValueError("limit must be at least 1.")

        archives_url = CHESSCOM_ARCHIVES_URL.format(username=clean_username.lower())
        archives_payload = self._get_json(archives_url, username=clean_username)
        archives: list[str] = list(archives_payload.get("archives") or [])

        result = FetchResult()
        known_ids = existing_external_ids or set()
        qualifying_seen = 0

        for archive_url in reversed(archives):
            month_payload = self._get_json(archive_url, username=clean_username)
            result.months_fetched += 1
            raw_games: list[dict[str, Any]] = list(month_payload.get("games") or [])
            # Chess.com returns games oldest-first within a month; walk newest-first.
            raw_games.sort(key=lambda g: int(g.get("end_time") or 0), reverse=True)

            for raw in raw_games:
                rules = str(raw.get("rules") or "chess")
                if rules != "chess":
                    result.skipped_reasons["non_standard_rules"] = (
                        result.skipped_reasons.get("non_standard_rules", 0) + 1
                    )
                    continue

                game_tc = raw.get("time_class")
                if time_class and time_class != "all" and game_tc != time_class:
                    result.skipped_reasons["wrong_time_class"] = (
                        result.skipped_reasons.get("wrong_time_class", 0) + 1
                    )
                    continue

                pgn_text = raw.get("pgn") or ""
                if not pgn_text.strip():
                    result.skipped_reasons["missing_pgn"] = (
                        result.skipped_reasons.get("missing_pgn", 0) + 1
                    )
                    continue

                if _count_pgn_plies(pgn_text) < min_plies:
                    result.skipped_reasons["too_short"] = (
                        result.skipped_reasons.get("too_short", 0) + 1
                    )
                    continue

                qualifying_seen += 1
                game_url = str(raw.get("url") or "").strip()
                if not game_url:
                    game_url = (
                        f"chesscom:{clean_username.lower()}:{raw.get('uuid') or raw.get('end_time') or qualifying_seen}"
                    )

                if game_url in known_ids:
                    result.duplicates += 1
                else:
                    white_info = raw.get("white") or {}
                    black_info = raw.get("black") or {}
                    result.games.append(
                        FetchedGame(
                            url=game_url,
                            pgn=pgn_text,
                            time_class=game_tc,
                            time_control=raw.get("time_control"),
                            rated=raw.get("rated"),
                            end_time=raw.get("end_time"),
                            white_username=white_info.get("username"),
                            black_username=black_info.get("username"),
                            white_rating=white_info.get("rating"),
                            black_rating=black_info.get("rating"),
                            rules=rules,
                        )
                    )

                if qualifying_seen >= limit:
                    break

            if qualifying_seen >= limit:
                break

        logger.info(
            "chess.com fetch finished",
            extra={
                "username": clean_username,
                "months_fetched": result.months_fetched,
                "qualifying_seen": qualifying_seen,
                "returned": len(result.games),
                "duplicates": result.duplicates,
                "skipped_reasons": result.skipped_reasons,
            },
        )
        return result
