"""Stage 2 pure analysis functions: win%, classification, accuracy, missed win, and phase."""

from collections.abc import Sequence
import math

import chess

_PIECE_VALUES = {
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
}


def cp_to_win_pct(cp: int | float) -> float:
    """Convert centipawn score (mover's view) to win percentage in [0, 100]."""
    exponent = max(-60.0, min(60.0, -0.00368208 * float(cp)))
    return 50.0 + 50.0 * (2.0 / (1.0 + math.exp(exponent)) - 1.0)


def eval_to_mover_win_pct(
    white_cp: int | None,
    white_mate: int | None,
    *,
    mover_color: str,
    turn_after_is_white: bool | None = None,
) -> float:
    """Convert a White-perspective eval (cp or mate) into mover's win percentage."""
    is_white_mover = mover_color.lower() == "white"

    if white_mate is not None:
        if white_mate == 0:
            # Terminal checkmate on the evaluated board: the side to move lost.
            if turn_after_is_white is None:
                return 0.0
            winner_is_white = not turn_after_is_white
            return 100.0 if winner_is_white == is_white_mover else 0.0
        white_wins = white_mate > 0
        return 100.0 if white_wins == is_white_mover else 0.0

    if white_cp is None:
        return 50.0

    mover_cp = white_cp if is_white_mover else -white_cp
    return cp_to_win_pct(mover_cp)


def classify_move(
    win_pct_before: float,
    win_pct_after: float,
    *,
    is_best_move: bool = False,
    is_book: bool = False,
) -> str:
    """Classify a move according to docs/ARCHITECTURE.md thresholds."""
    if is_book:
        return "book"
    loss = win_pct_before - win_pct_after
    if is_best_move or loss < 0.5:
        return "best"
    if loss < 2.0:
        return "excellent"
    if loss < 5.0:
        return "good"
    if loss < 10.0:
        return "inaccuracy"
    if loss < 20.0:
        return "mistake"
    return "blunder"


def is_missed_win(
    win_pct_before: float,
    win_pct_after: float,
    *,
    is_book: bool = False,
) -> bool:
    """Return True if mover had >= 80% win probability before and <= 60% after."""
    if is_book:
        return False
    return win_pct_before >= 80.0 and win_pct_after <= 60.0


def compute_move_accuracy(loss: float) -> float:
    """Compute per-move accuracy in [0, 100] from win% loss."""
    effective_loss = max(0.0, float(loss))
    exponent = max(-60.0, min(60.0, -0.04354 * effective_loss))
    raw = 103.1668 * math.exp(exponent) - 3.1669
    return max(0.0, min(100.0, raw))


def compute_game_accuracy(
    move_accuracies: Sequence[float | None],
    book_flags: Sequence[bool],
) -> float | None:
    """Compute mean accuracy across non-book moves."""
    values = [
        acc
        for acc, is_book in zip(move_accuracies, book_flags)
        if not is_book and acc is not None
    ]
    if not values:
        return None
    return sum(values) / len(values)


def non_pawn_material(fen: str) -> int:
    """Return combined non-pawn material of both sides (N=3, B=3, R=5, Q=9)."""
    board = chess.Board(fen)
    total = 0
    for piece_type, value in _PIECE_VALUES.items():
        total += value * (
            len(board.pieces(piece_type, chess.WHITE))
            + len(board.pieces(piece_type, chess.BLACK))
        )
    return total


def detect_phase(fen_before: str, ply: int) -> str:
    """Classify game phase into opening, middlegame, or endgame."""
    if non_pawn_material(fen_before) <= 24:
        return "endgame"
    if 1 <= ply <= 20:
        return "opening"
    return "middlegame"
