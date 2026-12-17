"""Blunder taxonomy classification for MY moves classed inaccuracy or worse."""

from typing import Any

import chess


def _is_winning_mate_for(mate: int | None, color: str) -> bool:
    if mate is None or mate == 0:
        return False
    return mate > 0 if color == "white" else mate < 0


def _reply_captures_any_square(
    opp_reply_uci: str | None,
    target_squares: set[str],
) -> bool:
    if not opp_reply_uci or len(opp_reply_uci) < 4:
        return False
    return opp_reply_uci[2:4] in target_squares


def detect_tactic_subtype(tactics: dict[str, Any]) -> str | None:
    """Return the primary tactical motif detected on the opponent's best reply."""
    if tactics.get("forks"):
        return "fork"
    if tactics.get("discovered_attacks"):
        return "discovered_attack"
    if tactics.get("pins"):
        return "pin"
    if tactics.get("skewers"):
        return "skewer"
    return None


def classify_blunder_category(
    *,
    classification: str | None,
    color: str,
    my_color: str | None,
    mate_before: int | None,
    mate_after: int | None,
    facts: dict[str, Any],
    opp_reply_uci: str | None = None,
    material_loss_next_2_plies: int = 0,
    fen_after: str | None = None,
) -> tuple[str | None, str | None]:
    """Return (blunder_category, tactic_subtype) per docs/ARCHITECTURE.md priority order."""
    if classification not in ("inaccuracy", "mistake", "blunder"):
        return None, None

    if my_color is not None and color != my_color:
        return None, None

    # 1. missed_mate
    if _is_winning_mate_for(mate_before, color) and not _is_winning_mate_for(mate_after, color):
        # Also ignore if move itself delivered checkmate (wouldn't be inaccuracy, but safe).
        is_mate_move = bool(
            fen_after and chess.Board(fen_after).is_checkmate()
        )
        if not is_mate_move:
            return "missed_mate", None

    hanging_after = [
        h for h in facts.get("hanging_mine_after", []) if h.get("net_gain", 0) > 0
    ]
    prev_threats = facts.get("newly_attacked_by_prev_move", [])
    prev_threat_squares = {t["square"] for t in prev_threats}

    # 2. hung_piece (left or moved to a square where it can be captured for net gain,
    # excluding squares newly attacked by opponent's immediate prior move so rule 3 can match)
    new_or_moved_hanging = [
        h for h in hanging_after if h["square"] not in prev_threat_squares
    ]
    if new_or_moved_hanging:
        return "hung_piece", None

    # 3. ignored_threat (opponent's previous move attacked something of mine, my move
    # did not address it, and I lost material within 2 plies or on best reply)
    if prev_threats:
        hanging_squares = {h["square"] for h in hanging_after}
        unresolved_squares = prev_threat_squares & hanging_squares
        if unresolved_squares and (
            material_loss_next_2_plies > 0
            or _reply_captures_any_square(opp_reply_uci, unresolved_squares)
        ):
            return "ignored_threat", None

    # Fallback check for hung_piece if a piece remained hanging from earlier
    if hanging_after:
        return "hung_piece", None

    # 4. missed_capture (best move wins material I did not take)
    if facts.get("best_move_is_capture") and facts.get("best_line_material_gain_3ply", 0) > 0:
        played_swing = int((facts.get("material") or {}).get("swing", 0))
        if int(facts.get("best_line_material_gain_3ply", 0)) > played_swing:
            return "missed_capture", None

    # 5. walked_into_tactic (fork, pin, skewer, discovered attack on opponent's best reply)
    tactics = facts.get("tactics_after_reply") or {}
    tactic_subtype = detect_tactic_subtype(tactics)
    if tactic_subtype is not None:
        return "walked_into_tactic", tactic_subtype

    # 6. back_rank
    if tactics.get("back_rank_weakness"):
        return "back_rank", None

    # 7. king_safety
    if tactics.get("king_safety_issue"):
        return "king_safety", None

    # 8. other
    return "other", None
