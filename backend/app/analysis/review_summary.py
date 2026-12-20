"""Pure computation of Chess.com-style Game Review summary and key moments."""

from __future__ import annotations

import json
from typing import Any

from app.db.models import Game, Move

KEY_SWING_THRESHOLD_WIN_PCT = 15.0
CLASSIFICATION_KEYS = (
    "book",
    "best",
    "excellent",
    "good",
    "inaccuracy",
    "mistake",
    "blunder",
)


def _mean_accuracy(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 2)


def _player_stats(
    moves: list[Move],
    color: str,
    username: str | None,
    rating: int | None,
    stored_acc: float | None,
) -> dict[str, Any]:
    side_moves = [m for m in moves if m.color == color]
    counts: dict[str, int] = {key: 0 for key in CLASSIFICATION_KEYS}
    counts["missed_win"] = 0
    counts["great"] = 0
    counts["brilliant"] = 0

    all_acc: list[float] = []
    phase_acc_raw: dict[str, list[float]] = {
        "opening": [],
        "middlegame": [],
        "endgame": [],
    }

    for mv in side_moves:
        if mv.classification in counts:
            counts[mv.classification] += 1
        elif mv.is_book:
            counts["book"] += 1
        if mv.missed_win:
            counts["missed_win"] += 1
        if mv.highlight == "great":
            counts["great"] += 1
        elif mv.highlight == "brilliant":
            counts["brilliant"] += 1

        if not mv.is_book and mv.accuracy is not None:
            all_acc.append(float(mv.accuracy))
            if mv.phase in phase_acc_raw:
                phase_acc_raw[mv.phase].append(float(mv.accuracy))

    computed_acc = stored_acc if stored_acc is not None else _mean_accuracy(all_acc)

    return {
        "color": color,
        "username": username,
        "rating": rating,
        "accuracy": round(float(computed_acc), 2) if computed_acc is not None else None,
        "counts": counts,
        "phase_accuracy": {phase: _mean_accuracy(vals) for phase, vals in phase_acc_raw.items()},
        "total_moves": len(side_moves),
    }


def _move_win_pct_swing_white(mv: Move) -> float | None:
    """Return win% change from White's perspective (after - before)."""
    if mv.win_pct_before is None or mv.win_pct_after is None:
        return None
    if mv.color == "white":
        return mv.win_pct_after - mv.win_pct_before
    # Black's win% is inverted relative to White's.
    return (100.0 - mv.win_pct_after) - (100.0 - mv.win_pct_before)


def _format_move_label(mv: Move) -> str:
    move_num = (mv.ply + 1) // 2
    prefix = f"{move_num}." if mv.color == "white" else f"{move_num}..."
    return f"{prefix} {mv.san}"


def compute_review_summary(game: Game) -> dict[str, Any]:
    """Build pure summary metrics, biggest swings, and key moments from stored moves."""
    moves = sorted(game.moves, key=lambda m: m.ply)
    my_color = game.my_color or "white"
    opp_color = "black" if my_color == "white" else "white"

    my_stats = _player_stats(
        moves,
        my_color,
        game.my_username,
        game.my_rating,
        game.accuracy_me if game.my_color else None,
    )
    opp_stats = _player_stats(
        moves,
        opp_color,
        game.opponent_username,
        game.opponent_rating,
        game.accuracy_opp if game.my_color else None,
    )

    # Last book ply
    book_plies = [m.ply for m in moves if m.is_book or m.classification == "book"]
    book_ended_ply = max(book_plies) if book_plies else None

    # Swings (top 5 by absolute win% delta)
    swing_candidates: list[dict[str, Any]] = []
    for mv in moves:
        delta_white = _move_win_pct_swing_white(mv)
        if delta_white is None:
            continue
        swing_candidates.append(
            {
                "ply": mv.ply,
                "move_number": (mv.ply + 1) // 2,
                "color": mv.color,
                "is_mine": mv.color == my_color,
                "san": mv.san,
                "label": _format_move_label(mv),
                "classification": mv.classification,
                "highlight": mv.highlight,
                "win_pct_delta_white": round(delta_white, 1),
                "abs_swing": round(abs(delta_white), 1),
                "eval_before_cp": mv.eval_before_cp,
                "eval_after_cp": mv.eval_after_cp,
                "mate_before": mv.mate_before,
                "mate_after": mv.mate_after,
            }
        )

    biggest_swings = sorted(
        swing_candidates,
        key=lambda s: (-s["abs_swing"], s["ply"]),
    )[:5]

    # Key moments:
    # 1. My mistakes, blunders, and missed wins
    # 2. Opponent blunders I did not punish (my reply was inaccuracy or worse / missed win)
    # 3. Any move with abs(win% swing) >= 15.0
    key_moments: list[dict[str, Any]] = []
    for idx, mv in enumerate(moves):
        is_mine = mv.color == my_color
        reasons: list[str] = []

        if is_mine:
            if mv.classification == "blunder":
                reasons.append("blunder")
            elif mv.classification == "mistake":
                reasons.append("mistake")
            if mv.missed_win:
                reasons.append("missed_win")
        else:
            if mv.classification == "blunder":
                next_mv = moves[idx + 1] if idx + 1 < len(moves) else None
                did_not_punish = bool(
                    next_mv is not None
                    and next_mv.color == my_color
                    and (
                        next_mv.classification in ("inaccuracy", "mistake", "blunder")
                        or next_mv.missed_win
                    )
                )
                if did_not_punish:
                    reasons.append("unpunished_blunder")

        delta_white = _move_win_pct_swing_white(mv)
        abs_swing = round(abs(delta_white), 1) if delta_white is not None else 0.0
        if abs_swing >= KEY_SWING_THRESHOLD_WIN_PCT:
            reasons.append("big_swing")

        if not reasons:
            continue

        key_moments.append(
            {
                "ply": mv.ply,
                "move_number": (mv.ply + 1) // 2,
                "color": mv.color,
                "owner": "mine" if is_mine else "opponent",
                "san": mv.san,
                "label": _format_move_label(mv),
                "classification": mv.classification,
                "highlight": mv.highlight,
                "missed_win": bool(mv.missed_win),
                "abs_swing": abs_swing,
                "reasons": reasons,
                "best_san": mv.best_san,
            }
        )

    return {
        "game_id": game.id,
        "analysis_status": game.analysis_status,
        "my_color": game.my_color,
        "opening_name": game.opening_name,
        "eco": game.eco,
        "book_ended_ply": book_ended_ply,
        "total_plies": len(moves),
        "me": my_stats,
        "opponent": opp_stats,
        "biggest_swings": biggest_swings,
        "key_moments": key_moments,
    }


def extract_best_line_list(move: Move) -> list[str]:
    """Return primary PV UCI list stored on a move row."""
    if not move.best_line_json:
        return [move.best_uci] if move.best_uci else []
    try:
        parsed = json.loads(move.best_line_json)
        if isinstance(parsed, list) and parsed:
            if isinstance(parsed[0], dict):
                return [str(u) for u in (parsed[0].get("pv") or []) if u]
            return [str(u) for u in parsed if isinstance(u, str) and u]
    except (json.JSONDecodeError, TypeError):
        pass
    return [move.best_uci] if move.best_uci else []
