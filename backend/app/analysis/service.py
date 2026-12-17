"""Game analysis orchestrator combining Stage 1 evaluations, ECO, and Stage 2 classification."""

from collections.abc import Callable
import json
import logging

import chess
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.analysis.classify import (
    classify_move,
    compute_game_accuracy,
    compute_move_accuracy,
    detect_phase,
    eval_to_mover_win_pct,
    is_missed_win,
)
from app.db.models import Game
from app.engine.base import EvalLine, Evaluator
from app.engine.cache import evaluate_with_cache
from app.openings.eco import detect_opening_and_book

logger = logging.getLogger(__name__)


def analyze_game(
    db: Session,
    game_id: int,
    evaluator: Evaluator,
    *,
    depth: int = 14,
    multipv: int = 3,
    progress_cb: Callable[[int, int], None] | None = None,
) -> Game:
    """Analyze every ply of a stored game and populate moves + game accuracies."""
    game = db.scalar(
        select(Game).options(selectinload(Game.moves)).where(Game.id == game_id)
    )
    if game is None:
        raise ValueError(f"Game {game_id} not found.")

    moves = sorted(game.moves, key=lambda m: m.ply)
    if not moves:
        game.analysis_status = "done"
        db.commit()
        return game

    game.analysis_status = "running"
    db.commit()

    detected_eco, detected_name, book_flags = detect_opening_and_book(db, moves)
    if detected_eco:
        game.eco = detected_eco
    if detected_name:
        game.opening_name = detected_name

    # Collect unique positions in order: ply 1 fen_before, then fen_after of every ply.
    fens_to_eval: list[str] = [moves[0].fen_before]
    for move in moves:
        fens_to_eval.append(move.fen_after)

    total_positions = len(fens_to_eval)
    eval_map: dict[str, list[EvalLine]] = {}

    for idx, fen in enumerate(fens_to_eval, start=1):
        if fen not in eval_map:
            eval_map[fen] = evaluate_with_cache(
                db,
                evaluator,
                fen,
                depth=depth,
                multipv=multipv,
            )
        if progress_cb is not None:
            progress_cb(idx, total_positions)

    for idx, move in enumerate(moves):
        before_lines = eval_map[move.fen_before]
        after_lines = eval_map[move.fen_after]

        top_before = before_lines[0] if before_lines else EvalLine("", 0, None, [])
        top_after = after_lines[0] if after_lines else EvalLine("", 0, None, [])

        move.is_book = book_flags[idx]
        move.eval_before_cp = top_before.cp
        move.mate_before = top_before.mate
        move.eval_after_cp = top_after.cp
        move.mate_after = top_after.mate

        move.best_uci = top_before.move_uci or None
        if move.best_uci:
            board_before = chess.Board(move.fen_before)
            move.best_san = board_before.san(chess.Move.from_uci(move.best_uci))
        else:
            move.best_san = None
        move.best_line_json = json.dumps([ln.to_dict() for ln in before_lines])

        turn_before_is_white = move.color == "white"
        turn_after_is_white = not turn_before_is_white

        win_before = eval_to_mover_win_pct(
            top_before.cp,
            top_before.mate,
            mover_color=move.color,
            turn_after_is_white=turn_before_is_white,
        )
        win_after = eval_to_mover_win_pct(
            top_after.cp,
            top_after.mate,
            mover_color=move.color,
            turn_after_is_white=turn_after_is_white,
        )
        move.win_pct_before = round(win_before, 2)
        move.win_pct_after = round(win_after, 2)

        is_best = bool(move.best_uci and move.best_uci == move.uci)
        move.classification = classify_move(
            win_before,
            win_after,
            is_best_move=is_best,
            is_book=move.is_book,
        )
        move.missed_win = is_missed_win(win_before, win_after, is_book=move.is_book)

        loss = win_before - win_after
        move.accuracy = None if move.is_book else round(compute_move_accuracy(loss), 2)
        move.phase = detect_phase(move.fen_before, move.ply)

    white_acc = compute_game_accuracy(
        [m.accuracy for m in moves if m.color == "white"],
        [m.is_book for m in moves if m.color == "white"],
    )
    black_acc = compute_game_accuracy(
        [m.accuracy for m in moves if m.color == "black"],
        [m.is_book for m in moves if m.color == "black"],
    )

    if game.my_color == "white":
        game.accuracy_me = round(white_acc, 2) if white_acc is not None else None
        game.accuracy_opp = round(black_acc, 2) if black_acc is not None else None
    elif game.my_color == "black":
        game.accuracy_me = round(black_acc, 2) if black_acc is not None else None
        game.accuracy_opp = round(white_acc, 2) if white_acc is not None else None
    else:
        game.accuracy_me = None
        game.accuracy_opp = None

    game.analysis_status = "done"
    db.commit()
    db.refresh(game)
    logger.info(
        "Game analysis completed",
        extra={
            "game_id": game.id,
            "depth": depth,
            "num_plies": len(moves),
            "accuracy_me": game.accuracy_me,
            "accuracy_opp": game.accuracy_opp,
        },
    )
    return game
