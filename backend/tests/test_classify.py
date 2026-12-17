"""Unit tests for Stage 2 pure classification and analysis formulas."""

import chess
import pytest

from app.analysis.classify import (
    classify_move,
    compute_game_accuracy,
    compute_move_accuracy,
    cp_to_win_pct,
    detect_phase,
    eval_to_mover_win_pct,
    is_missed_win,
    non_pawn_material,
)


def test_cp_to_win_pct_symmetry_and_extreme_bounds() -> None:
    """Zero cp gives 50%, opposite signs sum to 100%, and huge cp does not overflow."""
    assert cp_to_win_pct(0) == pytest.approx(50.0)
    pos = cp_to_win_pct(250)
    neg = cp_to_win_pct(-250)
    assert pos > 70.0
    assert pos + neg == pytest.approx(100.0)
    assert cp_to_win_pct(100_000) == pytest.approx(100.0)
    assert cp_to_win_pct(-100_000) == pytest.approx(0.0)


def test_eval_to_mover_win_pct_colors_and_mates() -> None:
    """Handles White vs Black mover perspective for both cp and mate scores."""
    # +300 cp (White better)
    w_pct = eval_to_mover_win_pct(300, None, mover_color="white")
    b_pct = eval_to_mover_win_pct(300, None, mover_color="black")
    assert w_pct > 75.0
    assert w_pct + b_pct == pytest.approx(100.0)

    # White has mate in 2 (+2)
    assert eval_to_mover_win_pct(None, 2, mover_color="white") == 100.0
    assert eval_to_mover_win_pct(None, 2, mover_color="black") == 0.0

    # Black has mate in 3 (-3)
    assert eval_to_mover_win_pct(None, -3, mover_color="white") == 0.0
    assert eval_to_mover_win_pct(None, -3, mover_color="black") == 100.0

    # Terminal checkmate (mate == 0) where Black is to move -> White delivered checkmate
    assert (
        eval_to_mover_win_pct(None, 0, mover_color="white", turn_after_is_white=False) == 100.0
    )
    # Terminal checkmate (mate == 0) where White is to move -> Black delivered checkmate
    assert (
        eval_to_mover_win_pct(None, 0, mover_color="black", turn_after_is_white=True) == 100.0
    )


@pytest.mark.parametrize(
    ("loss", "expected"),
    [
        (-1.5, "best"),
        (0.0, "best"),
        (0.49, "best"),
        (0.5, "excellent"),
        (1.99, "excellent"),
        (2.0, "good"),
        (4.99, "good"),
        (5.0, "inaccuracy"),
        (9.99, "inaccuracy"),
        (10.0, "mistake"),
        (19.99, "mistake"),
        (20.0, "blunder"),
        (45.0, "blunder"),
    ],
)
def test_classify_move_exact_thresholds(loss: float, expected: str) -> None:
    """Verify exact classification boundaries at 0.5, 2, 5, 10, and 20 win% loss."""
    assert classify_move(60.0, 60.0 - loss) == expected


def test_classify_move_book_and_best_overrides() -> None:
    """Book flag and engine top-move flag take precedence over win% loss."""
    assert classify_move(55.0, 30.0, is_book=True) == "book"
    assert classify_move(60.0, 58.0, is_best_move=True) == "best"


def test_missed_win_boundaries() -> None:
    """missed_win requires win_before >= 80 and win_after <= 60 and not book."""
    assert is_missed_win(80.0, 60.0) is True
    assert is_missed_win(85.0, 45.0) is True
    assert is_missed_win(80.0, 60.01) is False
    assert is_missed_win(79.99, 55.0) is False
    assert is_missed_win(85.0, 45.0, is_book=True) is False


def test_move_and_game_accuracy() -> None:
    """Move accuracy clamps to [0, 100]; game accuracy ignores book moves."""
    assert compute_move_accuracy(-3.0) == pytest.approx(100.0, abs=0.001)
    assert compute_move_accuracy(0.0) == pytest.approx(100.0, abs=0.001)
    assert 0.0 <= compute_move_accuracy(50.0) < 20.0
    assert compute_move_accuracy(200.0) == 0.0

    # Book moves excluded from game mean
    acc = compute_game_accuracy([50.0, 90.0, 70.0], [True, False, False])
    assert acc == pytest.approx(80.0)
    assert compute_game_accuracy([95.0, 95.0], [True, True]) is None


def test_phase_detection() -> None:
    """Opening (plies 1-20), middlegame (ply > 20, material > 24), endgame (material <= 24)."""
    assert non_pawn_material(chess.STARTING_FEN) == 62
    assert detect_phase(chess.STARTING_FEN, 1) == "opening"
    assert detect_phase(chess.STARTING_FEN, 20) == "opening"
    assert detect_phase(chess.STARTING_FEN, 21) == "middlegame"

    # Rook + knight vs rook + bishop = 8 + 8 = 16 <= 24 -> endgame even at ply 18
    endgame_fen = "4k2b/8/8/8/8/8/R1N5/4K2r w - - 0 10"
    assert non_pawn_material(endgame_fen) == 16
    assert detect_phase(endgame_fen, 18) == "endgame"
    assert detect_phase(endgame_fen, 30) == "endgame"
