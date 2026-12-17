"""Shared PGN parsing and database ingestion used by Chess.com sync and PGN import."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import io
import logging
import re
from urllib.parse import unquote, urlparse

import chess
import chess.pgn
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Game, Move
from app.fetcher.chesscom import FetchedGame

logger = logging.getLogger(__name__)

_CLK_RE = re.compile(r"\[%clk\s+(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)\]")


@dataclass(slots=True)
class IngestResult:
    """Counts and IDs produced by an ingestion run."""

    imported: int = 0
    duplicates: int = 0
    skipped: int = 0
    skipped_reasons: dict[str, int] = field(default_factory=dict)
    game_ids: list[int] = field(default_factory=list)

    def add_skip(self, reason: str) -> None:
        """Record a skipped game under a reason key."""
        self.skipped += 1
        self.skipped_reasons[reason] = self.skipped_reasons.get(reason, 0) + 1


def parse_time_control(time_control: str | None) -> tuple[int | None, int | None]:
    """Parse TimeControl strings like '300' or '180+2' into (base_seconds, increment)."""
    if not time_control:
        return None, None
    tc = time_control.strip()
    if tc in ("-", "?"):
        return None, None
    if "/" in tc:
        # Correspondence/daily controls like '1/86400'
        return None, None
    if "+" in tc:
        base_str, inc_str = tc.split("+", 1)
        if base_str.isdigit() and inc_str.isdigit():
            return int(base_str), int(inc_str)
        return None, None
    if tc.isdigit():
        return int(tc), 0
    return None, None


def infer_time_class(
    base_seconds: int | None,
    increment: int | None,
    time_control: str | None,
) -> str | None:
    """Infer Chess.com-style time class when not explicitly supplied."""
    if time_control and "/" in time_control:
        return "daily"
    if base_seconds is None:
        return None
    estimated = base_seconds + 40 * (increment or 0)
    if estimated < 180:
        return "bullet"
    if estimated < 600:
        return "blitz"
    return "rapid"


def _parse_int(value: str | int | None) -> int | None:
    if value is None:
        return None
    if isinstance(value, int):
        return value
    s = str(value).strip()
    if s.isdigit():
        return int(s)
    return None


def extract_opening_name(headers: chess.pgn.Headers) -> str | None:
    """Extract opening name from Opening header or Chess.com ECOUrl header."""
    opening = (headers.get("Opening") or "").strip()
    if opening and opening != "?":
        return opening

    eco_url = (headers.get("ECOUrl") or "").strip()
    if eco_url:
        path = urlparse(eco_url).path
        marker = "/openings/"
        if marker in path:
            slug = path.split(marker, 1)[1].strip("/")
        else:
            slug = path.rsplit("/", 1)[-1]
        if slug:
            return unquote(slug).replace("-", " ").strip()
    return None


def parse_played_at(
    headers: chess.pgn.Headers,
    *,
    end_time: int | None = None,
) -> datetime | None:
    """Parse game timestamp from Chess.com end_time or PGN date/time headers."""
    if end_time is not None:
        return datetime.fromtimestamp(end_time, tz=timezone.utc)

    date_str = (headers.get("UTCDate") or headers.get("Date") or "").strip()
    if not date_str or "?" in date_str:
        return None
    time_str = (headers.get("UTCTime") or headers.get("Time") or "00:00:00").strip()
    if "?" in time_str:
        time_str = "00:00:00"

    for fmt in ("%Y.%m.%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(f"{date_str} {time_str}", fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def parse_clock_remaining_ms(node: chess.pgn.ChildNode) -> int | None:
    """Extract remaining clock in milliseconds from a PGN node's [%clk] comment."""
    clk = node.clock()
    if clk is not None:
        return round(clk * 1000)

    comments_list = getattr(node, "comments", None)
    if comments_list:
        comment_text = " ".join(str(c) for c in comments_list)
    else:
        comment_text = str(getattr(node, "comment", "") or "")

    match = _CLK_RE.search(comment_text)
    if not match:
        return None
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2))
    seconds = float(match.group(3))
    total_seconds = hours * 3600 + minutes * 60 + seconds
    return round(total_seconds * 1000)


def _compute_external_id(
    headers: chess.pgn.Headers,
    uci_moves: list[str],
    explicit_url: str | None = None,
) -> str:
    if explicit_url and explicit_url.strip():
        return explicit_url.strip()

    for key in ("Link", "Site"):
        val = (headers.get(key) or "").strip()
        if val.startswith(("http://", "https://")):
            return val

    fingerprint = "|".join(
        [
            (headers.get("Event") or "").strip().lower(),
            (headers.get("Date") or "").strip(),
            (headers.get("White") or "").strip().lower(),
            (headers.get("Black") or "").strip().lower(),
            (headers.get("Result") or "").strip(),
            " ".join(uci_moves),
        ]
    )
    digest = hashlib.sha256(fingerprint.encode("utf-8")).hexdigest()
    return f"pgn:{digest}"


def _resolve_perspective(
    *,
    white_name: str | None,
    black_name: str | None,
    white_rating: int | None,
    black_rating: int | None,
    pgn_result: str | None,
    my_username: str,
) -> tuple[str | None, str | None, str | None, int | None, int | None, str | None]:
    """Determine my_color, usernames, ratings, and result from my perspective."""
    target = my_username.strip().lower()
    my_color: str | None = None
    my_user: str | None = None
    opp_user: str | None = None
    my_rating: int | None = None
    opp_rating: int | None = None

    if target:
        if white_name and white_name.strip().lower() == target:
            my_color = "white"
            my_user = white_name.strip()
            opp_user = black_name.strip() if black_name else None
            my_rating = white_rating
            opp_rating = black_rating
        elif black_name and black_name.strip().lower() == target:
            my_color = "black"
            my_user = black_name.strip()
            opp_user = white_name.strip() if white_name else None
            my_rating = black_rating
            opp_rating = white_rating

    result_for_me: str | None = None
    if pgn_result == "1/2-1/2":
        result_for_me = "draw"
    elif pgn_result == "1-0" and my_color is not None:
        result_for_me = "win" if my_color == "white" else "loss"
    elif pgn_result == "0-1" and my_color is not None:
        result_for_me = "win" if my_color == "black" else "loss"

    return my_color, my_user, opp_user, my_rating, opp_rating, result_for_me


def _ingest_parsed_game(
    db: Session,
    parsed_game: chess.pgn.Game,
    *,
    source: str,
    my_username: str,
    metadata: FetchedGame | None,
    min_plies: int,
    result_tracker: IngestResult,
) -> None:
    headers = parsed_game.headers

    variant = (headers.get("Variant") or "").strip().lower()
    if variant and variant not in ("standard", "chess"):
        result_tracker.add_skip("non_standard_variant")
        return

    # Walk mainline once to build move dicts and UCI list.
    board = parsed_game.board()
    uci_moves: list[str] = []
    move_nodes: list[tuple[int, str, str, str, str, str, int | None]] = []

    ply = 0
    for node in parsed_game.mainline():
        move = node.move
        if move is None:
            continue
        ply += 1
        color = "white" if board.turn == chess.WHITE else "black"
        fen_before = board.fen()
        san = board.san(move)
        uci = move.uci()
        board.push(move)
        fen_after = board.fen()
        clock_ms = parse_clock_remaining_ms(node)

        uci_moves.append(uci)
        move_nodes.append((ply, san, uci, fen_before, fen_after, color, clock_ms))

    if ply == 0:
        result_tracker.add_skip("empty_game")
        return
    if ply < min_plies:
        result_tracker.add_skip("too_short")
        return

    explicit_url = metadata.url if metadata else None
    external_id = _compute_external_id(headers, uci_moves, explicit_url=explicit_url)

    existing_id = db.scalar(select(Game.id).where(Game.external_id == external_id))
    if existing_id is not None:
        result_tracker.duplicates += 1
        return

    time_control = (
        metadata.time_control if metadata and metadata.time_control else headers.get("TimeControl")
    )
    base_seconds, increment = parse_time_control(time_control)
    time_class = (
        metadata.time_class
        if metadata and metadata.time_class
        else infer_time_class(base_seconds, increment, time_control)
    )

    white_name = (
        metadata.white_username if metadata and metadata.white_username else headers.get("White")
    )
    black_name = (
        metadata.black_username if metadata and metadata.black_username else headers.get("Black")
    )
    white_rating = (
        metadata.white_rating
        if metadata and metadata.white_rating is not None
        else _parse_int(headers.get("WhiteElo"))
    )
    black_rating = (
        metadata.black_rating
        if metadata and metadata.black_rating is not None
        else _parse_int(headers.get("BlackElo"))
    )
    pgn_result = headers.get("Result")

    my_color, my_user, opp_user, my_rating, opp_rating, result_for_me = _resolve_perspective(
        white_name=white_name,
        black_name=black_name,
        white_rating=white_rating,
        black_rating=black_rating,
        pgn_result=pgn_result,
        my_username=my_username,
    )

    eco_raw = (headers.get("ECO") or "").strip()
    eco = eco_raw if eco_raw and eco_raw != "?" else None
    opening_name = extract_opening_name(headers)
    termination_raw = (headers.get("Termination") or "").strip()
    termination = termination_raw if termination_raw and termination_raw != "?" else None
    played_at = parse_played_at(headers, end_time=metadata.end_time if metadata else None)

    exporter = chess.pgn.StringExporter(headers=True, variations=True, comments=True)
    normalized_pgn = (metadata.pgn if metadata else parsed_game.accept(exporter)).strip()

    game_url = explicit_url or (
        external_id if external_id.startswith(("http://", "https://")) else None
    )

    game_row = Game(
        source=source,
        external_id=external_id,
        url=game_url,
        played_at=played_at,
        time_class=time_class,
        time_control=time_control,
        base_seconds=base_seconds,
        increment=increment,
        rated=metadata.rated if metadata else None,
        my_color=my_color,
        my_username=my_user,
        opponent_username=opp_user,
        my_rating=my_rating,
        opponent_rating=opp_rating,
        result=result_for_me,
        termination=termination,
        eco=eco,
        opening_name=opening_name,
        pgn=normalized_pgn,
        num_plies=ply,
        analysis_status="not_analyzed",
    )

    # Compute per-move time_spent_ms: previous own clock - current clock + increment.
    inc_ms = (increment or 0) * 1000
    prev_clock_ms: dict[str, int | None] = {
        "white": base_seconds * 1000 if base_seconds is not None else None,
        "black": base_seconds * 1000 if base_seconds is not None else None,
    }

    for move_ply, san, uci, fen_before, fen_after, color, clock_ms in move_nodes:
        time_spent_ms: int | None = None
        if clock_ms is not None:
            prior = prev_clock_ms[color]
            if prior is not None:
                time_spent_ms = max(0, prior - clock_ms + inc_ms)
            prev_clock_ms[color] = clock_ms

        game_row.moves.append(
            Move(
                ply=move_ply,
                san=san,
                uci=uci,
                fen_before=fen_before,
                fen_after=fen_after,
                color=color,
                clock_remaining_ms=clock_ms,
                time_spent_ms=time_spent_ms,
            )
        )

    try:
        with db.begin_nested():
            db.add(game_row)
            db.flush()
    except IntegrityError:
        result_tracker.duplicates += 1
        return

    result_tracker.imported += 1
    result_tracker.game_ids.append(game_row.id)


def ingest_pgn(
    db: Session,
    pgn_text: str,
    *,
    my_username: str = "",
    source: str = "pgn",
    min_plies: int = 1,
) -> IngestResult:
    """Parse single- or multi-game PGN text and insert non-duplicate games and moves."""
    tracker = IngestResult()
    if not pgn_text or not pgn_text.strip():
        return tracker

    stream = io.StringIO(pgn_text)
    while True:
        parsed_game = chess.pgn.read_game(stream)
        if parsed_game is None:
            break
        _ingest_parsed_game(
            db,
            parsed_game,
            source=source,
            my_username=my_username,
            metadata=None,
            min_plies=min_plies,
            result_tracker=tracker,
        )

    db.commit()
    logger.info(
        "pgn ingestion completed",
        extra={
            "source": source,
            "imported": tracker.imported,
            "duplicates": tracker.duplicates,
            "skipped": tracker.skipped,
            "skipped_reasons": tracker.skipped_reasons,
        },
    )
    return tracker


def ingest_chesscom_games(
    db: Session,
    fetched_games: list[FetchedGame],
    *,
    my_username: str,
    min_plies: int = 8,
    pre_duplicates: int = 0,
    pre_skipped_reasons: dict[str, int] | None = None,
) -> IngestResult:
    """Ingest games returned by ChessComFetcher and merge fetch-level skip/dupe counts."""
    tracker = IngestResult(duplicates=pre_duplicates)
    if pre_skipped_reasons:
        for reason, count in pre_skipped_reasons.items():
            tracker.skipped += count
            tracker.skipped_reasons[reason] = tracker.skipped_reasons.get(reason, 0) + count

    for item in fetched_games:
        parsed_game = chess.pgn.read_game(io.StringIO(item.pgn))
        if parsed_game is None:
            tracker.add_skip("invalid_pgn")
            continue
        _ingest_parsed_game(
            db,
            parsed_game,
            source="chesscom",
            my_username=my_username,
            metadata=item,
            min_plies=min_plies,
            result_tracker=tracker,
        )

    db.commit()
    logger.info(
        "chess.com ingestion completed",
        extra={
            "imported": tracker.imported,
            "duplicates": tracker.duplicates,
            "skipped": tracker.skipped,
            "skipped_reasons": tracker.skipped_reasons,
        },
    )
    return tracker
