"""Per-game and cross-game clock and time-trouble analytics."""

from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.analysis.facts import compute_clock_bucket
from app.db.models import Game, Move

CLOCK_BUCKETS: tuple[str, ...] = (">40%", "20-40%", "10-20%", "<10%")
PHASES: tuple[str, ...] = ("opening", "middlegame", "endgame")
MIN_GAMES_FOR_CLOCK_STATS = 3


def _resolve_move_time_spent(
    move: Move,
    prev_clock_ms: int | None,
    inc_ms: int,
) -> int | None:
    if move.time_spent_ms is not None:
        return move.time_spent_ms
    if move.clock_remaining_ms is not None and prev_clock_ms is not None:
        return max(0, prev_clock_ms - move.clock_remaining_ms + inc_ms)
    return None


def compute_game_clock_analytics(game: Game) -> dict[str, Any]:
    """Compute per-ply clocks, time spent, threshold plies, and phase averages for one game."""
    moves = sorted(game.moves, key=lambda m: m.ply)
    base_ms = (
        game.base_seconds * 1000
        if game.base_seconds is not None and game.base_seconds > 0
        else None
    )
    inc_ms = (game.increment or 0) * 1000

    prev_clock: dict[str, int | None] = {
        "white": base_ms,
        "black": base_ms,
    }
    cur_clock: dict[str, int | None] = {
        "white": base_ms,
        "black": base_ms,
    }

    series: list[dict[str, Any]] = []
    if base_ms is not None:
        series.append(
            {
                "ply": 0,
                "color": None,
                "san": None,
                "phase": "opening",
                "clock_remaining_ms": base_ms,
                "time_spent_ms": None,
                "white_remaining_ms": base_ms,
                "black_remaining_ms": base_ms,
            }
        )

    first_below_20_ply: int | None = None
    first_below_10_ply: int | None = None
    spent_over_15pct_in_opening = False
    slow_opening_plies: list[int] = []

    my_phase_times: dict[str, list[int]] = defaultdict(list)
    opp_phase_times: dict[str, list[int]] = defaultdict(list)
    my_all_times: list[int] = []
    opp_all_times: list[int] = []

    for m in moves:
        spent_ms = _resolve_move_time_spent(m, prev_clock[m.color], inc_ms)
        if m.clock_remaining_ms is not None:
            prev_clock[m.color] = m.clock_remaining_ms
            cur_clock[m.color] = m.clock_remaining_ms

        series.append(
            {
                "ply": m.ply,
                "color": m.color,
                "san": m.san,
                "phase": m.phase,
                "clock_remaining_ms": m.clock_remaining_ms,
                "time_spent_ms": spent_ms,
                "white_remaining_ms": cur_clock["white"],
                "black_remaining_ms": cur_clock["black"],
            }
        )

        is_mine = game.my_color is not None and m.color == game.my_color
        is_opp = game.my_color is not None and m.color != game.my_color
        phase_key = m.phase or ("opening" if m.ply <= 20 else "middlegame")

        if spent_ms is not None:
            if is_mine:
                my_phase_times[phase_key].append(spent_ms)
                my_all_times.append(spent_ms)
            elif is_opp:
                opp_phase_times[phase_key].append(spent_ms)
                opp_all_times.append(spent_ms)

        if is_mine and base_ms is not None:
            if m.clock_remaining_ms is not None:
                if first_below_20_ply is None and m.clock_remaining_ms < 0.20 * base_ms:
                    first_below_20_ply = m.ply
                if first_below_10_ply is None and m.clock_remaining_ms < 0.10 * base_ms:
                    first_below_10_ply = m.ply
            if (
                spent_ms is not None
                and phase_key == "opening"
                and spent_ms > 0.15 * base_ms
            ):
                spent_over_15pct_in_opening = True
                slow_opening_plies.append(m.ply)

    def _avg_map(source: dict[str, list[int]]) -> dict[str, float | None]:
        return {
            p: (round(sum(source[p]) / len(source[p]), 1) if source[p] else None)
            for p in PHASES
        }

    has_clock_data = any(m.clock_remaining_ms is not None for m in moves)
    return {
        "has_clock_data": has_clock_data,
        "base_seconds": game.base_seconds,
        "increment": game.increment,
        "first_below_20_ply": first_below_20_ply,
        "first_below_10_ply": first_below_10_ply,
        "spent_over_15pct_in_opening": spent_over_15pct_in_opening,
        "slow_opening_plies": slow_opening_plies,
        "my_avg_time_ms": (
            round(sum(my_all_times) / len(my_all_times), 1) if my_all_times else None
        ),
        "opp_avg_time_ms": (
            round(sum(opp_all_times) / len(opp_all_times), 1) if opp_all_times else None
        ),
        "my_avg_time_by_phase_ms": _avg_map(my_phase_times),
        "opp_avg_time_by_phase_ms": _avg_map(opp_phase_times),
        "series": series,
    }


def _lost_on_time(game: Game) -> bool:
    return (
        game.result == "loss"
        and bool(game.termination)
        and "time" in (game.termination or "").lower()
    )


def _build_findings(
    *,
    included_games: int,
    bucket_rows: list[dict[str, Any]],
    phase_rows: list[dict[str, Any]],
    error_share: dict[str, Any],
    time_trouble_games: int,
    time_trouble_and_lost_on_time_games: int,
    my_avg_ms: float | None,
    opp_avg_ms: float | None,
    slow_opening_games: int,
) -> list[str]:
    if included_games < MIN_GAMES_FOR_CLOCK_STATS:
        return []

    candidates: list[str] = []

    by_bucket = {row["bucket"]: row for row in bucket_rows}
    low_b = by_bucket["<10%"]
    high_b = by_bucket[">40%"]
    if low_b["moves"] >= 3 and high_b["moves"] >= 3:
        candidates.append(
            f"Your mistake and blunder rate is {low_b['error_rate_pct']:.1f}% under 10% clock, "
            f"compared with {high_b['error_rate_pct']:.1f}% above 40% clock."
        )
    elif error_share["errors_total"] > 0:
        candidates.append(
            f"{error_share['share_pct']:.1f}% of your mistakes and blunders occurred with under 10% clock remaining "
            f"({error_share['errors_under_10pct']} of {error_share['errors_total']})."
        )

    if time_trouble_and_lost_on_time_games > 0:
        candidates.append(
            f"You dropped below 10% clock in {time_trouble_games} of {included_games} games and lost on time in {time_trouble_and_lost_on_time_games}."
        )
    elif time_trouble_games > 0:
        candidates.append(
            f"You entered severe time trouble (under 10% clock) in {time_trouble_games} of {included_games} analyzed games."
        )
    elif slow_opening_games > 0:
        candidates.append(
            f"You spent more than 15% of base time on a single opening move in {slow_opening_games} of {included_games} games."
        )

    if my_avg_ms is not None and opp_avg_ms is not None and opp_avg_ms > 0:
        diff_s = (my_avg_ms - opp_avg_ms) / 1000.0
        if abs(diff_s) >= 0.4:
            direction = "slower" if diff_s > 0 else "faster"
            candidates.append(
                f"You average {my_avg_ms / 1000:.1f}s per move compared with {opp_avg_ms / 1000:.1f}s for opponents ({abs(diff_s):.1f}s {direction})."
            )
        else:
            candidates.append(
                f"Your average pace ({my_avg_ms / 1000:.1f}s per move) closely matches your opponents ({opp_avg_ms / 1000:.1f}s)."
            )

    if len(candidates) < 3:
        by_phase = {r["phase"]: r for r in phase_rows}
        opening_ms = by_phase["opening"]["my_avg_time_ms"]
        middlegame_ms = by_phase["middlegame"]["my_avg_time_ms"]
        if opening_ms is not None and middlegame_ms is not None:
            candidates.append(
                f"You spend an average of {opening_ms / 1000:.1f}s per opening move and {middlegame_ms / 1000:.1f}s per middlegame move."
            )

    return candidates[:3]


def compute_clock_stats(db: Session, *, last: int = 25) -> dict[str, Any]:
    """Aggregate clock and time-trouble analytics across analyzed games among the last N."""
    recent_games = list(
        db.scalars(
            select(Game)
            .options(selectinload(Game.moves))
            .order_by(Game.played_at.desc().nulls_last(), Game.id.desc())
            .limit(last)
        ).all()
    )

    analyzed_games = [g for g in recent_games if g.analysis_status == "done"]

    bucket_counts: dict[str, dict[str, int]] = {
        b: {"moves": 0, "inaccuracies": 0, "mistakes": 0, "blunders": 0}
        for b in CLOCK_BUCKETS
    }
    phase_my_times: dict[str, list[int]] = defaultdict(list)
    phase_opp_times: dict[str, list[int]] = defaultdict(list)
    my_all_times: list[int] = []
    opp_all_times: list[int] = []

    included_games = 0
    total_errors = 0
    errors_under_10pct = 0
    time_trouble_games = 0
    lost_on_time_games = 0
    time_trouble_and_lost_on_time_games = 0
    slow_opening_games = 0

    for game in analyzed_games:
        if game.my_color is None or not game.base_seconds or game.base_seconds <= 0:
            continue
        moves = sorted(game.moves, key=lambda m: m.ply)
        my_timed_moves = [
            m for m in moves if m.color == game.my_color and m.clock_remaining_ms is not None
        ]
        if not my_timed_moves:
            continue

        included_games += 1
        per_game = compute_game_clock_analytics(game)

        if per_game["first_below_10_ply"] is not None:
            time_trouble_games += 1
            if _lost_on_time(game):
                time_trouble_and_lost_on_time_games += 1
        if _lost_on_time(game):
            lost_on_time_games += 1
        if per_game["spent_over_15pct_in_opening"]:
            slow_opening_games += 1

        prev_clock: dict[str, int | None] = {
            "white": game.base_seconds * 1000,
            "black": game.base_seconds * 1000,
        }
        inc_ms = (game.increment or 0) * 1000

        for m in moves:
            spent_ms = _resolve_move_time_spent(m, prev_clock[m.color], inc_ms)
            if m.clock_remaining_ms is not None:
                prev_clock[m.color] = m.clock_remaining_ms

            phase_key = m.phase or ("opening" if m.ply <= 20 else "middlegame")
            is_mine = m.color == game.my_color

            if is_mine:
                if spent_ms is not None:
                    phase_my_times[phase_key].append(spent_ms)
                    my_all_times.append(spent_ms)

                bucket, under_10 = compute_clock_bucket(m.clock_remaining_ms, game.base_seconds)
                if bucket is not None:
                    bucket_counts[bucket]["moves"] += 1
                    if m.classification == "inaccuracy":
                        bucket_counts[bucket]["inaccuracies"] += 1
                    elif m.classification == "mistake":
                        bucket_counts[bucket]["mistakes"] += 1
                    elif m.classification == "blunder":
                        bucket_counts[bucket]["blunders"] += 1

                if m.classification in ("mistake", "blunder"):
                    total_errors += 1
                    if under_10:
                        errors_under_10pct += 1
            else:
                if spent_ms is not None:
                    phase_opp_times[phase_key].append(spent_ms)
                    opp_all_times.append(spent_ms)

    bucket_rows: list[dict[str, Any]] = []
    for b in CLOCK_BUCKETS:
        c = bucket_counts[b]
        errors = c["mistakes"] + c["blunders"]
        rate = round((errors / c["moves"]) * 100.0, 1) if c["moves"] > 0 else 0.0
        bucket_rows.append(
            {
                "bucket": b,
                "moves": c["moves"],
                "inaccuracies": c["inaccuracies"],
                "mistakes": c["mistakes"],
                "blunders": c["blunders"],
                "errors": errors,
                "error_rate_pct": rate,
            }
        )

    phase_rows: list[dict[str, Any]] = []
    for p in PHASES:
        my_list = phase_my_times[p]
        opp_list = phase_opp_times[p]
        phase_rows.append(
            {
                "phase": p,
                "my_moves": len(my_list),
                "my_avg_time_ms": round(sum(my_list) / len(my_list), 1) if my_list else None,
                "opp_moves": len(opp_list),
                "opp_avg_time_ms": round(sum(opp_list) / len(opp_list), 1) if opp_list else None,
            }
        )

    my_avg_ms = round(sum(my_all_times) / len(my_all_times), 1) if my_all_times else None
    opp_avg_ms = round(sum(opp_all_times) / len(opp_all_times), 1) if opp_all_times else None
    ratio = (
        round(my_avg_ms / opp_avg_ms, 2)
        if my_avg_ms is not None and opp_avg_ms is not None and opp_avg_ms > 0
        else None
    )

    error_share = {
        "errors_total": total_errors,
        "errors_under_10pct": errors_under_10pct,
        "share_pct": round((errors_under_10pct / total_errors) * 100.0, 1)
        if total_errors > 0
        else 0.0,
    }

    findings = _build_findings(
        included_games=included_games,
        bucket_rows=bucket_rows,
        phase_rows=phase_rows,
        error_share=error_share,
        time_trouble_games=time_trouble_games,
        time_trouble_and_lost_on_time_games=time_trouble_and_lost_on_time_games,
        my_avg_ms=my_avg_ms,
        opp_avg_ms=opp_avg_ms,
        slow_opening_games=slow_opening_games,
    )

    return {
        "coverage": {
            "requested_last": last,
            "recent_games_found": len(recent_games),
            "analyzed_games": len(analyzed_games),
            "included_games": included_games,
            "min_games_recommended": MIN_GAMES_FOR_CLOCK_STATS,
        },
        "buckets": bucket_rows,
        "by_phase": phase_rows,
        "error_share_under_10pct": error_share,
        "time_trouble_games": time_trouble_games,
        "lost_on_time_games": lost_on_time_games,
        "time_trouble_and_lost_on_time_games": time_trouble_and_lost_on_time_games,
        "slow_opening_games": slow_opening_games,
        "time_usage_vs_opponent": {
            "my_avg_time_ms": my_avg_ms,
            "opp_avg_time_ms": opp_avg_ms,
            "ratio": ratio,
        },
        "findings": findings,
    }
