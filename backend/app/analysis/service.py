"""Game analysis orchestrator combining Stage 1 evaluations, ECO, Stage 2 classification, facts, and templates."""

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
    detect_move_highlight,
    detect_phase,
    eval_to_mover_win_pct,
    is_missed_win,
)
from app.analysis.facts import _best_line_material_gain, _material_balance, extract_move_facts
from app.analysis.taxonomy import classify_blunder_category
from app.analysis.templates import render_move_template
from app.db.models import Game, Move, Position
from app.engine.base import EvalLine, Evaluator
from app.engine.cache import evaluate_with_cache
from app.openings.eco import detect_opening_and_book

logger = logging.getLogger(__name__)


def _best_pv_from_move(move: Move) -> list[str]:
    if not move.best_line_json:
        return [move.best_uci] if move.best_uci else []
    try:
        lines = json.loads(move.best_line_json)
        if lines and isinstance(lines, list):
            pv = lines[0].get("pv") or []
            if pv:
                return [str(m) for m in pv]
    except (json.JSONDecodeError, TypeError, AttributeError):
        pass
    return [move.best_uci] if move.best_uci else []


def _opp_best_reply_uci(
    db: Session,
    moves: list[Move],
    idx: int,
    eval_map: dict[str, list[EvalLine]] | None,
) -> str | None:
    if idx + 1 < len(moves) and moves[idx + 1].best_uci:
        return moves[idx + 1].best_uci
    fen_after = moves[idx].fen_after
    if eval_map and fen_after in eval_map and eval_map[fen_after]:
        return eval_map[fen_after][0].move_uci or None
    pos = db.scalar(
        select(Position)
        .where(Position.fen == fen_after)
        .order_by(Position.depth.desc())
        .limit(1)
    )
    if pos is not None:
        try:
            lines = json.loads(pos.multipv_json)
            if lines and isinstance(lines, list):
                return lines[0].get("move_uci") or None
        except (json.JSONDecodeError, TypeError, AttributeError):
            pass
    return None


def _material_loss_within_2_plies(moves: list[Move], idx: int) -> int:
    """Compute material drop (in pawns) suffered by mover within the next 2 plies."""
    move = moves[idx]
    mover = chess.WHITE if move.color == "white" else chess.BLACK
    base_mat = _material_balance(chess.Board(move.fen_after), mover)
    max_loss = 0
    for lookahead in (idx + 1, idx + 2):
        if lookahead < len(moves):
            future_mat = _material_balance(chess.Board(moves[lookahead].fen_after), mover)
            max_loss = max(max_loss, base_mat - future_mat)
    return max_loss


def apply_facts_and_templates(
    db: Session,
    game: Game,
    eval_map: dict[str, list[EvalLine]] | None = None,
) -> None:
    """Compute facts_json, blunder_category, and template_text for every move in a game."""
    moves = sorted(game.moves, key=lambda m: m.ply)
    for idx, move in enumerate(moves):
        fen_before_prev = moves[idx - 1].fen_before if idx > 0 else None
        best_pv = _best_pv_from_move(move)
        opp_reply_uci = _opp_best_reply_uci(db, moves, idx, eval_map)

        facts = extract_move_facts(
            fen_before=move.fen_before,
            uci=move.uci,
            ply=move.ply,
            phase=move.phase,
            best_uci=move.best_uci,
            best_pv=best_pv,
            opp_best_reply_uci=opp_reply_uci,
            fen_before_prev=fen_before_prev,
            clock_remaining_ms=move.clock_remaining_ms,
            base_seconds=game.base_seconds,
        )

        mat_loss_2 = _material_loss_within_2_plies(moves, idx)
        category, tactic_subtype = classify_blunder_category(
            classification=move.classification,
            color=move.color,
            my_color=game.my_color,
            mate_before=move.mate_before,
            mate_after=move.mate_after,
            facts=facts,
            opp_reply_uci=opp_reply_uci,
            material_loss_next_2_plies=mat_loss_2,
            fen_after=move.fen_after,
        )
        facts["tactic_subtype"] = tactic_subtype

        move.blunder_category = category
        move.facts_json = json.dumps(facts)
        move.template_text = render_move_template(
            game_id=game.id,
            ply=move.ply,
            san=move.san,
            color=move.color,
            my_color=game.my_color,
            classification=move.classification,
            blunder_category=category,
            missed_win=move.missed_win,
            opening_name=game.opening_name,
            best_san=move.best_san,
            eval_after_cp=move.eval_after_cp,
            mate_after=move.mate_after,
            facts=facts,
        )


def _apply_stage2_classification(db: Session, game: Game, moves: list[Move]) -> None:
    """Recompute Stage 2 classifications, accuracies, and phases from stored move evals."""
    detected_eco, detected_name, book_flags = detect_opening_and_book(db, moves)
    if detected_eco:
        game.eco = detected_eco
    if detected_name:
        game.opening_name = detected_name

    for idx, move in enumerate(moves):
        move.is_book = book_flags[idx]
        turn_before_is_white = move.color == "white"
        turn_after_is_white = not turn_before_is_white

        if (
            move.eval_before_cp is not None
            or move.mate_before is not None
            or move.eval_after_cp is not None
            or move.mate_after is not None
        ):
            win_before = eval_to_mover_win_pct(
                move.eval_before_cp,
                move.mate_before,
                mover_color=move.color,
                turn_after_is_white=turn_before_is_white,
            )
            win_after = eval_to_mover_win_pct(
                move.eval_after_cp,
                move.mate_after,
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

            second_win_pct: float | None = None
            mat_delta_3ply: int | None = None
            if move.best_line_json:
                try:
                    raw_lines = json.loads(move.best_line_json)
                    if isinstance(raw_lines, list) and raw_lines:
                        if len(raw_lines) >= 2 and isinstance(raw_lines[1], dict):
                            ln2 = raw_lines[1]
                            second_win_pct = eval_to_mover_win_pct(
                                ln2.get("cp"),
                                ln2.get("mate"),
                                mover_color=move.color,
                                turn_after_is_white=turn_before_is_white,
                            )
                        pv0 = raw_lines[0].get("pv") if isinstance(raw_lines[0], dict) else None
                        if pv0 and isinstance(pv0, list):
                            mover_chess = chess.WHITE if turn_before_is_white else chess.BLACK
                            mat_delta_3ply = _best_line_material_gain(
                                chess.Board(move.fen_before),
                                mover_chess,
                                [str(u) for u in pv0],
                                plies=3,
                            )
                except (json.JSONDecodeError, TypeError, ValueError):
                    pass

            move.highlight = detect_move_highlight(
                is_book=move.is_book,
                played_uci=move.uci,
                top_uci=move.best_uci,
                win_pct_before=win_before,
                win_pct_after=win_after,
                second_best_win_pct=second_win_pct,
                best_line_material_delta_3ply=mat_delta_3ply,
            )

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


def _populate_moves_from_eval_map(
    moves: list[Move],
    eval_map: dict[str, list[EvalLine]],
) -> None:
    """Write Stage 1 per-position evals and best moves onto ORM Move rows."""
    for move in moves:
        before_lines = eval_map[move.fen_before]
        after_lines = eval_map[move.fen_after]

        top_before = before_lines[0] if before_lines else EvalLine("", 0, None, [])
        top_after = after_lines[0] if after_lines else EvalLine("", 0, None, [])

        move.eval_before_cp = top_before.cp
        move.mate_before = top_before.mate
        move.eval_after_cp = top_after.cp
        move.mate_after = top_after.mate

        move.best_uci = top_before.move_uci or None
        if move.best_uci:
            board_before = chess.Board(move.fen_before)
            best_mv = chess.Move.from_uci(move.best_uci)
            move.best_san = board_before.san(best_mv) if best_mv in board_before.legal_moves else None
        else:
            move.best_san = None
        move.best_line_json = json.dumps([ln.to_dict() for ln in before_lines])


def analyze_game(
    db: Session,
    game_id: int,
    evaluator: Evaluator,
    *,
    depth: int = 14,
    multipv: int = 3,
    progress_cb: Callable[[int, int], None] | None = None,
) -> Game:
    """Analyze every ply of a stored game and populate moves, facts, taxonomy, and templates."""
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

    _populate_moves_from_eval_map(moves, eval_map)
    _apply_stage2_classification(db, game, moves)
    apply_facts_and_templates(db, game, eval_map=eval_map)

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


def store_precomputed_position(
    db: Session,
    fen: str,
    depth: int,
    lines: list[EvalLine],
) -> None:
    """Persist precomputed (browser WASM) multi-PV lines into the positions cache."""
    payload = json.dumps([ln.to_dict() for ln in lines])
    db.merge(Position(fen=fen, depth=depth, multipv_json=payload))
    db.flush()


def apply_browser_analysis_upload(
    db: Session,
    game_id: int,
    *,
    depth: int,
    uploaded_positions: dict[str, list[EvalLine]],
) -> tuple[Game, int]:
    """Run Stage 2 classification, facts, and templates using browser-computed evals."""
    game = db.scalar(
        select(Game).options(selectinload(Game.moves)).where(Game.id == game_id)
    )
    if game is None:
        raise LookupError(f"Game {game_id} not found.")

    moves = sorted(game.moves, key=lambda m: m.ply)
    if not moves:
        game.analysis_status = "done"
        db.commit()
        return game, 0

    required_fens: list[str] = [moves[0].fen_before] + [m.fen_after for m in moves]
    eval_map: dict[str, list[EvalLine]] = {}
    cached_count = 0

    for fen in required_fens:
        if fen in eval_map:
            continue
        lines = uploaded_positions.get(fen)
        if lines is None:
            pos = db.get(Position, (fen, depth))
            if pos is not None:
                try:
                    raw = json.loads(pos.multipv_json)
                    lines = [EvalLine.from_dict(item) for item in raw]
                except (json.JSONDecodeError, TypeError):
                    lines = None
        if lines is None:
            raise ValueError(f"Missing evaluation lines for required FEN: {fen}")
        eval_map[fen] = lines
        store_precomputed_position(db, fen, depth, lines)
        cached_count += 1

    _populate_moves_from_eval_map(moves, eval_map)
    _apply_stage2_classification(db, game, moves)
    apply_facts_and_templates(db, game, eval_map=eval_map)

    game.analysis_status = "done"
    db.commit()
    db.refresh(game)
    return game, cached_count


def reclassify_game(db: Session, game_id: int) -> Game:
    """Recompute Stage 2 classifications, facts, taxonomy, and templates without running Stockfish."""
    game = db.scalar(
        select(Game).options(selectinload(Game.moves)).where(Game.id == game_id)
    )
    if game is None:
        raise ValueError(f"Game {game_id} not found.")

    moves = sorted(game.moves, key=lambda m: m.ply)
    if not moves:
        return game

    _apply_stage2_classification(db, game, moves)
    apply_facts_and_templates(db, game, eval_map=None)
    db.commit()
    db.refresh(game)
    return game
